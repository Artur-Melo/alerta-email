"""Pré-filtro por regras: corta ruído sem gastar chamadas de IA."""

from __future__ import annotations

import re

from .models import Classification, EmailMessage, Verdict

URGENT_WORDS = (
    "urgente",
    "hoje",
    "agora",
    "asap",
    "imediato",
    "prazo final",
    "vence hoje",
    "ação imediata",
    "acao imediata",
)


def normalize_text(value: str | None) -> str:
    return (value or "").strip().lower()


def domain_of(address: str) -> str:
    address = address.strip().lower()
    return address.rsplit("@", 1)[-1] if "@" in address else address


def matches_sender(sender: str, patterns: list[str] | tuple[str, ...] | None) -> bool:
    sender = normalize_text(sender)
    for raw in patterns or []:
        pattern = normalize_text(str(raw))
        if not pattern:
            continue
        if pattern.startswith("@"):
            if sender.endswith(pattern):
                return True
        elif pattern in sender:
            return True
    return False


def matches_domain(domain: str, patterns: list[str] | tuple[str, ...] | None) -> bool:
    domain = normalize_text(domain)
    for raw in patterns or []:
        pattern = normalize_text(str(raw)).lstrip("@")
        if not pattern:
            continue
        if domain == pattern or domain.endswith("." + pattern):
            return True
    return False


def _first_match(text: str, patterns: list[str] | tuple[str, ...] | None) -> str | None:
    for raw in patterns or []:
        pattern = normalize_text(str(raw))
        if len(pattern) >= 3 and pattern in text:
            return pattern
    return None


def evaluate(email: EmailMessage, rules: dict) -> Verdict:
    """Decide se o email é ruído e coleta sinais de prioridade."""
    sender = normalize_text(email.sender_email)
    domain = domain_of(sender)
    subject = normalize_text(email.subject)
    body = normalize_text(email.body[:2000])
    haystack = f"{subject}\n{body}"

    priority_sender = matches_sender(sender, rules.get("priority_senders")) or matches_domain(
        domain, rules.get("priority_domains")
    )
    priority_keyword = _first_match(haystack, rules.get("priority_keywords"))

    noise_sender = matches_sender(sender, rules.get("noise_senders"))
    noise_domain = matches_domain(domain, rules.get("noise_domains"))
    noise_keyword = _first_match(subject, rules.get("noise_keywords"))

    signals: list[str] = []
    if priority_sender:
        signals.append("remetente prioritário")
    if priority_keyword:
        signals.append(f"palavra-chave de prioridade: {priority_keyword}")
    if email.is_bulk:
        signals.append("email de lista/marketing")
    if noise_sender:
        signals.append("remetente de ruído")
    if noise_domain:
        signals.append("domínio de ruído")
    if noise_keyword:
        signals.append(f"palavra-chave de ruído: {noise_keyword}")

    if noise_sender or noise_domain or noise_keyword:
        if not priority_sender and not priority_keyword:
            reason = "remetente/domínio/palavra-chave de ruído"
            return Verdict(skip=True, reason=reason, signals=signals)
    if email.is_bulk and not priority_sender and not priority_keyword:
        return Verdict(skip=True, reason="email de lista/marketing", signals=signals)

    return Verdict(
        skip=False,
        priority_sender=priority_sender,
        priority_keyword=priority_keyword,
        signals=signals,
    )


def _snippet(text: str, limit: int) -> str:
    greetings = ("olá", "ola", "oi", "bom dia", "boa tarde", "boa noite", "prezado", "prezada")
    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.strip().startswith(">")
    ]
    while lines and normalize_text(lines[0]).startswith(greetings):
        lines.pop(0)
    joined = re.sub(r"\s+", " ", " ".join(lines)).strip()
    if len(joined) > limit:
        cut = joined[:limit]
        if " " in cut:
            cut = cut.rsplit(" ", 1)[0]
        joined = cut.rstrip(" ,.;:") + "…"
    return joined


CATEGORY_WORDS = (
    ("estagio", ("estágio", "estagio", "estagiário", "estagiario")),
    (
        "trainee_aprendiz_junior",
        ("trainee", "aprendiz", "júnior", "junior", "jr."),
    ),
    (
        "processo_seletivo",
        ("processo seletivo", "entrevista", "recrutador", "recrutamento", "candidatura"),
    ),
)


def infer_category(email: EmailMessage) -> str:
    haystack = normalize_text(f"{email.subject}\n{email.body[:2000]}")
    for category, words in CATEGORY_WORDS:
        if any(word in haystack for word in words):
            return category
    if "vaga" in haystack or "oportunidade" in haystack:
        return "efetivo"
    return "outro"


def heuristic_classify(email: EmailMessage, verdict: Verdict, config: dict) -> Classification:
    """Classificação de reserva: usada sem chave da IA ou se a IA falhar."""
    ai_config = config["ai"]
    score = 3
    if verdict.priority_sender:
        score += 3
    if verdict.priority_keyword:
        score += 3
    if not email.is_bulk:
        score += 1

    urgent_haystack = normalize_text(email.subject + "\n" + email.body[:800])
    if any(word in urgent_haystack for word in URGENT_WORDS):
        score += 2
    score = max(0, min(10, score))

    if score >= int(ai_config["urgent_score"]):
        urgency = "alta"
    elif score >= int(ai_config["min_score"]):
        urgency = "media"
    else:
        urgency = "baixa"

    max_summary = int(ai_config["max_summary_chars"])
    snippet = _snippet(email.body, max_summary)
    summary = snippet or email.subject.strip()
    if len(summary) > max_summary:
        summary = summary[:max_summary].rsplit(" ", 1)[0].rstrip(" ,.;:") + "…"

    return Classification(
        score=score,
        urgency=urgency,
        category=infer_category(email),
        summary=summary or "(sem resumo)",
        source="heuristica",
    )
