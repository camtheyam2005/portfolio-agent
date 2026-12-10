import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import main


# Exercise allowlisted retrieval against isolated temporary source files.
class ProjectToolsTests(unittest.TestCase):
    # Create isolated test files and patch repository paths so the real checkout stays untouched.
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.knowledge = self.root / "knowledge"
        self.knowledge.mkdir()
        self.patch = patch.object(main, "KNOWLEDGE_DIR", self.knowledge.resolve())
        self.patch.start()
        self.addCleanup(self.patch.stop)

    # Verify that lists only project markdown in stable order.
    def test_lists_only_project_markdown_in_stable_order(self):
        (self.knowledge / "zeta.md").write_text("Zeta", encoding="utf-8")
        (self.knowledge / "alpha.md").write_text("Alpha", encoding="utf-8")
        (self.knowledge / "image.png").write_bytes(b"image")
        (self.knowledge / "folder.md").mkdir()
        self.assertEqual(main.list_projects.invoke({}), ["alpha", "zeta"])

    # Verify that reads utf8 without modifying source.
    def test_reads_utf8_without_modifying_source(self):
        path = self.knowledge / "alpha.md"
        notes = "# Alpha\nStatus: In development\nInput \u2192 output\n"
        path.write_text(notes, encoding="utf-8")
        self.assertEqual(main.read_project.invoke({"project_name": "alpha"}), notes)
        self.assertEqual(path.read_text(encoding="utf-8"), notes)

    # Verify that missing and empty documents are explicit.
    def test_missing_and_empty_documents_are_explicit(self):
        self.assertEqual(
            main.read_project.invoke({"project_name": "missing"}),
            "Project documentation not found.",
        )
        (self.knowledge / "empty.md").write_text(" \n", encoding="utf-8")
        self.assertEqual(
            main.read_project.invoke({"project_name": "empty"}),
            "Project documentation is empty.",
        )

    # Verify that rejects traversal and absolute paths.
    def test_rejects_traversal_and_absolute_paths(self):
        (self.root / "outside.md").write_text("private", encoding="utf-8")
        for name in ("../outside", str(self.root / "outside"), "..\\outside", ""):
            with self.subTest(name=name):
                self.assertEqual(
                    main.read_project.invoke({"project_name": name}),
                    "Invalid project path.",
                )

    # Verify that symlink cannot expose outside document.
    def test_symlink_cannot_expose_outside_document(self):
        outside = self.root / "outside.md"
        outside.write_text("private", encoding="utf-8")
        (self.knowledge / "escape.md").symlink_to(outside)
        self.assertEqual(main.list_projects.invoke({}), [])
        self.assertEqual(
            main.read_project.invoke({"project_name": "escape"}),
            "Invalid project path.",
        )


if __name__ == "__main__":
    unittest.main()
