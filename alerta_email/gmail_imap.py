"""Leitura do Gmail via IMAP, em modo somente leitura.

Usamos IMAP com senha de app porque, para uso pessoal, ele não expira
a cada 7 dias como o token OAuth de um app em modo de teste.
"""

from __future__ import annotations

import email
import hashlib
import imaplib
import json
import logging
import re
from datetime import datetime
from email.header import decode_header, make_header
from email.utils import parseaddr, parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

from .models import EmailMessage

logger = logging.getLogger(__name__)

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


class _HTMLToText(HTMLParser):
    """Extrator simples de texto de emails HTML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:  # noqa: ANN001
        if tag in ("script", "style"):
            self._skip_depth += 1
        elif tag in ("br", "p", "div", "li", "tr", "h1", "h2", "h3"):
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style") and self._skip_depth:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip_depth:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    parser = _HTMLToText()
    try:
        parser.feed(html)
        parser.close()
    except Exception:  # pragma: no cover - HTML malformado é comum
        return re.sub(r"<[^>]+>", " ", html)
    return "".join(parser.parts)


def decode_mime_header(value: str | bytes | None) -> str:
    if not value:
        return ""
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    try:
        return str(make_header(decode_header(value))).strip()
    except Exception:
        return str(value).strip()


def _decode_part(part: email.message.Message) -> str:
    payload = part.get_payload(decode=True)
    if payload is None:
        raw = part.get_payload()
        return raw if isinstance(raw, str) else ""
    charset = part.get_content_charset() or "utf-8"
    try:
        return payload.decode(charset, errors="replace")
    except LookupError:
        return payload.decode("utf-8", errors="replace")


def extract_body(message: email.message.Message) -> str:
    plain_parts: list[str] = []
    html_parts: list[str] = []

    if message.is_multipart():
        for part in message.walk():
            if part.get_content_maintype() == "multipart":
                continue
            disposition = str(part.get("Content-Disposition") or "").lower()
            if "attachment" in disposition:
                continue
            content_type = part.get_content_type()
            if content_type == "text/plain":
                plain_parts.append(_decode_part(part))
            elif content_type == "text/html":
                html_parts.append(_decode_part(part))
    else:
        content_type = message.get_content_type()
        text = _decode_part(message)
        if content_type == "text/html":
            html_parts.append(text)
        else:
            plain_parts.append(text)

    text = "\n".join(part for part in plain_parts if part.strip())
    if not text.strip() and html_parts:
        text = html_to_text("\n".join(html_parts))
    return clean_text(text)


def clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def is_bulk_message(message: email.message.Message) -> bool:
    if message.get("List-Unsubscribe") or message.get("List-Id"):
        return True
    precedence = str(message.get("Precedence") or "").strip().lower()
    return precedence in {"bulk", "list", "junk"}


def parse_email(raw: bytes, max_body_chars: int = 6000) -> EmailMessage:
    message = email.message_from_bytes(raw)

    sender_name, sender_email = parseaddr(decode_mime_header(message.get("From")))
    sender_name = sender_name.strip()
    sender_email = (sender_email or "").strip().lower()
    sender = f"{sender_name} <{sender_email}>" if sender_name and sender_email else (sender_email or sender_name)

    subject = decode_mime_header(message.get("Subject")) or "(sem assunto)"

    date_header = message.get("Date")
    try:
        date = parsedate_to_datetime(date_header) if date_header else datetime.now().astimezone()
        if date.tzinfo is None:
            date = date.replace(tzinfo=datetime.now().astimezone().tzinfo)
    except (TypeError, ValueError):
        date = datetime.now().astimezone()

    body = extract_body(message)
    if len(body) > max_body_chars:
        body = body[:max_body_chars].rstrip() + "\n[...]"

    message_id = (message.get("Message-ID") or "").strip()
    if not message_id:
        digest = hashlib.sha1(
            f"{sender_email}|{subject}|{date.isoformat()}|{body[:500]}".encode("utf-8")
        ).hexdigest()
        message_id = f"<local-{digest}@alerta-email>"

    return EmailMessage(
        message_id=message_id,
        sender=sender or sender_email or "(remetente desconhecido)",
        sender_email=sender_email,
        subject=subject,
        date=date.astimezone(),
        body=body,
        is_bulk=is_bulk_message(message),
    )


def imap_date(value: datetime) -> str:
    """Data no formato aceito pelo IMAP, sem depender do locale do Windows."""
    return f"{value.day:02d}-{MONTHS[value.month - 1]}-{value.year}"


def find_special_mailbox(client: imaplib.IMAP4, flag: str) -> str | None:
    """Descobre o nome real de uma pasta especial (ex.: \\All), que muda com o idioma."""
    try:
        status, data = client.list()
    except imaplib.IMAP4.error:
        return None
    if status != "OK" or not data:
        return None
    for raw in data:
        if not isinstance(raw, (bytes, bytearray)):
            continue
        line = bytes(raw).decode("utf-8", errors="replace")
        if flag.lower() not in line.lower():
            continue
        quoted = re.search(r'"([^"]+)"\s*$', line)
        if quoted:
            return quoted.group(1)
        tail = line.rsplit(" ", 1)
        if len(tail) == 2:
            return tail[1].strip('"')
    return None


def resolve_mailbox(client: imaplib.IMAP4, configured: str) -> str:
    """Converte 'ALL' no nome real da pasta 'Todos os emails' do Gmail."""
    name = str(configured or "INBOX").strip()
    if name.upper() != "ALL":
        return name
    return find_special_mailbox(client, "\\All") or "[Gmail]/All Mail"


def build_search_query(terms: list[str] | tuple[str, ...] | None, days: int) -> str:
    """Monta a busca do Gmail (X-GM-RAW) para vagas, limitada aos últimos dias."""
    cleaned: list[str] = []
    for raw in terms or []:
        term = str(raw).strip().replace('"', "")
        if term and term not in cleaned:
            cleaned.append(term)
    window = f"newer_than:{max(1, int(days))}d -in:sent"
    if not cleaned:
        return window
    return f"({' OR '.join(cleaned)}) {window}"


def _sources(settings: dict, days: int) -> list[tuple[str, str]]:
    """Pastas a ler: INBOX completa + 'Todos os emails' filtrado por palavras de vaga."""
    mailbox = str(settings.get("mailbox") or "INBOX")
    if mailbox.upper() == "ALL":
        return [("INBOX", ""), ("ALL", build_search_query(settings.get("search_terms"), days))]
    return [(mailbox, "")]


def _search_numbers(client: imaplib.IMAP4, since: datetime, query: str) -> list[bytes]:
    if query:
        try:
            status, data = client.search(None, "X-GM-RAW", f'"{query}"')
            if status == "OK":
                return data[0].split() if data and data[0] else []
            logger.warning("Busca X-GM-RAW falhou (status %s); usando SINCE.", status)
        except imaplib.IMAP4.error as exc:
            logger.warning("Busca X-GM-RAW indisponível (%s); usando SINCE.", exc)

    status, data = client.search(None, f'(SINCE "{imap_date(since)}")')
    if status != "OK":
        raise RuntimeError(f"Busca IMAP falhou (status {status}).")
    return data[0].split() if data and data[0] else []


def fetch_recent(
    config: dict,
    password: str,
    since: datetime,
    max_messages: int | None = None,
) -> list[EmailMessage]:
    """Busca emails a partir de `since`, incluindo arquivados, do mais novo para o mais antigo."""
    settings = config["gmail"]
    host = settings["imap_host"]
    limit = max_messages or int(settings["max_emails_per_run"])
    max_body = int(settings["max_body_chars"])
    days = max(1, int(settings.get("search_lookback_days", 4)))
    sources = _sources(settings, days)
    per_source = max(10, limit)
    own_address = str(settings.get("address") or "").strip().lower()

    logger.info("Conectando ao IMAP %s como %s", host, settings["address"])
    client = imaplib.IMAP4_SSL(host, timeout=45)
    try:
        try:
            client.login(settings["address"], password)
        except imaplib.IMAP4.error as exc:
            raise RuntimeError(
                "Falha no login IMAP. Verifique se a senha de app está correta, "
                "se a verificação em 2 etapas está ativa e se o IMAP está habilitado no Gmail."
            ) from exc

        collected: dict[str, EmailMessage] = {}
        for mailbox_key, query in sources:
            mailbox = resolve_mailbox(client, mailbox_key)
            status, _ = client.select(mailbox, readonly=True)
            if status != "OK":
                logger.warning("Não foi possível abrir a pasta %r; seguindo.", mailbox)
                continue

            numbers = _search_numbers(client, since, query)
            logger.info(
                "IMAP %s: %d mensagens desde %s%s",
                mailbox,
                len(numbers),
                imap_date(since),
                " (filtro de vagas)" if query else "",
            )

            for number in reversed(numbers[-per_source:]):
                status, fetched = client.fetch(number, "(BODY.PEEK[])")
                if status != "OK":
                    logger.warning("Falha ao baixar mensagem IMAP %s", number.decode(errors="ignore"))
                    continue
                raw = None
                for chunk in fetched:
                    if isinstance(chunk, tuple) and len(chunk) >= 2:
                        raw = chunk[1]
                        break
                if not raw:
                    continue
                try:
                    message = parse_email(raw, max_body)
                except Exception:  # pragma: no cover - mensagem exótica
                    logger.exception("Não foi possível interpretar uma mensagem; ignorando")
                    continue
                if own_address and message.sender_email == own_address:
                    continue
                collected.setdefault(message.message_id, message)

        return sorted(collected.values(), key=lambda item: item.date, reverse=True)
    finally:
        try:
            client.logout()
        except Exception:  # pragma: no cover
            pass


def check_imap(config: dict, password: str) -> str:
    """Valida login e acesso à caixa; devolve uma descrição curta do sucesso."""
    settings = config["gmail"]
    client = imaplib.IMAP4_SSL(settings["imap_host"], timeout=30)
    try:
        client.login(settings["address"], password)
        mailbox = resolve_mailbox(client, settings["mailbox"])
        status, data = client.select(mailbox, readonly=True)
        if status != "OK":
            raise RuntimeError(f"Pasta {mailbox!r} indisponível (status {status}).")
        total = data[0].decode(errors="ignore") if data and data[0] else "?"
        return f"{settings['address']} • pasta {mailbox} • {total} mensagens"
    finally:
        try:
            client.logout()
        except Exception:  # pragma: no cover
            pass


def load_fixtures(path: str | Path) -> list[EmailMessage]:
    """Carrega emails de exemplo para testes offline."""
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(data, list):
        raise ValueError("O arquivo de fixtures deve conter uma lista JSON.")

    messages: list[EmailMessage] = []
    now = datetime.now().astimezone()
    for index, row in enumerate(data, start=1):
        sender_email = str(row.get("sender_email", "")).strip().lower()
        sender_name = str(row.get("sender_name", "")).strip()
        sender = f"{sender_name} <{sender_email}>" if sender_name else sender_email
        raw_date = row.get("date")
        try:
            date = datetime.fromisoformat(str(raw_date).replace("Z", "+00:00")) if raw_date else now
            if date.tzinfo is None:
                date = date.replace(tzinfo=now.tzinfo)
        except ValueError:
            date = now
        messages.append(
            EmailMessage(
                message_id=str(row.get("message_id") or f"<fixture-{index}@exemplo>"),
                sender=sender or "(remetente desconhecido)",
                sender_email=sender_email,
                subject=str(row.get("subject") or "(sem assunto)"),
                date=date.astimezone(),
                body=clean_text(str(row.get("body") or "")),
                is_bulk=bool(row.get("is_bulk", False)),
            )
        )
    return messages
