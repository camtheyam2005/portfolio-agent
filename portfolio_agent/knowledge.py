"""Select public sample evidence or an explicitly configured external notes folder."""
import os
from pathlib import Path

from dotenv import dotenv_values


def knowledge_directory(root: Path) -> Path:
    root = root.resolve()
    samples = root / "examples" / "knowledge"
    configured = os.environ.get("PORTFOLIO_KNOWLEDGE_DIR")
    if configured is None:
        configured = dotenv_values(root / ".env").get("PORTFOLIO_KNOWLEDGE_DIR")
    if not configured:
        return samples
    directory = Path(configured).expanduser()
    if not directory.is_absolute():
        raise ValueError("PORTFOLIO_KNOWLEDGE_DIR must be an absolute path outside the checkout.")
    if directory.resolve() != samples.resolve() and directory.resolve().is_relative_to(root):
        raise ValueError("Private notes must be outside the checkout; use examples/knowledge for public samples.")
    if not directory.is_dir():
        raise ValueError("Configured knowledge directory does not exist; samples were not substituted.")
    return directory


def source_path(directory: Path, project: str) -> Path:
    from portfolio_agent.safety import SLUG
    if not SLUG.fullmatch(project):
        raise ValueError("Use a lowercase project slug containing letters, numbers, - or _.")
    path = directory / f"{project}.md"
    if (any(parent.is_symlink() for parent in (directory, *directory.parents))
            or path.is_symlink() or path.resolve().parent != directory.resolve()):
        raise ValueError("Unsafe source path.")
    return path
