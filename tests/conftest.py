"""Keep isolated tests independent of a developer's or CI's selected notes."""
import pytest


@pytest.fixture(autouse=True)
def isolate_source_configuration(monkeypatch):
    # Tests opt in to external evidence explicitly; otherwise use their own fixtures.
    # This also prevents local tests from accidentally reading a user's private notes.
    monkeypatch.delenv("PORTFOLIO_KNOWLEDGE_DIR", raising=False)
