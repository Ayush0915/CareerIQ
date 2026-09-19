"""What the report says when the AI half of it is missing.

A missing ``llm_evaluation`` used to be indistinguishable from an evaluation
the model declined to give: the section simply was not in the payload and the
front end rendered nothing. Three causes — no key, a spent daily allowance, a
provider failure — all looked like the same blank space, and only one of them
has a time at which it fixes itself.
"""
import time

import pytest
from core import llm
from core.config import settings
from routers.analyze import _llm_status


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    llm.reset_quota_block()
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key", raising=False)
    yield
    llm.reset_quota_block()


class TestWhatTheUserIsTold:
    def test_quota_exhaustion_names_the_hour_it_returns(self):
        llm._block_until(time.time() + 3600)
        status = _llm_status(sections_present=False)

        assert status.available is False
        assert status.reason == "quota_exhausted"
        assert status.retry_at is not None
        assert 3500 < (status.retry_after_s or 0) < 3700
        assert "unavailable until" in status.message

    def test_a_plain_failure_says_so_without_promising_a_time(self):
        status = _llm_status(sections_present=False)
        assert status.reason == "failed"
        assert status.retry_at is None

    def test_a_successful_analysis_reports_the_model_it_used(self):
        status = _llm_status(sections_present=True)
        assert status.available is True
        assert status.model == settings.model_chain[0]
