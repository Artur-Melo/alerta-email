"""Orquestração de uma execução: coletar, filtrar, classificar e avisar."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from pathlib import Path

from . import rules
from .classifier import classify
from .config import Secrets, resolve_path
from .formatting import (
    build_console_message,
    build_empty_message,
    build_telegram_message,
    sort_items,
)
from .gmail_imap import fetch_recent, load_fixtures
from .models import AlertItem, RunStats
from .store import Store
from .telegram import send_message

logger = logging.getLogger(__name__)


def compute_since(config: dict, store: Store, force_now: bool, now: datetime) -> datetime:
    """Calcula o início da janela de busca, com sobreposição para não perder nada."""
    gmail = config["gmail"]
    lookback_days = max(1, int(gmail["lookback_days"]))
    last_raw = store.get_meta("last_run")

    if force_now:
        window = now - timedelta(days=lookback_days)
    elif last_raw:
        try:
            last = datetime.fromisoformat(last_raw)
            if last.tzinfo is None:
                last = last.replace(tzinfo=now.tzinfo)
            window = max(last - timedelta(hours=12), now - timedelta(days=lookback_days))
        except ValueError:
            window = now - timedelta(days=lookback_days)
    else:
        window = now - timedelta(days=max(1, int(gmail["first_run_lookback_days"])))

    # O IMAP filtra por dia, então recuamos um dia extra; a deduplicação cobre a sobra.
    return window - timedelta(days=1)


def _to_item(message, classification) -> AlertItem:
    return AlertItem(
        message_id=message.message_id,
        sender=message.sender,
        subject=message.subject,
        summary=classification.summary,
        urgency=classification.urgency,
        score=classification.score,
        date=message.date,
        category=classification.category,
    )


def run_once(
    config: dict,
    secrets: Secrets,
    *,
    dry_run: bool = False,
    fixtures_path: str | Path | None = None,
    offline: bool = False,
    force_now: bool = False,
    max_emails: int | None = None,
) -> tuple[RunStats, str]:
    started_at = datetime.now().astimezone()
    db_path: str | Path = ":memory:" if dry_run else resolve_path(config, config["paths"]["state_db"])
    store = Store(db_path)
    stats = RunStats()
    status = "ok"
    detail = ""
    rendered = ""

    try:
        pending: list[AlertItem] = [] if dry_run else store.pending_items()
        stats.pending_before = len(pending)
        if pending:
            logger.info("Há %d item(s) pendente(s) de envio anterior.", len(pending))

        since = compute_since(config, store, force_now, started_at)

        if fixtures_path:
            emails = load_fixtures(fixtures_path)
            logger.info("Modo demonstração: %d emails de exemplo.", len(emails))
        else:
            emails = fetch_recent(config, secrets.gmail_app_password, since, max_emails)
        stats.fetched = len(emails)

        new_items: list[AlertItem] = []
        for message in emails:
            if store.is_processed(message.message_id):
                stats.already_seen += 1
                continue

            verdict = rules.evaluate(message, config["rules"])
            if verdict.skip:
                stats.skipped += 1
                store.mark_processed(message, "skipped", reason=verdict.reason)
                logger.debug("Ruído ignorado (%s): %s", verdict.reason, message.subject)
                continue

            classification = classify(
                message,
                config,
                verdict,
                "" if offline else secrets.gemini_api_key,
                offline=offline,
            )
            stats.evaluated += 1
            important = classification.score >= int(config["ai"]["min_score"])
            store.mark_processed(
                message,
                "important" if important else "evaluated",
                classification=classification,
            )
            logger.info(
                "score=%d urgency=%s fonte=%s | %s | %s",
                classification.score,
                classification.urgency,
                classification.source,
                message.sender_email or message.sender,
                message.subject[:90],
            )

            if important:
                stats.important += 1
                item = _to_item(message, classification)
                if not dry_run:
                    store.add_pending(item)
                new_items.append(item)

        merged: dict[str, AlertItem] = {}
        for item in pending + new_items:
            merged[item.message_id] = item
        items = sort_items(list(merged.values()))
        now = datetime.now().astimezone()

        if items:
            if dry_run:
                rendered = build_console_message(items, config, now, stats)
                print(rendered)
                logger.info("Simulação: %d item(ns) seriam enviados.", len(items))
            else:
                rendered = build_telegram_message(items, config, now, stats.fetched)
                blocks = send_message(
                    secrets.telegram_bot_token,
                    secrets.telegram_chat_id,
                    rendered,
                    disable_preview=bool(config["telegram"].get("disable_preview", True)),
                )
                store.clear_pending([item.message_id for item in items])
                stats.notified = len(items)
                logger.info(
                    "Telegram: %d bloco(s) enviado(s) com %d item(ns).", blocks, len(items)
                )
        else:
            logger.info("Nenhum email importante nesta execução; nada a enviar.")
            if bool(config["message"].get("notify_when_empty")) and not dry_run:
                rendered = build_empty_message(config, now)
                send_message(
                    secrets.telegram_bot_token,
                    secrets.telegram_chat_id,
                    rendered,
                    disable_preview=True,
                )
                logger.info("Telegram: aviso de 'nenhuma vaga nova' enviado.")

        if not dry_run:
            store.set_meta("last_run", now.isoformat(timespec="seconds"))

        return stats, rendered
    except Exception as exc:
        status = "error"
        detail = str(exc)[:800]
        raise
    finally:
        try:
            store.log_run(
                started_at,
                datetime.now().astimezone(),
                stats.fetched,
                stats.skipped,
                stats.evaluated,
                stats.important,
                stats.notified,
                status,
                detail,
            )
        except Exception:  # pragma: no cover
            logger.exception("Falha ao registrar a execução no banco.")
        store.close()
