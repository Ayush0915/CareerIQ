"""Optional per-agent tracing, inert unless it is configured.

Three separate agents now make model calls — the evaluator, the coach and the
skill extractor — and when a report comes back thin, the question is which one
was slow, which one fell down the model chain, and which one's output failed
validation. The logs answer that per line; nothing answers it per request.

Langfuse is the destination when credentials are present. What matters more
than the destination is the shape:

* **Absent by default.** No keys, or the package not installed, and every call
  here is a no-op that costs a dictionary lookup. The suite runs with no
  credentials, a fork runs with no credentials, and an analysis must never fail
  because an observability backend is unreachable.
* **Never load-bearing.** Every call into the client is wrapped: a tracing
  error is logged once and swallowed. A resume report is worth more than its
  own telemetry.
* **Redacted input only.** Spans record the agent, the model, the latency, the
  outcome and token counts — not the prompt. The prompts contain resume text,
  which core/redact.py exists to keep out of third-party hands; sending it to a
  second vendor for convenience would undo that.
"""
from __future__ import annotations

import logging
import time
from contextlib import contextmanager
from functools import lru_cache
from typing import Any

from core.config import settings

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _client():
    """The Langfuse client, or None when tracing is off or unavailable."""
    if not (settings.langfuse_public_key and settings.langfuse_secret_key):
        return None
    try:
        from langfuse import Langfuse
    except ImportError:
        logger.info(
            "Langfuse keys are set but the package is not installed; "
            "tracing is off. pip install 'careeriq[tracing]' to enable it."
        )
        return None

    try:
        return Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
            host=settings.langfuse_host,
        )
    except Exception:
        logger.exception("Langfuse could not be initialised; tracing is off")
        return None


def enabled() -> bool:
    return _client() is not None


@contextmanager
def trace_agent(agent: str, model: str | None = None, **metadata: Any):
    """Time one agent call and record how it ended.

    Yields a dict the caller may add to — ``tokens``, ``fabrication_rate``,
    whatever that agent knows that the others do not. Nothing in it is
    inspected here, so adding a field cannot break the call it describes.
    """
    extra: dict[str, Any] = {}
    started = time.perf_counter()
    outcome = "ok"
    try:
        yield extra
    except Exception as exc:
        outcome = type(exc).__name__
        raise
    finally:
        elapsed = round(time.perf_counter() - started, 3)
        client = _client()
        if client is None:
            # The common path. Left as a debug line so a developer can still see
            # the shape of what would have been sent.
            logger.debug("agent=%s model=%s %.3fs outcome=%s %s",
                         agent, model, elapsed, outcome, extra or "")
        else:
            try:
                client.create_event(
                    name=f"agent.{agent}",
                    metadata={
                        "agent": agent,
                        "model": model,
                        "duration_s": elapsed,
                        "outcome": outcome,
                        **metadata,
                        **extra,
                    },
                )
            except Exception:
                # Telemetry is never allowed to fail the thing it observes.
                logger.exception("Langfuse span for %s failed; continuing", agent)


def flush() -> None:
    """Push anything buffered. Called from the app's shutdown hook."""
    client = _client()
    if client is None:
        return
    try:
        client.flush()
    except Exception:
        logger.exception("Langfuse flush failed")
