"""Exercise private-source boundaries, publication output, and resumable approval."""
from pathlib import Path
import os
import subprocess
import sys

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

import main
from portfolio_agent.knowledge import knowledge_directory, source_path
from portfolio_agent.safety import digest, read_notes
from portfolio_agent.workflow import build_workflow, review_diff


@pytest.fixture
def evidence(tmp_path, monkeypatch):
    monkeypatch.delenv("PORTFOLIO_KNOWLEDGE_DIR", raising=False)
    root = tmp_path / "checkout"
    samples = root / "examples/knowledge"
    samples.mkdir(parents=True)
    (samples / "alpha.md").write_text("Public sample evidence\n")
    private = tmp_path / "private"
    private.mkdir()
    (private / "alpha.md").write_text("Approved public statement\nPRIVATE_APPENDIX_DO_NOT_PUBLISH\n")
    return root, samples, private


def proposal(*args):
    return "# Alpha\n\nVerify before publication.\n\n## Evidence\n\n> Approved public statement\n\n[source: knowledge/alpha.md]\n"


def test_default_ignores_legacy_checkout_notes(evidence):
    root, samples, _ = evidence
    (root / "knowledge").mkdir()
    (root / "knowledge/alpha.md").write_text("Unexpected legacy private notes")
    assert knowledge_directory(root) == samples
    assert read_notes(root, "alpha") == "Public sample evidence\n"


def test_env_and_dotenv_select_same_external_source(evidence, monkeypatch):
    root, _, private = evidence
    (root / ".env").write_text(f"PORTFOLIO_KNOWLEDGE_DIR={private}\n")
    assert knowledge_directory(root) == private
    monkeypatch.setenv("PORTFOLIO_KNOWLEDGE_DIR", str(root / "examples/knowledge"))
    assert read_notes(root, "alpha") == "Public sample evidence\n"


@pytest.mark.parametrize("location", ["relative", "internal", "missing"])
def test_bad_private_configuration_fails_without_sample_fallback(evidence, monkeypatch, location):
    root, _, _ = evidence
    values = {"relative": "../private", "internal": str(root / "docs"),
              "missing": str(root.parent / "missing")}
    monkeypatch.setenv("PORTFOLIO_KNOWLEDGE_DIR", values[location])
    with pytest.raises(ValueError):
        knowledge_directory(root)


def test_private_retrieval_still_rejects_symlinks_traversal_and_secrets(evidence, monkeypatch):
    root, samples, private = evidence
    monkeypatch.setenv("PORTFOLIO_KNOWLEDGE_DIR", str(private))
    (private / "escape.md").symlink_to(samples / "alpha.md")
    for project in ("../alpha", "escape"):
        with pytest.raises(ValueError):
            read_notes(root, project)
    (private / "secret.md").write_text("nvapi-exampleSecretForTest")
    with pytest.raises(ValueError, match="secret"):
        read_notes(root, "secret")
    alias = root.parent / "alias"
    alias.symlink_to(private, target_is_directory=True)
    with pytest.raises(ValueError, match="Unsafe"):
        source_path(alias, "alpha")


def test_private_appendix_never_enters_reviewed_or_written_page(evidence):
    root, _, private = evidence
    graph = build_workflow(root, proposal, InMemorySaver(), knowledge_dir=private)
    config = {"configurable": {"thread_id": "private"}}
    state = graph.invoke({"project": "alpha"}, config)
    assert "PRIVATE_APPENDIX" in state["notes"]  # Checkpoint remains private local data.
    assert "PRIVATE_APPENDIX" not in state["page"]
    assert str(private) not in state["page"]
    assert "source-snapshot" not in state["page"]
    assert "Private source" in review_diff(root, state)
    graph.invoke(Command(resume={"action": "approve", "digest": state["digest"]}), config)
    published = (root / "docs/alpha.md").read_text()
    assert digest(published) == state["digest"]
    assert "PRIVATE_APPENDIX" not in published


def test_switching_source_location_blocks_resumed_approval(evidence):
    root, _, private = evidence
    saver = InMemorySaver()
    config = {"configurable": {"thread_id": "switch"}}
    state = build_workflow(root, proposal, saver, knowledge_dir=private).invoke({"project": "alpha"}, config)
    other = root.parent / "other"
    other.mkdir()
    (other / "alpha.md").write_text((private / "alpha.md").read_text())
    resumed = build_workflow(root, proposal, saver, knowledge_dir=other)
    with pytest.raises(ValueError, match="Source location changed"):
        resumed.invoke(Command(resume={"action": "approve", "digest": state["digest"]}), config)
    assert not (root / "docs/alpha.md").exists()


def test_cli_uses_external_notes_for_both_workflow_and_model_tools(evidence):
    root, _, private = evidence
    env = dict(os.environ, PORTFOLIO_ROOT=str(root), PORTFOLIO_KNOWLEDGE_DIR=str(private))
    result = subprocess.run([sys.executable, str(Path(main.__file__)), "alpha", "--offline", "--stage"],
                            env=env, cwd=root, text=True, capture_output=True, check=True)
    assert "Private source" in result.stdout
    assert "Review ID:" in result.stdout
    assert not (root / "docs/alpha.md").exists()


def test_public_sample_workflow_still_has_a_labeled_snapshot(evidence):
    root, samples, _ = evidence
    (samples / "alpha.md").write_text("Approved public statement\n")
    state = build_workflow(root, proposal, InMemorySaver()).invoke(
        {"project": "alpha"}, {"configurable": {"thread_id": "sample"}})
    assert "Read the exact sample source snapshot" in state["page"]
    assert state["source_is_sample"] is True
