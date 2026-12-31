import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from branch_bind import scan


class GitTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.src = self.root / "src" / "store"
        self.src.mkdir(parents=True)
        self.api = self.src / "api.py"
        self.client = self.src / "client.py"
        self.api.write_text("def send(sender, recipient): pass\n", encoding="utf8")
        self.save()
        self.git("checkout", "-qb", "worker-api")
        self.api.write_text("def send(recipient, sender): pass\n", encoding="utf8")
        self.save()
        self.git("checkout", "-qb", "worker-client", "main")
        self.client.write_text(
            "from store.api import send\nsend('PRIVATE', 'x')\n", encoding="utf8"
        )
        self.save()
        self.agents = {"api": "worker-api", "client": "worker-client"}

    def git(self, *args):
        return subprocess.run(
            ["git", *args], cwd=self.root, capture_output=True, check=True
        ).stdout

    def save(self):
        self.git("add", ".")
        self.git("commit", "-qm", "test")

    def test_clean_text_merge_still_retargets(self):
        self.git("merge-tree", "--write-tree", "worker-api", "worker-client")
        report = scan(self.root, "main", self.agents, "src")
        self.assertEqual(report["evaluatedPairs"], 1)
        self.assertEqual(report["findings"][0]["kind"], "retargeted")
        self.assertEqual(report["paths"]["store.client"], "src/store/client.py")
        self.assertNotIn("PRIVATE", json.dumps(report))

    def test_preserves_index_and_working_tree(self):
        self.client.write_text("x = 1\n", encoding="utf8")
        self.git("add", ".")
        self.client.write_text("invalid python-code!!\n", encoding="utf8")
        before = self.git("status", "--short")
        report = scan(self.root, "main", self.agents, "src")
        self.assertEqual(report["evaluatedPairs"], 1)
        self.assertEqual(before, self.git("status", "--short"))
        self.assertEqual(
            self.client.read_text(encoding="utf8"), "invalid python-code!!\n"
        )

    def test_leave_out_source_root(self):
        self.client.write_text(
            "from src.store.api import send\nsend(1, 2)\n", encoding="utf8"
        )
        self.save()
        self.assertEqual(scan(self.root, "main", self.agents)["evaluatedPairs"], 1)

    def test_ref_and_root_validation(self):
        for name in ["-h", "HEAD:src/store/api.py", "HEAD@{0}", "foo bar"]:
            with self.assertRaises(ValueError):
                scan(self.root, name, self.agents)
        with self.assertRaises(ValueError):
            scan(self.root, "main", self.agents, "../outside")
        with self.assertRaises(ValueError):
            scan(self.root, "worker-client", self.agents)
        with self.assertRaises(ValueError):
            scan(self.root, "main", {"a": "worker-api", "b": "worker-api"})

    def test_missing_root_does_not_look_clean(self):
        with self.assertRaisesRegex(ValueError, "No Python"):
            scan(self.root, "main", self.agents, "missing")

    def test_cli(self):
        cli = Path(__file__).with_name("branch_bind.py").resolve()
        output = subprocess.run(
            [
                sys.executable,
                "-I",
                str(cli),
                "--base",
                "main",
                "--agent",
                "left=worker-client",
                "--agent",
                "right=worker-api",
                "--json",
                "--ci",
                "--root",
                "src",
            ],
            capture_output=True,
            cwd=self.root,
            check=False,
        )
        self.assertEqual(output.returncode, 1, output.stderr)
        self.assertEqual(json.loads(output.stdout)["findings"][0]["caller"], "left")

    def test_unchanged_package_collides_with_module(self):
        folder = self.src / "api"
        folder.mkdir()
        (folder / "__init__.py").write_text("", encoding="utf8")
        self.save()
        with self.assertRaisesRegex(ValueError, "Multiple files"):
            scan(self.root, "main", self.agents, "src")

    def test_bad_encoding(self):
        self.client.write_bytes(b"# coding: latin1\nx='\xff'\n")
        self.save()
        with self.assertRaisesRegex(ValueError, "Cannot parse"):
            scan(self.root, "main", self.agents, "src")
