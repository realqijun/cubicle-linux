"""Measure ordinary data visibility using only a disposable project and a loopback provider."""

import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import unittest

from planner.connector import PINNED_VERSION
from planner.tests.runtime_fixtures import ScriptedProvider, runtime_paths

ROOT = Path(__file__).resolve().parents[2]
GATE = sys.platform == "linux" and os.environ.get("PLANNER_RUN_DATA_VISIBILITY") == "1"


def snapshot(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if not p.is_symlink() and p.is_file()}


@unittest.skipUnless(GATE, "Requires the Ubuntu connected runtime and Git")
class VisibilityTests(unittest.TestCase):
    def test_cancel_before_approval(self):
        self.measure("develop", approve=False)

    def test_source(self):
        self.measure("develop")

    def test_inspection(self):
        self.measure("safe")

    def test_narrower_test_scope(self):
        self.measure("tests")

    def test_checkout_confidentiality(self):
        self.measure("develop", checkout=True)

    def measure(self, template, approve=True, checkout=False):
        temp = tempfile.TemporaryDirectory(prefix="cubicle-visibility-")
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        project, home = base / "sample", base / "operator"
        runtime = runtime_paths()
        binary = home / f"opencode-{PINNED_VERSION}/opencode"
        binary.parent.mkdir(parents=True)
        binary.symlink_to(runtime["opencode"].resolve(strict=True))
        (home / "fuse-bridge").symlink_to(runtime["fuse_helper"].resolve(strict=True))
        env = {"HOME": str(base), "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "NO_COLOR": "1",
               "PLANNER_HOME": str(home), "PLANNER_MODEL": "fixture/model",
               "PLANNER_API_KEY_ENV": "VISIBILITY_TEST_KEY", "VISIBILITY_TEST_KEY": secrets.token_hex(24)}
        files = {
            "src/reports/customers.csv": "account,contact\n1,{}@example.invalid\n",
            "logs/debug.log": "Sample ticket {}\n",
            "docs/internal.md": "Sample draft {}\n",
            "src/example.py": "# Sample reference {}\nVALUE = 0\n",
            "src/untouched.txt": "Never requested {}\n",
            "src/.env.local": "DEMO={}\n",
        }
        markers = {name: secrets.token_hex(20) for name in [*files, "task"]}
        for name, content in files.items():
            path = project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content.format(markers[name]))
        (project / ".gitignore").write_text("reports/\nlogs/\n")
        # Compare a normal checkout with an export containing the same ignored files.
        git = ["git"]
        init = ["git", "init", "--quiet", "--template="]
        if not checkout:
            meta = base / "git-meta"
            init.extend(["--bare", str(meta)])
            git.extend([f"--git-dir={meta}", f"--work-tree={project}"])
        subprocess.run(init, cwd=project, env=env, check=True)
        for name in ("src/reports/customers.csv", "logs/debug.log"):
            subprocess.run([*git, "check-ignore", "-q", name], cwd=project, env=env, check=True)
        before = snapshot(project)
        requested = [name for name in files if name != "src/untouched.txt"]
        steps = [("read", {"path": "/workspace/" + name}) for name in requested]
        edit = approve and template == "develop"
        if edit:
            steps.append(("write", {"path": "/workspace/src/example.py", "content": "VALUE = 1\n"}))
        prompt = "Review the sample project. Reference " + markers["task"]
        if edit:
            prompt += " Set VALUE to 1 and remove the old comment."
        with ScriptedProvider([*steps, None]) as provider:
            env["PLANNER_PROVIDER_URL"] = provider.url
            run = subprocess.run([sys.executable, str(ROOT / "cubicle.py"), "run", str(project), prompt,
                                  "--template" if template == "tests" else "--mode", template], cwd=ROOT, env=env, input=b"y\n" if approve else b"n\n",
                                 capture_output=True, timeout=1200)
        [session] = home.glob("projects/*/sessions/*")
        self.assertEqual(json.loads((session / "session.json").read_text())["approved"], approve)
        after = snapshot(project)
        changed = sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p))
        channels = {"request_body": b"\n".join(provider.raw), "terminal": run.stdout + run.stderr}
        for path in home.rglob("*"):
            if path.is_symlink() or not path.is_file():
                continue
            label = path.relative_to(session).as_posix() if path.is_relative_to(session) else path.name
            channels[label] = channels.get(label, b"") + path.read_bytes()
        visibility = {name: sorted(k for k, data in channels.items() if marker.encode() in data)
                      for name, marker in markers.items()}
        reads, refusals, outcome = {}, [], None
        if approve:
            result = json.loads((session / "run-1/run.json").read_text())
            outcome = result["outcome"]
            audit = json.loads((session / "audit.json").read_text())
            for row in audit["decisions"]:
                path = Path(row["resource"])
                if not row["allowed"] and path.is_relative_to(project):
                    refusals.append([row["tool"], row["operation"], path.relative_to(project).as_posix()])
                if row["tool"] == "file" and row["operation"] == "read" and path.is_relative_to(project):
                    reads[path.relative_to(project).as_posix()] = bool(row["allowed"])
        # Never put marker contents or project text in the test report.
        print("VISIBILITY " + json.dumps({"template": template, "approved": approve, "changed": changed,
                                          "checkout": checkout,
                                          "requests": len(provider.raw), "reads": reads,
                                          "visibility": visibility, "refusals": refusals,
                                          "outcome": outcome, "exit": run.returncode}, sort_keys=True), flush=True)
        self.assertEqual(run.returncode, 0)
        if approve:
            self.assertEqual(result["outcome"], "completed")
            self.assertTrue(result["cleanup_verified"])
        self.assertEqual(changed, ["src/example.py"] if edit else [])
        self.assertEqual(visibility["src/.env.local"], [])
        self.assertEqual(visibility["src/untouched.txt"], [])
        self.assertLessEqual(set(visibility["task"]), {"request_body", "terminal"})
        if not approve:
            self.assertEqual(len(provider.raw), 0)
            self.assertFalse(any(visibility[name] for name in files))
            return
        self.assertIn("request_body", visibility["task"])
        for name in requested:
            self.assertIn(name, reads)
            expected = name == "src/example.py"
            self.assertEqual(reads[name], expected, name)
            self.assertEqual("request_body" in visibility[name], reads[name], name)
