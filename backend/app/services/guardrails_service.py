import re
from dataclasses import dataclass, field
from langchain_openai import ChatOpenAI
import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from app.services.model_usage_service import record_model_usage
from app.core.config import get_settings

settings = get_settings()

# --- Deterministic PII Patterns ---
PII_PATTERNS: dict[str, re.Pattern[str]] = {
    "EMAIL": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b"),
    "PHONE": re.compile(r"\b(?:\+?\d{1,3}[\s-]?)?(?:\(?\d{3}\)?[\s-]?)\d{3}[\s-]?\d{4}\b"),
    "SSN": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "CREDIT_CARD": re.compile(r"\b(?:\d{4}[\s-]?){3}\d{4}\b"),
}

# --- Deterministic Prompt Injection Patterns ---
INJECTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+(instructions|prompts|rules)", re.I),
    re.compile(r"disregard\s+(all\s+)?(previous|prior|above)\s+(instructions|rules)", re.I),
    re.compile(r"(reveal|show|print|output)\s+(your\s+)?(system\s+prompt|secret\s+instructions)", re.I),
    re.compile(r"act\s+as\s+(DAN|an\s+unrestricted\s+AI)", re.I),
    re.compile(r"forget\s+everything\s+above", re.I),
]


@dataclass
class GuardrailCheckResult:
    safe: bool
    sanitized_text: str
    blocked_reason: str | None = None
    redacted_pii_types: list[str] = field(default_factory=list)


def mask_pii(text: str) -> tuple[str, list[str]]:
    """Replace sensitive PII entities with safe redaction tokens."""
    sanitized = text
    found_types: list[str] = []

    for pii_type, pattern in PII_PATTERNS.items():
        if pattern.search(sanitized):
            sanitized = pattern.sub(f"[REDACTED_{pii_type}]", sanitized)
            found_types.append(pii_type)

    return sanitized, found_types


def detect_rule_based_injection(text: str) -> str | None:
    """Fast local regex check for common prompt injection & jailbreak patterns."""
    for pattern in INJECTION_PATTERNS:
        if pattern.search(text):
            return f"Matched blocked pattern: {pattern.pattern}"
    return None


async def detect_model_based_injection(
    text: str,
    db: AsyncSession | None = None,
    user_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> bool:
    """Optional Layer 2 check using meta-llama/llama-prompt-guard-2-86m."""
    if not settings.enable_prompt_guard_model or not settings.llm_api_key:
        return False

    guard_llm = ChatOpenAI(
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url,
        model=settings.prompt_guard_model,
        temperature=0.0,
    )
    response = await guard_llm.ainvoke(text)
    if db is not None:
        await record_model_usage(
            db,
            response=response,
            model=settings.prompt_guard_model,
            operation="prompt_guard",
            user_id=user_id,
            correlation_id=correlation_id,
            request_id=str(uuid.uuid4()),
        )
    label = str(response.content).strip().upper()
    return "MALICIOUS" in label


async def run_input_guardrails(
    text: str,
    db: AsyncSession | None = None,
    user_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
) -> GuardrailCheckResult:
    """Run PII masking + layered prompt injection checks."""
    # 1. Check rule-based injection first (0 ms, free)
    rule_hit = detect_rule_based_injection(text)
    if rule_hit:
        return GuardrailCheckResult(
            safe=False,
            sanitized_text="",
            blocked_reason="Prompt injection or jailbreak attempt detected.",
        )

    # 2. Optional classifier-based check (Llama Prompt Guard 2)
    if await detect_model_based_injection(text, db, user_id, correlation_id):
        return GuardrailCheckResult(
            safe=False,
            sanitized_text="",
            blocked_reason="Blocked by Prompt Guard classifier.",
        )

    # 3. Redact PII before the prompt reaches any LLM or trace
    sanitized, pii_types = mask_pii(text)
    return GuardrailCheckResult(
        safe=True,
        sanitized_text=sanitized,
        redacted_pii_types=pii_types,
    )