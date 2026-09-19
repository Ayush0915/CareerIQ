"""The extraction agent's cache.

The evaluator has cached its results since it was written; this agent shipped
without one. That was not a missing micro-optimisation: the two agents run
together on every analysis, so an uncached extractor halved how many analyses
a 50-request daily allowance could serve, and re-running an unchanged resume
against a second job posting paid for the same extraction twice.
"""
import pytest
from core.config import settings
from services import skill_agent
from services.skill_agent import AgentResult, ExtractedSkill, SkillExtraction, extract_with_agent

RESUME = "Built a Kubernetes operator in Go to roll out schema migrations safely."
OTHER_RESUME = "Maintained a Django monolith and its Postgres read replicas."


def extraction(skill: str, quote: str) -> SkillExtraction:
    return SkillExtraction(skills=[ExtractedSkill(skill=skill, quote=quote)])


class StubLLM:
    """Counts calls, so a cache hit is observable rather than asserted about."""

    def __init__(self, result):
        self.result = result
        self.calls = 0

    async def __call__(self, *args, **kwargs):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    skill_agent._cache.clear()
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key", raising=False)
    yield
    skill_agent._cache.clear()


@pytest.mark.asyncio
async def test_the_same_resume_is_extracted_once(monkeypatch):
    stub = StubLLM(extraction("kubernetes", "Built a Kubernetes operator in Go"))
    monkeypatch.setattr(skill_agent.llm, "complete_json", stub)

    first = await extract_with_agent(RESUME)
    second = await extract_with_agent(RESUME)

    assert "kubernetes" in first.verified
    assert second.verified == first.verified
    assert stub.calls == 1, "an unchanged resume must not spend a second request"


@pytest.mark.asyncio
async def test_a_second_posting_reuses_the_first_extraction(monkeypatch):
    """Keyed on the resume alone, because the job description is not in this
    agent's prompt — the common case is one resume against several postings."""
    stub = StubLLM(extraction("go", "Built a Kubernetes operator in Go"))
    monkeypatch.setattr(skill_agent.llm, "complete_json", stub)

    await extract_with_agent(RESUME, {"email": "a@b.com"})
    await extract_with_agent(RESUME, {"email": "a@b.com"})

    assert stub.calls == 1


@pytest.mark.asyncio
async def test_a_different_resume_is_a_miss(monkeypatch):
    stub = StubLLM(extraction("django", "Maintained a Django monolith"))
    monkeypatch.setattr(skill_agent.llm, "complete_json", stub)

    await extract_with_agent(RESUME)
    await extract_with_agent(OTHER_RESUME)

    assert stub.calls == 2


@pytest.mark.asyncio
async def test_an_expired_entry_is_refetched(monkeypatch):
    stub = StubLLM(extraction("go", "Built a Kubernetes operator in Go"))
    monkeypatch.setattr(skill_agent.llm, "complete_json", stub)

    await extract_with_agent(RESUME)
    key, (stored_at, value) = next(iter(skill_agent._cache.store.items()))
    skill_agent._cache.store[key] = (stored_at - (skill_agent._cache.ttl_s + 5), value)

    await extract_with_agent(RESUME)
    assert stub.calls == 2


@pytest.mark.asyncio
async def test_a_failure_is_not_cached(monkeypatch):
    """A failure says something about today's quota or the network, not about
    this resume. Caching it would keep the agent silent for an hour after a
    single blip."""
    failing = StubLLM(skill_agent.llm.LLMError("provider unavailable"))
    monkeypatch.setattr(skill_agent.llm, "complete_json", failing)

    failed = await extract_with_agent(RESUME)
    assert failed == AgentResult(called=True, failed=True)

    working = StubLLM(extraction("go", "Built a Kubernetes operator in Go"))
    monkeypatch.setattr(skill_agent.llm, "complete_json", working)
    recovered = await extract_with_agent(RESUME)

    assert working.calls == 1
    assert "go" in recovered.verified


@pytest.mark.asyncio
async def test_no_key_means_no_cache_entry(monkeypatch):
    """Without a key the agent never ran, so there is nothing to remember —
    and caching the empty result would hide the agent after a key is added."""
    monkeypatch.setattr(settings, "openrouter_api_key", "", raising=False)
    result = await extract_with_agent(RESUME)

    assert result == AgentResult()
    assert len(skill_agent._cache) == 0
