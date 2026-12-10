"""Path boundaries, source snapshots, and conservative Markdown validation."""
import hashlib
import html
import re
from pathlib import Path

# Share retrieval limits, slug syntax, and common credential-pattern checks.
MAX_SOURCE_BYTES = 100_000
SLUG = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}\Z")
SECRET_PATTERN = re.compile(r"nvapi-[A-Za-z0-9_-]+|gh[pousr]_[A-Za-z0-9]+|sk-[A-Za-z0-9]{16,}")


# Identify UTF-8 text by SHA-256 for review binding and changed-file checks.
def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# Restrict a lowercase slug to one Markdown file within the requested repository folder.
def bounded_path(root: Path, folder: str, project: str) -> Path:
    if not SLUG.fullmatch(project):
        raise ValueError("Use a lowercase project slug containing letters, numbers, - or _.")
    root = root.resolve()
    directory = root / folder
    # Reject symlinks even when they point back inside the boundary.
    if directory.is_symlink() or not directory.resolve().is_relative_to(root):
        raise ValueError("Unsafe document directory.")
    path = directory / f"{project}.md"
    if path.is_symlink() or path.resolve().parent != directory.resolve():
        raise ValueError("Unsafe document path.")
    return path


# Reject missing, oversized, empty, or secret-like source notes before model use.
def read_notes(root: Path, project: str, *, directory: Path | None = None) -> str:
    from portfolio_agent.knowledge import knowledge_directory, source_path
    path = source_path(directory if directory is not None else knowledge_directory(root), project)
    if not path.is_file():
        raise ValueError("Project documentation not found.")
    if path.stat().st_size > MAX_SOURCE_BYTES:
        raise ValueError("Source exceeds the 100 KB retrieval limit.")
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        raise ValueError("Project documentation is empty.")
    if SECRET_PATTERN.search(text):
        raise ValueError("Possible secret in source notes; remove it before model retrieval.")
    return text


# Snapshot the current destination text, using None when no page exists.
def target_digest(root: Path, project: str) -> str | None:
    path = bounded_path(root, "docs", project)
    return digest(path.read_text(encoding="utf-8")) if path.exists() else None


# Collect structural, markup, citation, and literal-quote errors for bounded retry.
def validate_draft(draft: str, notes: str, project: str) -> list[str]:
    """Validate structure and literal evidence; semantic review is still human."""
    errors = []
    # Check size and structure before evaluating markup and evidence requirements.
    if len(draft.encode("utf-8")) > 50_000:
        errors.append("Draft exceeds 50 KB.")
    if not draft.startswith("# ") or "\n## " not in draft:
        errors.append("Use a title and at least one second-level heading.")
    if re.search(r"<[^>]+>|!\[|```|\]\(|\]\[|^\s*\[[^]]+\]:|javascript:|data:", draft, re.I | re.M):
        errors.append("Draft must be plain Markdown without HTML, images, links, or code fences.")
    if SECRET_PATTERN.search(draft):
        errors.append("Possible secret in draft.")
    if "verify" not in draft.lower():
        errors.append("Include an explicit verification notice.")
    # Require an explicit source reference and a human verification notice.
    citation = f"[source: knowledge/{project}.md]"
    if citation not in draft:
        errors.append("Missing source citation.")
    # Model must provide at least one exact quote. This is a grounding check,
    # not an entailment proof for surrounding prose.
    quotes = re.findall(r"^> (.+)$", draft, re.M)
    if not quotes or any(quote not in notes for quote in quotes):
        errors.append("Evidence quotes must match the source exactly.")
    if re.search(r"illustrative", notes, re.I) and "illustrative" not in draft.lower():
        errors.append("Illustrative sources must remain labeled illustrative.")
    return errors


# Only synthetic public samples may carry a full snapshot into a proposed page.
def render_page(draft: str, project: str, source_hash: str, notes: str, *, include_snapshot=False) -> str:
    # Private notes remain in local checkpoints; publication includes only the
    # reviewed prose and a logical source label, never the private filesystem path.
    page = (draft.rstrip() + "\n\n---\n\n"
            f"Source: `knowledge/{project}.md` · SHA-256: `{source_hash}`\n\n")
    if include_snapshot:
        return (page + '<details class="source-snapshot"><summary>Read the exact sample source snapshot</summary>'
                f"<pre>{html.escape(notes)}</pre></details>\n")
    return page + "Private source notes omitted. Review all quoted text before publication.\n"
