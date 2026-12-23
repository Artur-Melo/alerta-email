"""Modelos de dados usados pelo alerta de email."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class EmailMessage:
    """Um email já normalizado, pronto para ser avaliado."""

    message_id: str
    sender: str
    sender_email: str
    subject: str
    date: datetime
    body: str
    is_bulk: bool = False


@dataclass
class Verdict:
    """Resultado do pré-filtro por regras."""

    skip: bool = False
    reason: str = ""
    priority_sender: bool = False
    priority_keyword: str | None = None
    signals: list[str] = field(default_factory=list)


@dataclass
class Classification:
    """Resultado da classificação (IA ou heurística de reserva)."""

    score: int
    urgency: str
    category: str
    summary: str
    source: str = "gemini"


@dataclass
class AlertItem:
    """Item pronto para entrar na mensagem do Telegram."""

    message_id: str
    sender: str
    subject: str
    summary: str
    urgency: str
    score: int
    date: datetime
    category: str = "outro"


@dataclass
class RunStats:
    """Contadores de uma execução, usados em log e diagnóstico."""

    fetched: int = 0
    already_seen: int = 0
    skipped: int = 0
    evaluated: int = 0
    important: int = 0
    pending_before: int = 0
    notified: int = 0
