"""Testes de integração do fluxo, usando fixtures e sem rede."""

from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from alerta_email.config import Secrets, load_config
from alerta_email.pipeline import run_once

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "sample_emails.json"


class PipelineTest(unittest.TestCase):
    def test_dry_run_com_fixtures(self) -> None:
        config = load_config()
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            stats, text = run_once(
                config,
                Secrets(),
                dry_run=True,
                fixtures_path=FIXTURES,
                offline=True,
            )
        text = buffer.getvalue() or text
        self.assertEqual(stats.fetched, 5)
        self.assertGreaterEqual(stats.skipped, 2)
        self.assertEqual(stats.important, 3)
        self.assertIn("Estágio em Direito", text)
        self.assertNotIn("50% OFF", text)

    def test_nao_duplica_emails_entre_execucoes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = load_config()
            config["paths"]["state_db"] = str(Path(tmp) / "alerta.db")
            sent: list[str] = []

            def fake_send(token, chat_id, message, disable_preview=True, timeout=30):  # noqa: ANN001
                sent.append(message)
                return 1

            with patch("alerta_email.pipeline.send_message", side_effect=fake_send):
                first, _ = run_once(
                    config,
                    Secrets(telegram_bot_token="teste", telegram_chat_id="1"),
                    fixtures_path=FIXTURES,
                    offline=True,
                )
                second, _ = run_once(
                    config,
                    Secrets(telegram_bot_token="teste", telegram_chat_id="1"),
                    fixtures_path=FIXTURES,
                    offline=True,
                )

            self.assertEqual(first.notified, 3)
            self.assertEqual(second.notified, 0)
            self.assertEqual(second.already_seen, 5)
            self.assertEqual(len(sent), 2)
            self.assertIn("Nenhuma vaga", sent[1])

    def test_falha_no_envio_mantem_pendencia_para_a_proxima(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = load_config()
            config["paths"]["state_db"] = str(Path(tmp) / "alerta.db")
            secrets = Secrets(telegram_bot_token="teste", telegram_chat_id="1")

            with patch(
                "alerta_email.pipeline.send_message",
                side_effect=RuntimeError("telegram fora do ar"),
            ):
                with self.assertRaises(RuntimeError):
                    run_once(config, secrets, fixtures_path=FIXTURES, offline=True)

            with patch(
                "alerta_email.pipeline.send_message", return_value=1
            ) as send_mock:
                stats, _ = run_once(config, secrets, fixtures_path=FIXTURES, offline=True)

            self.assertEqual(stats.pending_before, 3)
            self.assertEqual(stats.notified, 3)
            self.assertEqual(stats.important, 0)
            send_mock.assert_called_once()


if __name__ == "__main__":
    unittest.main()
