"""Behavioral checks for the durable human boundary, all without network."""
import contextlib
import io
from unittest.mock import patch

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

import main
from portfolio_agent.cli import checkpoint
from portfolio_agent.github import create_pr
from portfolio_agent.safety import bounded_path, digest, read_notes, validate_draft
from portfolio_agent.workflow import build_workflow


# Provide temporary source and destination files for approval-workflow tests.
@pytest.fixture
def root(tmp_path):
    (tmp_path / "examples/knowledge").mkdir(parents=True)
    (tmp_path / "examples/knowledge" / "alpha.md").write_text("# Alpha\n\nStatus: In development\n")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "alpha.md").write_text("Existing page\n")
    return tmp_path


# Provide a minimal valid draft with an exact evidence quote and source citation.
def draft(project="alpha"):
    return f"# Alpha\n\nVerify before publication.\n\n## Evidence\n\n> Status: In development\n\n[source: knowledge/{project}.md]\n"


# Build a workflow with a deterministic generator and optional persistent saver.
def graph_for(root, saver=None, generator=None):
    return build_workflow(root, generator or (lambda *args: draft()), saver or InMemorySaver())


CONFIG = {"configurable": {"thread_id": "review-test"}}


# Resume the interrupted test workflow with the digest of the reviewed page.
def approve(graph, state):
    return graph.invoke(Command(resume={"action": "approve", "digest": state["digest"]}), CONFIG)


# Verify that interrupt has no site side effect.
def test_interrupt_has_no_site_side_effect(root):
    graph = graph_for(root)
    state = graph.invoke({"project": "alpha"}, CONFIG)
    assert state["status"] == "pending"
    assert graph.get_state(CONFIG).next == ("review",)
    assert (root / "docs" / "alpha.md").read_text() == "Existing page\n"
    assert not (root / ".portfolio-agent").exists()


# Verify that approval writes exact reviewed page with snapshot.
def test_approval_writes_exact_reviewed_page_with_snapshot(root):
    graph = graph_for(root)
    state = graph.invoke({"project": "alpha"}, CONFIG)
    final = approve(graph, state)
    assert final["status"] == "written"
    page = (root / "docs" / "alpha.md").read_text()
    assert digest(page) == state["digest"]
    assert "Read the exact sample source snapshot" in page


# Verify that reject does not write.
def test_reject_does_not_write(root):
    graph = graph_for(root)
    graph.invoke({"project": "alpha"}, CONFIG)
    result = graph.invoke(Command(resume={"action": "reject"}), CONFIG)
    assert result["status"] == "rejected"
    assert (root / "docs" / "alpha.md").read_text() == "Existing page\n"


# Verify that wrong digest cannot write.
def test_wrong_digest_cannot_write(root):
    graph = graph_for(root)
    graph.invoke({"project": "alpha"}, CONFIG)
    with pytest.raises(ValueError, match="digest"):
        graph.invoke(Command(resume={"action": "approve", "digest": "wrong"}), CONFIG)
    assert (root / "docs" / "alpha.md").read_text() == "Existing page\n"


# Verify that changed files block approved write.
@pytest.mark.parametrize("folder", ["examples/knowledge", "docs"])
def test_changed_files_block_approved_write(root, folder):
    graph = graph_for(root)
    state = graph.invoke({"project": "alpha"}, CONFIG)
    (root / folder / "alpha.md").write_text("Changed after review\n")
    with pytest.raises(ValueError, match="changed after drafting"):
        approve(graph, state)
    if folder == "docs":
        assert (root / "docs" / "alpha.md").read_text() == "Changed after review\n"
    else:
        assert (root / "docs" / "alpha.md").read_text() == "Existing page\n"


# Verify that sqlite resume survives new graph without model.
def test_sqlite_resume_survives_new_graph_without_model(root):
    with checkpoint(root, True) as saver:
        state = graph_for(root, saver).invoke({"project": "alpha"}, CONFIG)
    # Fail if resuming a saved review incorrectly invokes the draft generator again.
    def forbidden(*args):
        pytest.fail("Resume should never call a model")
    with checkpoint(root, True) as saver:
        final = approve(graph_for(root, saver, forbidden), state)
    assert final["status"] == "written"


# Verify that validation retry is bounded.
def test_validation_retry_is_bounded(root):
    attempts = []
    # Count invalid generation attempts so the retry limit can be asserted.
    def invalid(*args):
        attempts.append(args)
        return "Unstructured, uncited draft"
    state = graph_for(root, generator=invalid).invoke({"project": "alpha"}, CONFIG)
    assert state["status"] == "invalid"
    assert len(attempts) == 2
    assert attempts[1][-1]
    assert (root / "docs" / "alpha.md").read_text() == "Existing page\n"


# Verify that path rejection before model.
@pytest.mark.parametrize("unsafe", ["../escape", "/tmp/escape", "a/b", "a\\b", "..", "a:b", "a\n", "-x"])
def test_path_rejection_before_model(root, unsafe):
    with pytest.raises(ValueError):
        bounded_path(root, "docs", unsafe)


# Verify that symlink destination rejected.
def test_symlink_destination_rejected(root, tmp_path):
    outside = tmp_path / "outside.md"
    outside.write_text("private")
    path = root / "docs" / "alpha.md"
    path.unlink()
    path.symlink_to(outside)
    with pytest.raises(ValueError, match="Unsafe"):
        graph_for(root).invoke({"project": "alpha"}, CONFIG)
    assert outside.read_text() == "private"


# Verify that symlink checkpoint rejected.
def test_symlink_checkpoint_rejected(root):
    (root / ".portfolio-agent").symlink_to(root / "docs", target_is_directory=True)
    with pytest.raises(ValueError, match="Unsafe"):
        with checkpoint(root, True):
            pass


# Verify that unsafe generated content rejected.
@pytest.mark.parametrize("bad", ["<script>alert(1)</script>", "[go](https://evil.test)",
                                  "![img](file:///etc/passwd)", "[ref]: https://evil.test", "nvapi-fakeSecret"])
def test_unsafe_generated_content_rejected(bad):
    assert validate_draft(draft() + bad, "Status: In development", "alpha")


# Verify that fabricated quote rejected.
def test_fabricated_quote_rejected():
    assert validate_draft(draft(), "Status: completed", "alpha")


# Verify that source size and secret limits.
def test_source_size_and_secret_limits(root):
    source = root / "examples/knowledge" / "alpha.md"
    source.write_text("x" * 100_001)
    with pytest.raises(ValueError, match="100 KB"):
        read_notes(root, "alpha")
    source.write_text("nvapi-exampleTokenForTesting")
    with pytest.raises(ValueError, match="secret"):
        read_notes(root, "alpha")


# Verify that real langchain offline tools and no default write.
def test_real_langchain_offline_tools_and_no_default_write(root):
    with patch.object(main, "BASE_DIR", root), patch.object(main, "KNOWLEDGE_DIR", root / "examples/knowledge"), \
         patch.object(main, "ChatNVIDIA", side_effect=AssertionError("Network model called")), \
         contextlib.redirect_stdout(io.StringIO()) as output:
        main.main(["alpha", "--offline"])
    assert "read_project" in output.getvalue()
    assert "Dry run" in output.getvalue()
    assert (root / "docs" / "alpha.md").read_text() == "Existing page\n"


# Verify that model must retrieve source.
def test_model_must_retrieve_source(root):
    from langchain_core.messages import AIMessage
    with patch.object(main, "create_agent") as factory, patch.object(main, "ChatNVIDIA"), \
         patch.object(main, "load_dotenv"), patch.dict("os.environ", {"NVIDIA_API_KEY": "test-key"}):
        factory.return_value.invoke.return_value = {"messages": [AIMessage(content=draft())]}
        with pytest.raises(ValueError, match="retrieve"):
            main.generate_draft("alpha", read_notes(root, "alpha"))


# Verify that pr plan never executes without separate approval.
def test_pr_plan_never_executes_without_separate_approval(root):
    graph = graph_for(root)
    state = graph.invoke({"project": "alpha"}, CONFIG)
    state = approve(graph, state)
    with patch("subprocess.run", side_effect=AssertionError("Unexpected command")), \
         contextlib.redirect_stdout(io.StringIO()) as output:
        create_pr(root, state)
    assert "Plan only" in output.getvalue()
    with pytest.raises(ValueError, match="digest"):
        create_pr(root, state, execute=True, approval_digest="wrong")
