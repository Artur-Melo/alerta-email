"""Testes das regras de pré-filtro e da heurística de reserva."""

from __future__ import annotations

import unittest
from datetime import datetime

from alerta_email.config import load_config
from alerta_email.models import EmailMessage
from alerta_email.rules import evaluate, heuristic_classify


def make_email(**overrides) -> EmailMessage:
    data = {
        "message_id": "<teste@exemplo>",
        "sender": "Fulano <fulano@exemplo.com>",
        "sender_email": "fulano@exemplo.com",
        "subject": "Assunto qualquer",
        "date": datetime.now().astimezone(),
        "body": "Corpo do email.",
        "is_bulk": False,
    }
    data.update(overrides)
    return EmailMessage(**data)


class RulesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.config = load_config()
        self.rules = self.config["rules"]

    def test_newsletter_do_substack_e_ignorada(self) -> None:
        email = make_email(
            sender_email="news@substack.com",
            subject="Novidades da semana",
            is_bulk=True,
        )
        verdict = evaluate(email, self.rules)
        self.assertTrue(verdict.skip)

    def test_promocao_com_palavra_de_ruido_e_ignorada(self) -> None:
        email = make_email(
            sender_email="promo@lojax.com",
            subject="50% OFF em toda a loja",
            is_bulk=True,
        )
        verdict = evaluate(email, self.rules)
        self.assertTrue(verdict.skip)

    def test_email_de_vaga_com_palavra_de_prioridade_nao_e_ruido(self) -> None:
        email = make_email(
            sender_email="selecao@empresa.com",
            subject="Vaga de estágio em Direito",
            is_bulk=True,
        )
        verdict = evaluate(email, self.rules)
        self.assertFalse(verdict.skip)
        self.assertEqual(verdict.priority_keyword, "estágio")

    def test_remetente_prioritario_configurado(self) -> None:
        rules = dict(self.rules)
        rules["priority_senders"] = ["chefe@empresa.com"]
        verdict = evaluate(make_email(sender_email="chefe@empresa.com"), rules)
        self.assertTrue(verdict.priority_sender)

    def test_dominio_prioritario_configurado(self) -> None:
        rules = dict(self.rules)
        rules["priority_domains"] = ["@empresa.com"]
        verdict = evaluate(make_email(sender_email="alguem@empresa.com"), rules)
        self.assertTrue(verdict.priority_sender)

    def test_heuristica_marca_urgencia(self) -> None:
        email = make_email(
            sender_email="vagas@ciee.org.br",
            subject="Estágio em Direito — inscrições encerram hoje",
            body="As inscrições se encerram hoje; candidate-se urgente.",
        )
        verdict = evaluate(email, self.rules)
        classification = heuristic_classify(email, verdict, self.config)
        self.assertGreaterEqual(classification.score, self.config["ai"]["urgent_score"])
        self.assertEqual(classification.urgency, "alta")
        self.assertEqual(classification.category, "estagio")


if __name__ == "__main__":
    unittest.main()
