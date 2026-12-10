import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from langchain_core.messages import AIMessage, ToolMessage

import main


# Exercise CLI dispatch and error handling without live model requests.
class ProjectSelectionTests(unittest.TestCase):
    # Create isolated test files and patch repository paths so the real checkout stays untouched.
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.knowledge = self.root / "knowledge"
        self.knowledge.mkdir()
        for name in ("alpha", "beta"):
            (self.knowledge / f"{name}.md").write_text(name, encoding="utf-8")
        for attribute, value in (
            ("BASE_DIR", self.root),
            ("KNOWLEDGE_DIR", self.knowledge.resolve()),
        ):
            patcher = patch.object(main, attribute, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    # Verify that listing needs no model or api key.
    def test_listing_needs_no_model_or_api_key(self):
        with patch.object(main, "ChatNVIDIA") as model:
            for args in ([], ["--list"]):
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    main.main(args)
                self.assertIn("alpha", output.getvalue())
                self.assertIn("beta", output.getvalue())
            model.assert_not_called()

    # Verify that each project gets its own request without unapproved write.
    def test_each_project_gets_its_own_request_without_unapproved_write(self):
        with (
            patch.dict(os.environ, {"NVIDIA_API_KEY": "test-key"}),
            patch.object(main, "load_dotenv"),
            patch.object(main, "ChatNVIDIA"),
            patch.object(main, "create_agent") as create_agent,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            agent = create_agent.return_value
            for name in ("alpha", "beta"):
                draft = f"# {name}\n\nVerify before publishing.\n\n## Evidence\n\n> {name}\n\n[source: knowledge/{name}.md]"
                agent.invoke.return_value = {"messages": [
                    ToolMessage(name="list_projects", content='["alpha", "beta"]', tool_call_id="list"),
                    ToolMessage(name="read_project", content=name, tool_call_id="read"),
                    AIMessage(content=draft)]}
                main.main([name, "--prompt", "Keep it concise."])
                request = agent.invoke.call_args.args[0]["messages"][0]["content"]
                self.assertIn(repr(name), request)
                self.assertIn("Keep it concise.", request)
                self.assertFalse((self.root / "docs" / f"{name}.md").exists())
            self.assertTrue((self.root / ".portfolio-agent" / "usage.jsonl").is_file())
            self.assertFalse((self.root / ".portfolio-agent" / "reviews.sqlite3").exists())

    # Verify that invalid or missing project fails before model call.
    def test_invalid_or_missing_project_fails_before_model_call(self):
        with patch.object(main, "ChatNVIDIA") as model:
            for project in ("../outside", "missing"):
                with self.subTest(project=project), self.assertRaises(SystemExit):
                    main.main([project])
            model.assert_not_called()

    # Verify that guard and graph stops preserve existing draft.
    def test_guard_and_graph_stops_preserve_existing_draft(self):
        output = self.root / "docs" / "alpha.md"
        output.parent.mkdir()
        output.write_text("Existing draft\n", encoding="utf-8")
        with (
            patch.dict(os.environ, {"NVIDIA_API_KEY": "test-key"}),
            patch.object(main, "load_dotenv"),
            patch.object(main, "ChatNVIDIA"),
            patch.object(main, "create_agent") as create_agent,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            for error in (
                main.AgentLoopError("Repeated decision.", []),
                main.GraphRecursionError("Graph limit reached."),
            ):
                create_agent.return_value.invoke.side_effect = error
                with self.subTest(error=type(error).__name__):
                    with self.assertRaisesRegex(SystemExit, "No draft was saved"):
                        main.main(["alpha"])
                    self.assertEqual(
                        output.read_text(encoding="utf-8"), "Existing draft\n"
                    )


if __name__ == "__main__":
    unittest.main()
