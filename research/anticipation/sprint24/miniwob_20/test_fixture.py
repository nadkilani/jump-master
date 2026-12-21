"""Offline fixture provenance checks. No browser is started."""

from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from research.anticipation.sprint24.miniwob_20 import bench


class FixtureTests(unittest.TestCase):
    def test_reject_changed_served_files_even_when_head_matches(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)

            def git(*args):
                return subprocess.check_output(["git", "-C", folder, *args], text=True).strip()

            git("init", "-q")
            page = root / "miniwob/html/page.html"
            page.parent.mkdir(parents=True)
            page.write_text("original")
            (root / ".gitignore").write_text("*.ignored\n")
            git("add", ".")
            git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture")
            (root / "notes").write_text("outside the served directory")
            with patch.object(bench, "REV", git("rev-parse", "HEAD")), patch.object(bench, "sync_playwright") as start:
                for name in ("extra.js", "extra.ignored"):
                    extra = page.with_name(name)
                    extra.write_text("local")
                    with self.assertRaisesRegex(ValueError, "fixture"):
                        bench.main(root, root / "out.json")
                    extra.unlink()
                page.write_text("local")
                with self.assertRaisesRegex(ValueError, "fixture"):
                    bench.main(root, root / "out.json")
                git("add", ".")
                with self.assertRaisesRegex(ValueError, "fixture"):
                    bench.main(root, root / "out.json")
                start.assert_not_called()
                git("restore", "--source=HEAD", "--staged", "--worktree", "miniwob/html")
                start.side_effect = RuntimeError("clean fixture reached browser")
                with self.assertRaisesRegex(RuntimeError, "clean fixture reached browser"):
                    bench.main(root, root / "out.json")
