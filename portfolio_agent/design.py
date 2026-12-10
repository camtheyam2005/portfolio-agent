"""Expose the portfolio's maintained art direction as a read-only agent tool."""
from pathlib import Path

from langchain.tools import tool


@tool
def get_design_direction() -> str:
    """Read the portfolio's visual direction and editorial case-study guidance.

    Use this when drafting or revising portfolio content. This tool returns
    trusted house guidance, not project evidence, and never modifies files.
    """
    return (Path(__file__).parent / "design" / "SKILL.md").read_text(encoding="utf-8")
