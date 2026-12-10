"""Verify that the maintained brief is usable without expanding agent authority."""
import contextlib
import io
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

from langchain.agents import create_agent

import main
from portfolio_agent.design import get_design_direction
from portfolio_agent.offline import offline_model
from portfolio_agent.safety import validate_draft


def test_design_brief_cli_needs_no_model_or_storage(tmp_path):
    with patch.object(main, "BASE_DIR", tmp_path), \
         patch.object(main, "ChatNVIDIA", side_effect=AssertionError("Unexpected inference")), \
         contextlib.redirect_stdout(io.StringIO()) as output:
        main.main(["--design-brief"])
    assert output.getvalue().strip() == get_design_direction.invoke({}).strip()
    assert not list(tmp_path.iterdir())


def test_real_agent_can_read_house_style_and_still_return_a_valid_draft(tmp_path):
    knowledge = tmp_path / "knowledge"
    knowledge.mkdir()
    notes = "# Alpha\n\nStatus: In development\n"
    (knowledge / "alpha.md").write_text(notes)
    with patch.object(main, "KNOWLEDGE_DIR", knowledge):
        agent = create_agent(model=offline_model("alpha", notes),
                             tools=[main.list_projects, main.read_project, get_design_direction])
        result = agent.invoke({"messages": [{"role": "user", "content": "Draft alpha"}]})
    design_messages = [message for message in result["messages"]
                       if message.type == "tool" and message.name == "get_design_direction"]
    assert len(design_messages) == 1
    assert design_messages[0].status == "success"
    assert design_messages[0].content == get_design_direction.invoke({})
    assert validate_draft(result["messages"][-1].text, notes, "alpha") == []
    assert not (tmp_path / "docs").exists()


def test_installed_cli_can_find_its_bundled_brief_from_another_directory(tmp_path):
    executable = Path(sys.executable).parent / "portfolio-agent"
    env = dict(os.environ)
    env.pop("PORTFOLIO_ROOT", None)
    result = subprocess.run([str(executable), "--design-brief"], cwd=tmp_path,
                            env=env, text=True, capture_output=True, check=True)
    assert result.stdout.strip() == get_design_direction.invoke({}).strip()
    assert not result.stderr
    assert not list(tmp_path.iterdir())
