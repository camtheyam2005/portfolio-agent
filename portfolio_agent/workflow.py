"""Persistent review boundary around a bounded read-only drafting agent."""
import difflib
import os
import tempfile
from pathlib import Path
from typing import TypedDict

from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt

from portfolio_agent.safety import (bounded_path, digest, read_notes, render_page,
                                    target_digest, validate_draft)
from portfolio_agent.knowledge import knowledge_directory


# Describe the evidence, proposed page, validation results, and review status shared by nodes.
class PortfolioState(TypedDict, total=False):
    project: str
    prompt: str
    notes: str
    source_hash: str
    source_directory: str
    source_is_sample: bool
    target_hash: str | None
    draft: str
    page: str
    digest: str
    errors: list[str]
    attempts: int
    status: str


# Connect deterministic review nodes around the supplied draft generator.
def build_workflow(root: Path, generator, checkpointer, *, knowledge_dir: Path | None = None):
    root = root.resolve()
    directory = knowledge_dir if knowledge_dir is not None else knowledge_directory(root)

    # Read the source and capture source/destination hashes before invoking the model.
    def retrieve(state):
        project = state["project"]
        notes = read_notes(root, project, directory=directory)
        return {"notes": notes, "source_hash": digest(notes), "attempts": 0,
                "source_directory": str(directory.resolve()),
                "source_is_sample": directory.resolve() == (root / "examples/knowledge").resolve(),
                "target_hash": target_digest(root, project), "errors": []}

    # Pass source, style guidance, and any validation feedback to one drafting attempt.
    def generate(state):
        draft = generator(state["project"], state["notes"], state.get("prompt", ""),
                          state.get("errors", []))
        return {"draft": draft, "attempts": state["attempts"] + 1}

    # Check the draft and render the exact page whose digest will bind approval.
    def validate(state):
        errors = validate_draft(state["draft"], state["notes"], state["project"])
        page = render_page(state["draft"], state["project"], state["source_hash"], state["notes"],
                           include_snapshot=state["source_is_sample"])
        return {"errors": errors, "page": page, "digest": digest(page),
                "status": "invalid" if errors else "pending"}

    # Send valid drafts to review, retry invalid drafts once, then stop.
    def route(state):
        if not state["errors"]:
            return "review"
        return "generate" if state["attempts"] < 2 else END

    # Pause durably for a human decision and require approval of this exact page digest.
    def review(state):
        # No side effects before interrupt: this node replays on resume.
        decision = interrupt({"project": state["project"], "digest": state["digest"],
                              "page": state["page"], "action": "approve or reject"})
        if not isinstance(decision, dict) or decision.get("action") != "approve":
            return {"status": "rejected"}
        if decision.get("digest") != state["digest"]:
            raise ValueError("Approval digest does not match the reviewed page.")
        return {"status": "approved"}

    # Recheck approval and file hashes, then atomically replace only the reviewed page.
    def write(state):
        if state["status"] != "approved" or digest(state["page"]) != state["digest"]:
            raise ValueError("A matching human approval is required.")
        if state.get("source_directory") != str(directory.resolve()):
            raise ValueError("Source location changed or review predates private-note separation; generate a fresh draft.")
        if digest(read_notes(root, state["project"], directory=directory)) != state["source_hash"]:
            raise ValueError("Source changed after drafting; generate a fresh draft.")
        target = bounded_path(root, "docs", state["project"])
        current = target_digest(root, state["project"])
        # Accept an already completed write after a crash before checkpoint save.
        if current == state["digest"]:
            return {"status": "written"}
        if current != state["target_hash"]:
            raise ValueError("Destination changed after drafting; generate a fresh draft.")
        target.parent.mkdir(parents=True, exist_ok=True)
        # Write beside the destination so os.replace can atomically install the completed file.
        descriptor, temp = tempfile.mkstemp(dir=target.parent, prefix=".portfolio-", suffix=".tmp")
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                stream.write(state["page"])
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, target)
        finally:
            Path(temp).unlink(missing_ok=True)
        return {"status": "written"}

    # Register nodes and transitions; validation alone decides whether retry or review comes next.
    graph = StateGraph(PortfolioState)
    for name, node in [("retrieve", retrieve), ("generate", generate),
                       ("validate", validate), ("review", review), ("write", write)]:
        graph.add_node(name, node)
    graph.add_edge(START, "retrieve")
    graph.add_edge("retrieve", "generate")
    graph.add_edge("generate", "validate")
    graph.add_conditional_edges("validate", route)
    graph.add_conditional_edges("review", lambda s: "write" if s["status"] == "approved" else END)
    graph.add_edge("write", END)
    return graph.compile(checkpointer=checkpointer)


# Show a unified comparison of the current page and the complete proposed replacement.
def review_diff(root: Path, state: dict) -> str:
    target = bounded_path(root, "docs", state["project"])
    old = target.read_text(encoding="utf-8") if target.exists() else ""
    notice = ("Private source: full notes are excluded, but the draft may quote or disclose them. Review before publishing.\n"
              if not state.get("source_is_sample", False) else "")
    return notice + "".join(difflib.unified_diff(old.splitlines(True), state["page"].splitlines(True),
                                         fromfile=f"docs/{state['project']}.md (current)",
                                         tofile=f"docs/{state['project']}.md (proposed)"))
