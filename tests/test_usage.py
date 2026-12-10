"""Exercise usage reporting through the real agent loop, without network calls."""
import json
import os

import pytest
from langchain_core.messages import AIMessage

import main
from agent_monitor import AgentLoopError, LoopGuardMiddleware
from portfolio_agent.offline import ToolCallingFakeModel
from portfolio_agent import usage as usage_module


# Build deterministic provider-like token metadata, including a reasoning-token detail.
def tokens(input_tokens, output_tokens):
    return {"input_tokens": input_tokens, "output_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
            "output_token_details": {"reasoning": 1 if output_tokens else 0}}


# Script discovery, retrieval, and a final answer with configurable usage on each response.
def responses(usages):
    return [
        AIMessage(content="", tool_calls=[
            {"id": "list", "name": "list_projects", "args": {}}],
            usage_metadata=usages[0]),
        AIMessage(content="", tool_calls=[
            {"id": "read", "name": "read_project", "args": {"project_name": "alpha"}}],
            usage_metadata=usages[1]),
        AIMessage(content="# Draft", usage_metadata=usages[2]),
    ]


# Patch paths and NVIDIA configuration to an isolated, network-free test project.
@pytest.fixture
def project(tmp_path, monkeypatch):
    knowledge = tmp_path / "knowledge"
    knowledge.mkdir()
    (knowledge / "alpha.md").write_text("Source notes", encoding="utf-8")
    monkeypatch.setattr(main, "BASE_DIR", tmp_path)
    monkeypatch.setattr(main, "KNOWLEDGE_DIR", knowledge)
    monkeypatch.setattr(main, "load_dotenv", lambda *args: None)
    monkeypatch.setenv("NVIDIA_API_KEY", "not-a-real-key")
    monkeypatch.setenv("NVIDIA_MODEL", "test-model")
    return tmp_path


# Read saved usage JSON lines back into dictionaries for behavioral assertions.
def records(root):
    return [json.loads(line) for line in
            (root / ".portfolio-agent" / "usage.jsonl").read_text().splitlines()]


# Verify that aggregates every call and resets between attempts.
def test_aggregates_every_call_and_resets_between_attempts(project, monkeypatch, capsys):
    monkeypatch.setattr(main, "ChatNVIDIA", lambda **kwargs: ToolCallingFakeModel(
        responses=responses([tokens(10, 2), tokens(20, 3), tokens(30, 5)])))
    assert main.generate_draft("alpha", "Source notes") == "# Draft"
    assert main.generate_draft("alpha", "Source notes", errors=["Fix heading"]) == "# Draft"
    first, second = records(project)
    for record in (first, second):
        assert record["model"] == "test-model"
        assert record["project"] == "alpha"
        assert record["status"] == "success"
        assert record["usage_status"] == "complete"
        assert record["model_calls"] == record["calls_with_usage"] == 3
        assert (record["input_tokens"], record["output_tokens"], record["total_tokens"]) == (60, 10, 70)
        assert record["output_token_details"]["reasoning"] == 3
    assert not first["is_retry"] and second["is_retry"]
    assert first["attempt_id"] != second["attempt_id"]
    assert os.stat(project / ".portfolio-agent" / "usage.jsonl").st_mode & 0o777 == 0o600
    output = capsys.readouterr()
    assert "total=70" in output.err
    assert "Token usage" not in output.out
    assert "Source notes" not in json.dumps(first)


# Verify that missing counts are not zero.
@pytest.mark.parametrize("usages,expected_status,expected_total", [
    ([None, None, None], "unavailable", None),
    ([tokens(10, 2), None, tokens(30, 5)], "partial", 47),
    ([tokens(0, 0)] * 3, "complete", 0),
])
def test_missing_counts_are_not_zero(project, monkeypatch, usages, expected_status, expected_total):
    monkeypatch.setattr(main, "ChatNVIDIA", lambda **kwargs: ToolCallingFakeModel(
        responses=responses(usages)))
    main.generate_draft("alpha", "Source notes")
    record = records(project)[0]
    assert record["usage_status"] == expected_status
    assert record["total_tokens"] == expected_total
    assert record["model_calls"] == 3


# Verify that loop guard stop keeps usage already reported.
def test_loop_guard_stop_keeps_usage_already_reported(project, monkeypatch):
    monkeypatch.setattr(main, "ChatNVIDIA", lambda **kwargs: ToolCallingFakeModel(
        responses=responses([tokens(10, 2), tokens(20, 3), tokens(30, 5)])))
    monkeypatch.setattr(main, "LoopGuardMiddleware", lambda: LoopGuardMiddleware(max_model_calls=1))
    with pytest.raises(AgentLoopError):
        main.generate_draft("alpha", "Source notes")
    record = records(project)[0]
    assert record["status"] == "error"
    assert record["error_type"] == "AgentLoopError"
    assert record["total_tokens"] == 12
    assert record["model_calls"] == 1


# Verify that provider error records partial usage without error contents.
def test_provider_error_records_partial_usage_without_error_contents(project, monkeypatch, capsys):
    # Simulate a provider failure after one response has already reported usage.
    class FailingModel(ToolCallingFakeModel):
        # Raise on the second scripted model request to exercise partial accounting on failure.
        def _generate(self, *args, **kwargs):
            if self.i == 1:
                raise RuntimeError("private-provider-error-contents")
            return super()._generate(*args, **kwargs)

    monkeypatch.setattr(main, "ChatNVIDIA", lambda **kwargs: FailingModel(
        responses=responses([tokens(10, 2), None, None])))
    with pytest.raises(ValueError, match="Model request failed"):
        main.generate_draft("alpha", "Source notes")
    record = records(project)[0]
    assert record["status"] == "error"
    assert record["usage_status"] == "partial"
    assert record["model_calls"] == 2
    assert record["calls_with_usage"] == 1
    assert record["total_tokens"] == 12
    assert "private-provider-error-contents" not in json.dumps(record) + capsys.readouterr().err


# Verify that offline is explicit and does not claim zero tokens.
def test_offline_is_explicit_and_does_not_claim_zero_tokens(project):
    main.generate_draft("alpha", "Source notes", offline=True)
    record = records(project)[0]
    assert record["usage_status"] == "offline"
    assert record["model"] == "offline-scripted"
    assert record["total_tokens"] is None
    assert record["model_calls"] == 3


# Verify that logging failure does not replace original result or error.
def test_logging_failure_does_not_replace_original_result_or_error(project, monkeypatch, capsys):
    # Simulate a log filesystem error without altering the drafting result or original exception.
    def fail(*args):
        raise OSError("private-filesystem-error")

    monkeypatch.setattr(usage_module, "_append_record", fail)
    assert main.generate_draft("alpha", "Source notes", offline=True)
    with pytest.raises(RuntimeError, match="original-error"):
        with usage_module.track_usage(project, project="alpha", model="test-model"):
            raise RuntimeError("original-error")
    output = capsys.readouterr().err
    assert "Token usage log could not be saved" in output
    assert "private-filesystem-error" not in output


# Verify that usage log refuses symlink.
def test_usage_log_refuses_symlink(project, capsys):
    outside = project / "outside.jsonl"
    outside.write_text("preserve\n")
    directory = project / ".portfolio-agent"
    directory.mkdir()
    (directory / "usage.jsonl").symlink_to(outside)
    with usage_module.track_usage(project, project="alpha", model="test-model"):
        pass
    assert outside.read_text() == "preserve\n"
    assert "Token usage log could not be saved" in capsys.readouterr().err
