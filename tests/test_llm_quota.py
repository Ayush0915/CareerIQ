"""A spent daily allowance must cost one request, not eighteen.

These tests exist because of a production log. An account on OpenRouter's free
tier used its 50th request of the day, and every analysis after that spent
~14 seconds of its 33-second runtime discovering the same thing over and over:
three retries per output-mode rung, three rungs, two agents running
concurrently. The error body said, in a header, that the allowance would not
return for another eleven hours.

So what is asserted here is arithmetic, not behaviour in the abstract: how many
times the network is touched, and whether a second analysis touches it at all.
"""
import time

import httpx
import pytest
from core import llm
from core.config import settings
from openai import RateLimitError
from pydantic import BaseModel


class Simple(BaseModel):
    score: int
    verdict: str


VALID = '{"score": 72, "verdict": "good_fit"}'


def quota_message(reset_in_s: float = 3600.0) -> str:
    """The real 429 body, reproduced from the production log."""
    reset_ms = int((time.time() + reset_in_s) * 1000)
    return (
        "Error code: 429 - {'error': {'message': 'Rate limit exceeded: "
        "free-models-per-day. Add 10 credits to unlock 1000 free model requests "
        "per day', 'code': 429, 'metadata': {'headers': "
        "{'X-RateLimit-Limit': '50', 'X-RateLimit-Remaining': '0', "
        f"'X-RateLimit-Reset': '{reset_ms}'}}, 'provider_name': None}}}}"
    )


THROTTLE_MESSAGE = (
    "Error code: 429 - {'error': {'message': 'Rate limit exceeded: 20 requests "
    "per minute. Please slow down.', 'code': 429}}"
)


def rate_limit_error(message: str) -> RateLimitError:
    """A genuine openai.RateLimitError, so the RETRYABLE branch is the one tested."""
    request = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    response = httpx.Response(429, request=request)
    return RateLimitError(message, response=response, body=None)


class FakeCompletions:
    def __init__(self, behaviour):
        self.behaviour = behaviour
        self.calls = 0

    async def create(self, **body):
        self.calls += 1
        outcome = self.behaviour(self.calls)
        if isinstance(outcome, Exception):
            raise outcome
        message = type("Message", (), {"content": outcome})()
        choice = type("Choice", (), {"message": message, "finish_reason": "stop"})()
        return type("Response", (), {"choices": [choice], "model": "test/model"})()


class FakeClient:
    def __init__(self, behaviour):
        self.completions = FakeCompletions(behaviour)
        self.chat = type("Chat", (), {"completions": self.completions})()


def install(monkeypatch, behaviour) -> FakeCompletions:
    client = FakeClient(behaviour)
    monkeypatch.setattr(llm, "get_client", lambda: client)
    return client.completions


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    llm.reset_client()
    llm.reset_quota_block()
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key", raising=False)
    monkeypatch.setattr(settings, "structured_output_mode", "auto", raising=False)
    monkeypatch.setattr(settings, "llm_max_retries", 3, raising=False)
    monkeypatch.setattr(settings, "llm_retry_backoff_s", 0.0, raising=False)
    yield
    llm.reset_client()
    llm.reset_quota_block()


class TestDetection:
    def test_a_spent_allowance_is_recognised(self):
        assert llm._is_quota_exhausted(rate_limit_error(quota_message())) is True

    def test_an_ordinary_throttle_is_not(self):
        assert llm._is_quota_exhausted(rate_limit_error(THROTTLE_MESSAGE)) is False

    def test_an_unrelated_failure_is_not(self):
        assert llm._is_quota_exhausted(RuntimeError("connection reset by peer")) is False

    def test_the_reset_header_is_read(self):
        error = rate_limit_error(quota_message(reset_in_s=7200))
        reset = llm._quota_reset_at(error)
        assert reset is not None
        assert 7100 < reset - time.time() < 7300

    def test_a_reset_in_the_past_is_discarded(self):
        """A stale timestamp would unblock instantly; a nonsense one would
        block for the life of the process. Neither is better than not knowing."""
        assert llm._quota_reset_at(rate_limit_error(quota_message(reset_in_s=-500))) is None

    def test_an_absurd_reset_is_discarded(self):
        assert llm._quota_reset_at(rate_limit_error(quota_message(reset_in_s=90 * 3600))) is None


class TestOneRequestNotEighteen:
    @pytest.mark.asyncio
    async def test_a_spent_allowance_is_not_retried(self, monkeypatch):
        completions = install(monkeypatch, lambda n: rate_limit_error(quota_message()))

        with pytest.raises(llm.LLMQuotaError):
            await llm.complete_json("prompt", Simple, models=["m/a:free"])

        assert completions.calls == 1, (
            "a daily allowance cannot be waited out inside one request: "
            f"{completions.calls} calls were made where 1 could learn the same thing"
        )

    @pytest.mark.asyncio
    async def test_the_ladder_does_not_degrade_on_it(self, monkeypatch):
        """Degrading asks a capability question. The answer here is about
        quota, and the lower rungs would be told exactly the same thing."""
        completions = install(monkeypatch, lambda n: rate_limit_error(quota_message()))

        with pytest.raises(llm.LLMQuotaError):
            await llm.complete_json("prompt", Simple, models=["m/a:free"])

        assert completions.calls == 1

    @pytest.mark.asyncio
    async def test_an_ordinary_throttle_still_retries(self, monkeypatch):
        """The distinction has to cut both ways, or this fix is just a
        regression in resilience wearing a different name."""
        completions = install(monkeypatch, lambda n: rate_limit_error(THROTTLE_MESSAGE))

        with pytest.raises(llm.LLMError):
            await llm.complete_text("prompt", models=["m/a:free"])

        assert completions.calls == settings.llm_max_retries

    @pytest.mark.asyncio
    async def test_the_quota_error_carries_the_reset_time(self, monkeypatch):
        install(monkeypatch, lambda n: rate_limit_error(quota_message(reset_in_s=1800)))

        with pytest.raises(llm.LLMQuotaError) as caught:
            await llm.complete_json("prompt", Simple, models=["m/a:free"])

        assert caught.value.reset_at is not None
        assert 1700 < caught.value.reset_at - time.time() < 1900


class TestTheCircuitBreaker:
    @pytest.mark.asyncio
    async def test_later_calls_do_not_touch_the_network(self, monkeypatch):
        completions = install(monkeypatch, lambda n: rate_limit_error(quota_message()))

        with pytest.raises(llm.LLMQuotaError):
            await llm.complete_json("prompt", Simple, models=["m/a:free"])
        with pytest.raises(llm.LLMQuotaError):
            await llm.complete_json("prompt", Simple, models=["m/a:free"])
        with pytest.raises(llm.LLMQuotaError):
            await llm.complete_text("prompt", models=["m/a:free"])

        assert completions.calls == 1, "the second analysis rediscovered a known fact"

    @pytest.mark.asyncio
    async def test_the_block_names_a_time(self, monkeypatch):
        install(monkeypatch, lambda n: rate_limit_error(quota_message(reset_in_s=3600)))

        with pytest.raises(llm.LLMQuotaError):
            await llm.complete_json("prompt", Simple, models=["m/a:free"])

        blocked_until = llm.quota_blocked_until()
        assert blocked_until is not None
        assert 3500 < blocked_until - time.time() < 3700

    @pytest.mark.asyncio
    async def test_an_unreported_reset_holds_briefly_not_forever(self, monkeypatch):
        """A misread error must not disable the feature for the life of the
        process, so a block with no reported reset is a short one."""
        message = "Error code: 429 - {'error': {'message': 'quota: daily limit reached'}}"
        install(monkeypatch, lambda n: rate_limit_error(message))

        with pytest.raises(llm.LLMQuotaError):
            await llm.complete_json("prompt", Simple, models=["m/a:free"])

        blocked_until = llm.quota_blocked_until()
        assert blocked_until is not None
        assert blocked_until - time.time() < 3600

    def test_the_block_clears_itself_when_the_window_passes(self):
        llm._block_until(time.time() - 1)
        assert llm.quota_blocked_until() is None

    @pytest.mark.asyncio
    async def test_reset_lets_calls_through_again(self, monkeypatch):
        outcomes = [rate_limit_error(quota_message()), VALID, VALID]
        completions = install(monkeypatch, lambda n: outcomes[min(n - 1, len(outcomes) - 1)])

        with pytest.raises(llm.LLMQuotaError):
            await llm.complete_json("prompt", Simple, models=["m/a:free"])

        llm.reset_quota_block()
        result = await llm.complete_json("prompt", Simple, models=["m/a:free"])

        assert result.score == 72
        assert completions.calls == 2


class TestReportedAvailability:
    def test_available_when_nothing_is_wrong(self, monkeypatch):
        assert llm.availability() == {"available": True, "reason": None, "retry_at": None}

    def test_quota_exhaustion_reports_when_it_returns(self):
        llm._block_until(time.time() + 600)
        state = llm.availability()
        assert state["available"] is False
        assert state["reason"] == "quota_exhausted"
        assert state["retry_at"] is not None

    def test_a_missing_key_is_a_different_answer(self, monkeypatch):
        monkeypatch.setattr(settings, "openrouter_api_key", "", raising=False)
        state = llm.availability()
        assert state["available"] is False
        assert state["reason"] == "not_configured"


class TestTheServicesAbove:
    @pytest.mark.asyncio
    async def test_the_evaluator_degrades_rather_than_raising(self, monkeypatch):
        from services import llm_evaluator

        llm_evaluator._cache.clear()
        install(monkeypatch, lambda n: rate_limit_error(quota_message()))

        result = await llm_evaluator.llm_master_evaluate("resume text", "job description")
        assert result is None

    @pytest.mark.asyncio
    async def test_the_skill_agent_reports_a_failed_call(self, monkeypatch):
        from services import skill_agent

        skill_agent._cache.clear()
        install(monkeypatch, lambda n: rate_limit_error(quota_message()))

        result = await skill_agent.extract_with_agent("resume text")
        assert result.called is True
        assert result.failed is True
        assert result.verified == {}

    @pytest.mark.asyncio
    async def test_both_agents_together_cost_one_request(self, monkeypatch):
        """The log showed the evaluator and the extractor failing in lockstep,
        because each walked the whole ladder independently."""
        import asyncio

        from services import llm_evaluator, skill_agent

        llm_evaluator._cache.clear()
        skill_agent._cache.clear()
        completions = install(monkeypatch, lambda n: rate_limit_error(quota_message()))

        await asyncio.gather(
            llm_evaluator.llm_master_evaluate("resume text", "job description"),
            skill_agent.extract_with_agent("resume text"),
        )

        assert completions.calls <= 2, (
            "each agent may discover the spent allowance once; neither may retry"
        )
