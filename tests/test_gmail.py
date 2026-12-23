"""Testes dos utilitários de busca do Gmail."""

from __future__ import annotations

import unittest

from alerta_email.gmail_imap import build_search_query


class GmailQueryTest(unittest.TestCase):
    def test_monta_or_com_janela_e_sem_enviados(self) -> None:
        query = build_search_query(["vaga", "estagio", "vaga"], 4)
        self.assertEqual(
            query, "(vaga OR estagio) newer_than:4d -in:sent"
        )

    def test_sem_termos_usa_apenas_janela(self) -> None:
        self.assertEqual(build_search_query([], 3), "newer_than:3d -in:sent")

    def test_remove_aspas_dos_termos(self) -> None:
        self.assertEqual(
            build_search_query(['"processo seletivo"'], 7),
            "(processo seletivo) newer_than:7d -in:sent",
        )


if __name__ == "__main__":
    unittest.main()
