"""Montagem das mensagens (Telegram em HTML e texto para o console)."""

from __future__ import annotations

import html
from datetime import datetime
from email.utils import parseaddr
from urllib.parse import quote

from .models import AlertItem, RunStats

URGENCY_RANK = {"alta": 0, "media": 1, "baixa": 2}

# Ordem das seções na mensagem: estágio sempre primeiro.
CATEGORY_SECTIONS = (
    ("estagio", "🎓 Estágio"),
    ("trainee_aprendiz_junior", "💼 Trainee / Aprendiz / Júnior"),
    ("efetivo", "⚖️ Vagas efetivas em Direito"),
    ("processo_seletivo", "📋 Processos seletivos"),
    ("carreira", "📚 Carreira"),
    ("outro", "🔎 Outros"),
)


def sender_label(sender: str) -> str:
    name, address = parseaddr(sender)
    return (name or address or sender).strip()


def gmail_link(message_id: str) -> str:
    clean_id = message_id.strip().strip("<>")
    return "https://mail.google.com/mail/u/0/#search/rfc822msgid%3A" + quote(clean_id, safe="")


def sort_items(items: list[AlertItem]) -> list[AlertItem]:
    return sorted(
        items,
        key=lambda item: (
            URGENCY_RANK.get(item.urgency, 3),
            -item.score,
            -item.date.timestamp(),
        ),
    )


def group_by_category(items: list[AlertItem]) -> list[tuple[str, list[AlertItem]]]:
    buckets: dict[str, list[AlertItem]] = {key: [] for key, _ in CATEGORY_SECTIONS}
    for item in items:
        key = item.category if item.category in buckets else "outro"
        buckets[key].append(item)
    return [(label, sort_items(buckets[key])) for key, label in CATEGORY_SECTIONS if buckets[key]]


def _item_html(item: AlertItem) -> str:
    marker = "🔥 " if item.urgency == "alta" else ""
    return (
        f"• {marker}<b>{html.escape(sender_label(item.sender))}</b> — {html.escape(item.subject)}\n"
        f"{html.escape(item.summary)}\n"
        f'<a href="{html.escape(gmail_link(item.message_id), quote=True)}">Abrir no Gmail</a>'
    )


def build_telegram_message(
    items: list[AlertItem],
    config: dict,
    when: datetime,
    total_evaluated: int | None = None,
) -> str:
    message_config = config["message"]
    max_items = max(1, int(message_config["max_items"]))
    ordered = sort_items(items)

    shown = ordered[:max_items]
    omitted = len(ordered) - len(shown)
    total = len(ordered)
    noun = "oportunidade" if total == 1 else "oportunidades"

    lines = [
        f"🎯 <b>{html.escape(str(message_config['title']))}</b> · {when:%d/%m %H:%M}",
        f"<b>{total} {noun}</b>",
    ]
    if total_evaluated is not None and total_evaluated > total:
        lines[1] += f" <i>(de {total_evaluated} emails verificados)</i>"

    for label, group in group_by_category(shown):
        lines.append("")
        lines.append(f"<b>{label}</b>")
        lines.extend(_item_html(item) for item in group)

    if omitted > 0:
        lines.append("")
        lines.append(f"<i>+ {omitted} oportunidade(s) não listada(s).</i>")

    return "\n\n".join(lines)


def build_empty_message(config: dict, when: datetime) -> str:
    title = html.escape(str(config["message"]["title"]))
    return (
        f"✅ <b>{title}</b> · {when:%d/%m %H:%M}\n\n"
        "Nenhuma vaga ou estágio novo desde a última checagem."
    )


def build_console_message(
    items: list[AlertItem],
    config: dict,
    when: datetime,
    stats: RunStats | None = None,
) -> str:
    max_items = max(1, int(config["message"]["max_items"]))
    ordered = sort_items(items)
    shown = ordered[:max_items]
    omitted = len(ordered) - len(shown)

    lines = [f"=== {config['message']['title']} · {when:%d/%m/%Y %H:%M} ==="]
    lines.append(f"{len(ordered)} oportunidade(s)")
    if stats:
        lines.append(
            f"verificados: {stats.fetched} | já vistos: {stats.already_seen} | "
            f"ruído: {stats.skipped} | avaliados: {stats.evaluated}"
        )

    counter = 0
    for label, group in group_by_category(shown):
        lines.append("")
        lines.append(f"[{label}]")
        for item in group:
            counter += 1
            marker = "URGENTE - " if item.urgency == "alta" else ""
            lines.append(
                f"{counter}. {marker}{sender_label(item.sender)} — {item.subject} "
                f"(score {item.score}, {item.date:%d/%m %H:%M})"
            )
            lines.append(f"   {item.summary}")
            lines.append(f"   {gmail_link(item.message_id)}")

    if omitted > 0:
        lines.append("")
        lines.append(f"+ {omitted} oportunidade(s) não listada(s).")

    return "\n".join(lines)
