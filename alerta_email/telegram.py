"""Envio de mensagens pelo Bot API do Telegram (somente biblioteca padrão)."""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

logger = logging.getLogger(__name__)

API_BASE = "https://api.telegram.org"
MAX_MESSAGE_CHARS = 3900  # margem de segurança sob o limite de 4096 do Telegram


def _request_json(
    url: str,
    payload: dict[str, Any] | None = None,
    timeout: float = 30,
) -> dict[str, Any]:
    if payload is None:
        request = urllib.request.Request(url, method="GET")
    else:
        request = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"Telegram HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Falha de rede ao falar com o Telegram: {exc.reason}") from exc


def chunk_text(text: str, limit: int = MAX_MESSAGE_CHARS) -> list[str]:
    """Divide mensagens longas preservando linhas (e tags HTML) inteiras."""
    if len(text) <= limit:
        return [text]

    chunks: list[str] = []
    current: list[str] = []
    size = 0

    for line in text.split("\n"):
        line_len = len(line) + 1
        if current and size + line_len > limit:
            chunks.append("\n".join(current))
            current = []
            size = 0
        if line_len > limit:
            while line:
                chunks.append(line[:limit])
                line = line[limit:]
            continue
        current.append(line)
        size += line_len

    if current:
        chunks.append("\n".join(current))
    return chunks


def send_message(
    token: str,
    chat_id: str | int,
    text: str,
    disable_preview: bool = True,
    timeout: float = 30,
) -> int:
    """Envia uma mensagem em HTML; retorna quantos pedaços foram enviados."""
    if not text.strip():
        return 0
    url = f"{API_BASE}/bot{token}/sendMessage"
    sent = 0
    for chunk in chunk_text(text):
        payload = {
            "chat_id": chat_id,
            "text": chunk,
            "parse_mode": "HTML",
            "disable_web_page_preview": disable_preview,
        }
        response = _request_json(url, payload, timeout)
        if not response.get("ok"):
            raise RuntimeError(
                f"Telegram recusou a mensagem: {response.get('description', 'sem descrição')}"
            )
        sent += 1
    return sent


def get_me(token: str, timeout: float = 20) -> dict[str, Any]:
    response = _request_json(f"{API_BASE}/bot{token}/getMe", timeout=timeout)
    if not response.get("ok"):
        raise RuntimeError(f"Token inválido: {response.get('description', 'sem descrição')}")
    return response.get("result", {})


def discover_chats(token: str, timeout: float = 20) -> dict[int, str]:
    """Lê atualizações recentes e devolve chat_id -> nome.

    Envie qualquer mensagem para o bot antes de rodar o comando.
    """
    response = _request_json(
        f"{API_BASE}/bot{token}/getUpdates?timeout=1&limit=100", timeout=timeout
    )
    if not response.get("ok"):
        raise RuntimeError(f"Falha em getUpdates: {response.get('description', 'sem descrição')}")

    chats: dict[int, str] = {}
    for update in response.get("result", []):
        message = update.get("message") or update.get("edited_message") or update.get("channel_post") or {}
        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        if chat_id is None:
            continue
        name = (
            chat.get("title")
            or " ".join(filter(None, [chat.get("first_name"), chat.get("last_name")]))
            or chat.get("username")
            or ""
        )
        chats[int(chat_id)] = str(name)
    return chats
