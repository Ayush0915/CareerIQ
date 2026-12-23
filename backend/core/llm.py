"""LLM access layer.

OpenRouter is OpenAI-compatible, so this is a thin wrapper over the official
async client.  It exists so a provider change is a config edit rather than a
refactor.

## Why there is a degradation ladder

Schema-enforced output is the right way to get JSON out of a model, and on the
free tier it is patchy rather than absent: as of 2026-09, 7 of the 22 free
OpenRouter models advertise ``structured_outputs``, including this project's
primary. The three fallbacks do not, and the strict rung sets
``provider.require_parameters``, which filters them out — so for JSON calls the
chain is effectively single-model and the ladder is what covers a model that
cannot enforce a schema. It negotiates downwards:

  1. ``strict``       — ``response_format: json_schema`` with ``strict: true``
                        plus ``provider.require_parameters`` so requests only
                        reach endpoints that actually enforce the schema.
  2. ``json_object``  — the model is told to emit JSON and the schema is
                        described in the prompt.  Not enforced, so the result
                        is validated and one repair attempt is made with the
                        validation error fed back.
  3. ``prompt``       — no response_format at all; schema in the prompt,
                        extract the first JSON object, validate, repair once.

Whatever works for a given model is remembered, so the ladder is walked once
per model per process rather than on every call.
"""
from __future__ import annotations

import asyncio
import datetime
import json
import logging
import re
import time
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from openai import APIError, APITimeoutError, AsyncOpenAI, RateLimitError
from pydantic import BaseModel, ValidationError

from core.config import settings

logger = logging.getLogger(__name__)

TModel = TypeVar("TModel", bound=BaseModel)

RETRYABLE = (APITimeoutError, RateLimitError, APIError)

STRICT = "strict"
JSON_OBJECT = "json_object"
PROMPT = "prompt"
LADDER: tuple[str, ...] = (STRICT, JSON_OBJECT, PROMPT)

# Remembers the first mode that worked for a model, so the ladder is not
# re-walked on every request.
_mode_cache: dict[str, str] = {}

# Substrings that mean "this endpoint will not do structured output for you"
# rather than "something transient went wrong".
_UNSUPPORTED_MARKERS = (
    "response_format",
    "json_schema",
    "structured output",
    "no endpoints found",
    "not support",
    "unsupported",
    "require_parameters",
)


class LLMError(RuntimeError):
    """Raised when every model, mode and retry has been exhausted."""


class LLMPolicyError(LLMError):
    """The account's privacy settings filtered out every endpoint.

    Distinct from a capability mismatch: no amount of degrading the output mode
    helps, because there is no endpoint to talk to at all. Failing fast with an
    actionable message beats walking the whole ladder to arrive at the same
    404 three times.
    """


class LLMQuotaError(LLMError):
    """The account's request allowance is spent until a known future time.

    Distinct from every other 429. OpenRouter uses the same status code for
    "you are going too fast, wait a moment" and "you have used all 50 free
    requests for today, come back after midnight UTC" — and the remedies are
    opposites. The first wants a short backoff; the second cannot be fixed by
    waiting any amount of time this request is willing to wait.

    Before this existed, a spent daily allowance was retried three times per
    output-mode rung, across three rungs, by two agents running concurrently:
    18 requests that could not succeed, 14 seconds of a 33-second analysis,
    for a condition whose own error body said it would not clear for 11 hours.
    """

    def __init__(self, message: str, reset_at: float | None = None):
        super().__init__(message)
        #: Unix timestamp the allowance resets, when the provider tells us.
        self.reset_at = reset_at


class LLMTruncatedError(LLMError):
    """The model hit ``max_tokens`` mid-object.

    Worth its own type because the remedy is the opposite of every other
    failure's: the model was doing the right thing and simply ran out of room,
    so the fix is a bigger budget, not a degraded output mode or a different
    model. Without this distinction a truncated object looks identical to a
    model that cannot follow a schema, and the ladder degrades away from a
    model that was about to succeed.
    """

    def __init__(self, message: str, partial: str = "") -> None:
        super().__init__(message)
        self.partial = partial


# Some endpoints refuse to have reasoning switched off. Detected rather than
# hardcoded per model, because which endpoint serves a model changes.
_REASONING_MANDATORY_MARKERS = (
    "reasoning is mandatory",
    "reasoning cannot be disabled",
)


def _reasoning_is_mandatory(error: Exception) -> bool:
    text = str(error).lower()
    return any(marker in text for marker in _REASONING_MANDATORY_MARKERS)


# OpenRouter returns 404 with this shape when data-policy settings leave zero
# eligible endpoints — most commonly on free models, which require consenting
# to providers that may train on and publish request data.
_POLICY_MARKERS = (
    "data policy",
    "guardrail restrictions",
    "settings/privacy",
)

POLICY_HELP = (
    "No endpoints matched your OpenRouter privacy settings.\n"
    "Free models require enabling both of these at "
    "https://openrouter.ai/settings/privacy :\n"
    "  - Free endpoints that may train on request data\n"
    "  - Free endpoints that may publish prompts\n"
    "Those providers may train on, and may publish, what you send them. "
    "Resume text is redacted before it leaves this process (see core/redact.py), "
    "but if that trade is unacceptable, add credit and use paid endpoints instead."
)


def _looks_like_policy_block(error: Exception) -> bool:
    text = str(error).lower()
    return any(marker in text for marker in _POLICY_MARKERS)


# ── Client ────────────────────────────────────────────────────────────────────

_client: AsyncOpenAI | None = None


def get_client() -> AsyncOpenAI:
    """Lazily construct the shared async client.

    Lazy on purpose: building it at import time meant the whole application
    failed to import without a key, which broke tests and any deterministic-only
    use of the analysis pipeline.
    """
    global _client
    if _client is None:
        _client = AsyncOpenAI(
            base_url=settings.openrouter_base_url,
            api_key=settings.llm_api_key or "missing-key",
            timeout=settings.llm_timeout_s,
            max_retries=0,  # handled here so mode degradation can interleave
        )
    return _client


def reset_client() -> None:
    """Drop the cached client and mode map (used by tests)."""
    global _client
    _client = None
    _mode_cache.clear()


def _headers() -> dict[str, str]:
    return {"HTTP-Referer": settings.app_url, "X-Title": settings.app_name}


def is_configured() -> bool:
    return bool(settings.llm_api_key)


def _looks_unsupported(error: Exception) -> bool:
    text = str(error).lower()
    return any(marker in text for marker in _UNSUPPORTED_MARKERS)


# ── Strict JSON schema ────────────────────────────────────────────────────────

def to_strict_schema(model: type[BaseModel]) -> dict[str, Any]:
    """Convert a Pydantic model into a schema strict mode will accept.

    Strict mode requires every object to declare ``additionalProperties: false``
    and list every property in ``required``.  Nested ``$ref``/``$defs`` are
    inlined because provider support for references is inconsistent.
    """
    raw = model.model_json_schema()
    defs = raw.pop("$defs", {})

    def resolve(node: Any, depth: int = 0) -> Any:
        if depth > 12:  # guard against a recursive model definition
            return {"type": "object"}

        if isinstance(node, list):
            return [resolve(item, depth + 1) for item in node]
        if not isinstance(node, dict):
            return node

        if "$ref" in node:
            name = node["$ref"].rsplit("/", 1)[-1]
            target = defs.get(name)
            if target is None:
                return {"type": "object"}
            merged = {k: v for k, v in node.items() if k != "$ref"}
            return resolve({**target, **merged}, depth + 1)

        out = {key: resolve(value, depth + 1) for key, value in node.items()}

        # Only close objects that declare named properties.  An open map
        # (Dict[str, str] -> additionalProperties: {...}) must be left alone or
        # it becomes an object that permits nothing.
        if "properties" in out:
            out["type"] = "object"
            out["additionalProperties"] = False
            out["required"] = list(out["properties"].keys())

        out.pop("default", None)
        return out

    return resolve(raw)


def describe_schema(model: type[BaseModel]) -> str:
    """Prompt-embeddable schema description, for the degraded modes."""
    return json.dumps(to_strict_schema(model), indent=2)


def extract_json(raw: str) -> str:
    """Pull the first JSON object out of a response.

    Only used on the degraded rungs — when the provider enforces the schema
    this is dead code, which is the point.
    """
    text = raw.strip()
    text = re.sub(r"<think>[\s\S]*?</think>", "", text, flags=re.IGNORECASE).strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)

    if text.startswith("{"):
        return text

    depth, start = 0, None
    for index, char in enumerate(text):
        if char == "{":
            if depth == 0:
                start = index
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0 and start is not None:
                return text[start : index + 1]
    return text


# ── Core call ─────────────────────────────────────────────────────────────────

def _build_body(
    prompt: str,
    models: list[str],
    max_tokens: int,
    temperature: float,
    response_format: dict[str, Any] | None,
    require_parameters: bool,
    disable_reasoning: bool = True,
) -> dict[str, Any]:
    primary, *fallbacks = models
    extra_body: dict[str, Any] = {}

    if fallbacks:
        # Model-level fallback: tried in order when every provider for the
        # primary fails, on context-length errors, or on moderation flags.
        extra_body["models"] = fallbacks
    if require_parameters:
        extra_body["provider"] = {"require_parameters": True}
    if disable_reasoning:
        # Reasoning tokens are billed against max_tokens, and the free tier is
        # dominated by reasoning models. Left on, nemotron-3-super spent all
        # 2000 tokens thinking and returned a JSON object truncated mid-key —
        # which the ladder then read as "this model cannot do schemas" and
        # degraded away from. Off, the same model returns a fully valid
        # LLMEvaluation in ~9s using ~900 tokens. Measured, not assumed.
        extra_body["reasoning"] = {"enabled": False}

    body: dict[str, Any] = {
        "model": primary,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": temperature,
        "extra_headers": _headers(),
    }
    if extra_body:
        body["extra_body"] = extra_body
    if response_format is not None:
        body["response_format"] = response_format
    return body


# What a spent allowance says, as opposed to a momentary throttle. Matched on
# the message and on OpenRouter's own limit_source field rather than on the
# status code, because 429 alone cannot tell the two apart.
_QUOTA_MARKERS = (
    "free-models-per-day",
    "openrouter_free_tier_daily",
    "requests per day",
    "daily limit",
    "add 10 credits",
    "insufficient credits",
    "quota",
)


def _is_quota_exhausted(exc: Exception) -> bool:
    """True when waiting a few seconds cannot possibly help."""
    text = str(exc).lower()
    if "rate limit" not in text and "429" not in text and "quota" not in text:
        return False
    return any(marker in text for marker in _QUOTA_MARKERS)


def _quota_reset_at(exc: Exception) -> float | None:
    """The reset timestamp the provider reports, in seconds, if it reports one.

    OpenRouter sends X-RateLimit-Reset in milliseconds inside the error body.
    Anything that does not parse, or that lands in the past or absurdly far in
    the future, is discarded — a bad timestamp would either disable the
    feature forever or not at all, and both are worse than not knowing.
    """
    match = re.search(r"'X-RateLimit-Reset':\s*'(\d+)'", str(exc))
    if not match:
        return None
    try:
        reset = int(match.group(1)) / 1000.0
    except ValueError:
        return None
    now = time.time()
    if not (now < reset < now + 48 * 3600):
        return None
    return reset


# ── The circuit breaker ───────────────────────────────────────────────────
#
# One process-wide gate. Once the provider says the allowance is spent and
# when it returns, every later call fails instantly instead of rediscovering
# the same fact over the network. The deterministic pipeline is unaffected, so
# the user still gets their report — just without the optional AI sections,
# and seconds sooner.
_quota_blocked_until: float | None = None


def _block_until(reset_at: float | None) -> None:
    global _quota_blocked_until
    # No reported reset: hold for a short while rather than forever, so a
    # misread error cannot disable the feature for the life of the process.
    _quota_blocked_until = reset_at or (time.time() + 300)
    logger.warning(
        "LLM allowance spent; skipping model calls until %s",
        datetime.datetime.fromtimestamp(
            _quota_blocked_until, datetime.timezone.utc
        ).isoformat(timespec="seconds"),
    )


def quota_blocked_until() -> float | None:
    """When the allowance is expected back, or None if calls may proceed."""
    global _quota_blocked_until
    if _quota_blocked_until is None:
        return None
    if time.time() >= _quota_blocked_until:
        # The window passed. Clear it and let the next call find out for real.
        _quota_blocked_until = None
        return None
    return _quota_blocked_until


def reset_quota_block() -> None:
    """Test hook, and a way for an operator to force a retry."""
    global _quota_blocked_until
    _quota_blocked_until = None


def availability() -> dict[str, object]:
    """Whether a model call can succeed right now, in a shape /analyze can send.

    The AI sections are optional, and when they are missing the user is owed
    the reason. "Unavailable until 00:00 UTC" is a different message from
    "your key is not set up", and both are different from a section that is
    simply absent — which is what the front end used to show for all three.
    """
    if not is_configured():
        return {"available": False, "reason": "not_configured", "retry_at": None}
    until = quota_blocked_until()
    if until is not None:
        return {"available": False, "reason": "quota_exhausted", "retry_at": until}
    return {"available": True, "reason": None, "retry_at": None}


def _raise_if_blocked() -> None:
    until = quota_blocked_until()
    if until is None:
        return
    when = datetime.datetime.fromtimestamp(until, datetime.timezone.utc)
    raise LLMQuotaError(
        f"The daily allowance for free models is spent. It resets at "
        f"{when.isoformat(timespec='minutes')}.",
        reset_at=until,
    )


def _strip_reasoning_flag(body: dict[str, Any]) -> bool:
    """Remove the reasoning-off flag in place. True if there was one to remove.

    liquid/lfm-2.5-2.6b:free answers 400 "Reasoning is mandatory for this
    endpoint" — so the flag that fixes most free models breaks that one. Rather
    than maintaining a per-model allowlist that goes stale, react to the error.
    """
    extra = body.get("extra_body")
    if isinstance(extra, dict) and "reasoning" in extra:
        extra.pop("reasoning")
        if not extra:
            body.pop("extra_body", None)
        return True
    return False


async def _send(body: dict[str, Any], *, allow_truncated: bool = False) -> str:
    client = get_client()
    last_error: Exception | None = None

    for attempt in range(settings.llm_max_retries):
        try:
            response = await client.chat.completions.create(**body)
            choice = response.choices[0]
            content = (choice.message.content or "").strip()
            served = getattr(response, "model", body["model"])

            if content and choice.finish_reason == "length" and not allow_truncated:
                raise LLMTruncatedError(
                    f"{served} hit max_tokens={body.get('max_tokens')} mid-response", content
                )
            if content:
                logger.info("LLM ok via %s", served)
                return content
            last_error = LLMError("Model returned an empty completion")
        except LLMTruncatedError:
            raise  # a budget problem; retrying the same budget cannot fix it
        except RETRYABLE as exc:
            last_error = exc
            if _looks_like_policy_block(exc):
                raise LLMPolicyError(POLICY_HELP) from exc
            if _is_quota_exhausted(exc):
                # Not a throttle. Backoff cannot bridge a daily reset, and the
                # next two attempts would report the same thing more slowly.
                reset_at = _quota_reset_at(exc)
                _block_until(reset_at)
                raise LLMQuotaError(str(exc), reset_at=reset_at) from exc
            if _reasoning_is_mandatory(exc) and _strip_reasoning_flag(body):
                logger.info("Endpoint requires reasoning — resending with it enabled")
                continue
            if _looks_unsupported(exc):
                raise  # do not burn retries on a capability mismatch
            logger.warning(
                "LLM attempt %d/%d failed: %s", attempt + 1, settings.llm_max_retries, exc
            )
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            if _looks_like_policy_block(exc):
                raise LLMPolicyError(POLICY_HELP) from exc
            if _is_quota_exhausted(exc):
                reset_at = _quota_reset_at(exc)
                _block_until(reset_at)
                raise LLMQuotaError(str(exc), reset_at=reset_at) from exc
            if _reasoning_is_mandatory(exc) and _strip_reasoning_flag(body):
                logger.info("Endpoint requires reasoning — resending with it enabled")
                continue
            if _looks_unsupported(exc):
                raise
            logger.warning("LLM attempt %d failed: %s", attempt + 1, exc)

        if attempt < settings.llm_max_retries - 1:
            await asyncio.sleep(settings.llm_retry_backoff_s * (2**attempt))

    raise LLMError(f"All LLM attempts failed: {last_error}") from last_error


async def complete_text(
    prompt: str,
    *,
    max_tokens: int = 600,
    temperature: float = 0.3,
    models: list[str] | None = None,
) -> str:
    """Free-form completion, used for the coaching features."""
    if not is_configured():
        raise LLMError(
            "No LLM API key configured. Set OPENROUTER_API_KEY in backend/.env "
            "(free key at https://openrouter.ai/keys)."
        )
    _raise_if_blocked()
    chain = models or settings.fast_model_chain
    # allow_truncated: a coaching paragraph cut short is still worth showing;
    # a JSON object cut short is not. Only complete_json treats it as an error.
    return await _send(
        _build_body(prompt, chain, max_tokens, temperature, None, False),
        allow_truncated=True,
    )


def _modes_to_try(model: str) -> tuple[str, ...]:
    configured = settings.structured_output_mode
    if configured != "auto":
        return (configured,)
    remembered = _mode_cache.get(model)
    if remembered:
        # Start from what worked before, but keep the lower rungs available.
        index = LADDER.index(remembered)
        return LADDER[index:]
    return LADDER


async def complete_json(
    prompt: str,
    schema_model: type[TModel],
    *,
    max_tokens: int = 4000,
    temperature: float = 0.1,
    models: list[str] | None = None,
    schema_name: str | None = None,
) -> TModel:
    """Completion parsed into ``schema_model``, negotiating output mode.

    Raises :class:`LLMError` rather than returning a zero-filled object, so the
    caller decides what a failure means.
    """
    if not is_configured():
        raise LLMError(
            "No LLM API key configured. Set OPENROUTER_API_KEY in backend/.env "
            "(free key at https://openrouter.ai/keys)."
        )

    _raise_if_blocked()
    chain = models or settings.model_chain
    primary = chain[0]
    name = schema_name or schema_model.__name__
    schema = to_strict_schema(schema_model)
    last_error: Exception | None = None

    for mode in _modes_to_try(primary):
        if mode == STRICT:
            body_prompt = prompt
            response_format = {
                "type": "json_schema",
                "json_schema": {"name": name, "strict": True, "schema": schema},
            }
            require_parameters = True
        else:
            body_prompt = (
                f"{prompt}\n\n"
                "Return ONLY a single JSON object conforming exactly to this schema. "
                "No prose, no markdown fences, no commentary.\n\n"
                f"{json.dumps(schema, indent=2)}"
            )
            response_format = {"type": "json_object"} if mode == JSON_OBJECT else None
            require_parameters = False

        budget = max_tokens
        try:
            try:
                raw = await _send(
                    _build_body(
                        body_prompt, chain, budget, temperature, response_format, require_parameters
                    )
                )
            except LLMTruncatedError as truncation:
                # The model was answering correctly and ran out of room. Give it
                # more room once, on the SAME rung — degrading here would walk
                # away from a model that is about to succeed, which is exactly
                # what used to happen.
                budget = max_tokens * 2
                logger.info("%s — retrying once at max_tokens=%d", truncation, budget)
                raw = await _send(
                    _build_body(
                        body_prompt, chain, budget, temperature, response_format, require_parameters
                    ),
                    allow_truncated=True,
                )
        except LLMPolicyError:
            raise  # degrading cannot conjure an eligible endpoint
        except LLMQuotaError:
            # A spent allowance says nothing about whether this model can
            # follow a schema. Walking the remaining rungs would spend two
            # more round trips to be told the same thing.
            raise
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            if _looks_unsupported(exc) and mode != LADDER[-1]:
                logger.info("%s does not support %s output — degrading", primary, mode)
                continue
            if mode != LADDER[-1]:
                continue
            raise LLMError(f"All LLM attempts failed: {exc}") from exc

        parsed = _validate(raw, schema_model)
        if parsed is not None:
            _mode_cache[primary] = mode
            return parsed

        # Valid transport, invalid content — give the model its error back once.
        repaired = await _repair(
            body_prompt, raw, schema_model, chain, budget, response_format, require_parameters
        )
        if repaired is not None:
            _mode_cache[primary] = mode
            return repaired

        last_error = LLMError(f"{primary} did not produce valid {schema_model.__name__}")
        logger.warning("%s returned unusable content in %s mode", primary, mode)

    raise LLMError(f"Could not obtain valid {schema_model.__name__}: {last_error}")


def _validate(raw: str, schema_model: type[TModel]) -> TModel | None:
    for candidate in (raw, extract_json(raw)):
        try:
            return schema_model.model_validate_json(candidate)
        except ValidationError:
            continue
        except Exception:
            continue
    return None


async def _repair(
    prompt: str,
    bad_output: str,
    schema_model: type[TModel],
    chain: list[str],
    max_tokens: int,
    response_format: dict[str, Any] | None,
    require_parameters: bool,
) -> TModel | None:
    """One repair attempt, feeding the validation error back to the model."""
    try:
        schema_model.model_validate_json(extract_json(bad_output))
        return None  # unreachable in practice
    except ValidationError as exc:
        error_text = str(exc)[:800]
    except Exception as exc:  # noqa: BLE001
        error_text = str(exc)[:800]

    repair_prompt = (
        f"{prompt}\n\n"
        "Your previous response could not be parsed. The error was:\n"
        f"{error_text}\n\n"
        "Return the corrected JSON object only."
    )

    try:
        raw = await _send(
            _build_body(repair_prompt, chain, max_tokens, 0.0, response_format, require_parameters)
        )
    except Exception:  # noqa: BLE001
        return None
    return _validate(raw, schema_model)


# ── Attempts ──────────────────────────────────────────────────────────────────

T = TypeVar("T")


def chain_for_attempt(chain: list[str], attempt: int) -> list[str]:
    """The model order for one attempt: the next attempt leads with the next model.

    A free model that timed out once is likely to time out again, so retrying
    the same chain mostly repeats the wait.
    """
    if not chain:
        return chain
    shift = attempt % len(chain)
    return chain[shift:] + chain[:shift]


async def with_attempts(
    call: Callable[[list[str]], Awaitable[T]],
    chain: list[str],
    *,
    label: str,
    deadline_s: float | None = None,
) -> T:
    """Run ``call(models)`` up to ``settings.llm_attempts`` times.

    Each attempt has its own deadline. A spent allowance or an account policy
    block is not retried: a second attempt cannot change either, and would only
    make the user wait for the fallback. Raises the last error when every
    attempt fails; callers turn that into their rule-based answer.
    """
    attempts = max(1, settings.llm_attempts)
    deadline = deadline_s or settings.llm_attempt_deadline_s
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            return await asyncio.wait_for(
                call(chain_for_attempt(chain, attempt)),
                timeout=deadline,
            )
        except (LLMQuotaError, LLMPolicyError):
            raise
        except asyncio.TimeoutError as exc:
            last = exc
            logger.warning(
                "%s attempt %d/%d exceeded %.0fs",
                label, attempt + 1, attempts, deadline,
            )
        except LLMError as exc:
            last = exc
            logger.warning("%s attempt %d/%d failed: %s", label, attempt + 1, attempts, exc)
    assert last is not None
    raise last
