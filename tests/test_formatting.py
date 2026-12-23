"""Testes da montagem das mensagens."""

from __future__ import annotations

import unittest
from datetime import datetime

from alerta_email.config import load_config
from alerta_email.formatting import (
    build_console_message,
    build_telegram_message,
    gmail_link,
    sender_label,
    sort_items,
)
from alerta_email.models import AlertItem, RunStats


def make_item(**overrides) -> AlertItem:
    data = {
        "message_id": "<msg-1@exemplo>",
        "sender": "Marina Costa <marina@exemplo.com>",
        "subject": "Proposta comercial",
        "summary": "Precisa de resposta hoje.",
        "urgency": "media",
        "score": 7,
        "date": datetime.now().astimezone(),
        "category": "estagio",
    }
    data.update(overrides)
    return AlertItem(**data)


class FormattingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.config = load_config()
        self.when = datetime(2026, 12, 7, 8, 0)

    def test_ordena_urgente_primeiro(self) -> None:
        items = [
            make_item(subject="Relevante", urgency="media", score=7),
            make_item(message_id="<msg-2@exemplo>", subject="Urgente", urgency="alta", score=10),
        ]
        ordered = sort_items(items)
        self.assertEqual(ordered[0].subject, "Urgente")

    def test_mensagem_tem_secoes_e_link(self) -> None:
        items = [
            make_item(subject="Urgente", urgency="alta", score=10),
            make_item(message_id="<msg-2@exemplo>", subject="Relevante", urgency="media", score=7),
        ]
        text = build_telegram_message(items, self.config, self.when)
        self.assertIn("Estágio", text)
        self.assertIn("Urgente", text)
        self.assertIn("Relevante", text)
        self.assertIn("rfc822msgid", text)
        self.assertIn("Abrir no Gmail", text)

    def test_escapa_html(self) -> None:
        items = [make_item(subject="<script>alerta</script>", summary="a & b")]
        text = build_telegram_message(items, self.config, self.when)
        self.assertNotIn("<script>", text)
        self.assertIn("&lt;script&gt;", text)

    def test_limita_quantidade_e_avisa_restante(self) -> None:
        config = load_config()
        config["message"]["max_items"] = 2
        items = [
            make_item(message_id=f"<m{i}@exemplo>", subject=f"Email {i}", score=8)
            for i in range(4)
        ]
        text = build_telegram_message(items, config, self.when)
        self.assertIn("+ 2 oportunidade(s) não listada(s).", text)

    def test_link_do_gmail(self) -> None:
        link = gmail_link("<abc@exemplo.com>")
        self.assertIn("mail.google.com", link)
        self.assertNotIn("<abc@exemplo.com>", link)

    def test_rotulo_do_remetente(self) -> None:
        self.assertEqual(sender_label("Marina Costa <marina@exemplo.com>"), "Marina Costa")
        self.assertEqual(sender_label("sem-nome@exemplo.com"), "sem-nome@exemplo.com")

    def test_console_inclui_estatisticas(self) -> None:
        stats = RunStats(fetched=5, skipped=2, evaluated=3, important=1)
        text = build_console_message(
            [make_item()], self.config, self.when, stats
        )
        self.assertIn("verificados: 5", text)
        self.assertIn("ruído: 2", text)


if __name__ == "__main__":
    unittest.main()
