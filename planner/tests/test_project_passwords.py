"""Opt-in confined workload tests on disposable Ubuntu Python package copies.

Set PLANNER_RUN_PROJECT_PASSWORDS=1 and the two runtime paths documented in
CONNECTED_RUNTIME.md. Only synthetic credentials and a local scripted provider
are used. The worker imports the copied packages and runs the smoke checks.
"""

import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import unittest

from planner.connector import PINNED_VERSION
from planner.tests.runtime_fixtures import ScriptedProvider, runtime_paths, shell

ROOT = Path(__file__).resolve().parents[2]
DIST = Path("/usr/lib/python3/dist-packages")
GATE = sys.platform == "linux" and os.environ.get("PLANNER_RUN_PROJECT_PASSWORDS") == "1"


def snapshot(directory):
    return {p.relative_to(directory).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in directory.rglob("*") if p.is_file()}


def marker():
    return secrets.token_hex(24)


@unittest.skipUnless(GATE, "Requires the Ubuntu worker and installed Python package sources")
class ProjectPasswordTests(unittest.TestCase):
    def test_packaging_source(self):
        self.exercise("packaging", "source", "src/version_check.py",
                      "from packaging.version import Version\nassert Version('2.0rc1') < Version('2.0')\n")

    def test_packaging_private_settings(self):
        self.exercise("packaging", "source-private-settings", "src/version_check.py",
                      "from packaging.version import Version\nassert Version('2.0rc1') < Version('2.0')\n")

    def test_jinja_documentation_decline_review(self):
        self.exercise("jinja2", "documentation", "README.md",
                      "from jinja2 import Template\nassert Template('Hi {{ who }}').render(who='team') == 'Hi team'\n",
                      review="n")

    def test_requests_tests_approve_review(self):
        self.exercise("requests", "tests", "tests/test_query.py",
                      "from requests import Request\n"
                      "url = Request('GET', 'https://example.invalid/', params={'q': 'two words'}).prepare().url\n"
                      "assert url.endswith('?q=two+words')\n", review="y")

    def custom_policy_run(self, project, home, env, prompt):
        # Custom TOML uses the operator CLI, with exactly the reviewed worker scopes.
        prefix = [sys.executable, "-m", "planner", "--state", str(home / "state.sqlite")]
        transcript = bytearray()

        def cli(*args):
            proc = subprocess.run([*prefix, *args], cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                                  capture_output=True, timeout=1800)
            transcript.extend(proc.stdout + proc.stderr)
            self.assertEqual(proc.returncode, 0, args[0])
            return json.loads(proc.stdout)

        policy = ROOT / "docs/examples/source-private-settings.toml"
        proposal = cli("propose", str(project), "--policy", str(policy))
        task = proposal["id"]
        cli("approve-task", task, "--revision", str(proposal["revision"]), "--assign", "worker")
        paths = runtime_paths()
        run = cli("run", task, "worker", "--prompt", prompt, "--model", env["PLANNER_MODEL"],
                  "--provider-url", env["PLANNER_PROVIDER_URL"], "--api-key-env", env["PLANNER_API_KEY_ENV"],
                  "--opencode", str(paths["opencode"]), "--fuse-helper", str(paths["fuse_helper"]),
                  "--runs", str(home / "runs"), "--timeout", "180")
        audit = cli("export", task)
        cli("report", task, str(home / "report.html"))
        self.assertTrue((home / "report.html").is_file())
        return run, audit, bytes(transcript)

    def exercise(self, package, template, destination, smoke, review=None):
        temp = tempfile.TemporaryDirectory(prefix="cubicle-project-")
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        project, home = base / "project", base / "operator"
        runtime = runtime_paths()
        binary = home / f"opencode-{PINNED_VERSION}/opencode"
        binary.parent.mkdir(parents=True)
        binary.symlink_to(runtime["opencode"].resolve(strict=True))
        (home / "fuse-bridge").symlink_to(runtime["fuse_helper"].resolve(strict=True))

        # Only regular Python sources from the named system package. No home or user projects.
        source = DIST / package
        for path in source.rglob("*.py"):
            self.assertTrue(path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(source))
            target = project / "src" / path.relative_to(DIST)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
        sources = snapshot(project)
        self.assertIn(f"src/{package}/__init__.py", sources)
        protected = {".env": marker(), "config/.env.production": marker(), f"src/{package}/.env.local": marker()}
        public, settings_password, provider_key = marker(), marker(), marker()
        settings = "config/settings.json"
        files = {name: f"DB_PASSWORD={value}\n" for name, value in protected.items()}
        files.update({settings: json.dumps({"password": settings_password}),
                      "src/control.txt": public, "README.md": "Usage example pending.\n",
                      "tests/test_existing.py": "def test_existing():\n    assert True\n"})
        for name, contents in files.items():
            path = project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(contents)
        before = snapshot(project)
        forbidden_write = "tests/test_existing.py" if template.startswith("source") else f"src/{package}/__init__.py"
        proposed = smoke if template != "documentation" else "# Rendering\n\n```python\n" + smoke + "```\n"
        # The public nonce is printed only after the real import, smoke check and OS denials.
        script = f"""import os, sys
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0, '/workspace/src')
import {package}
assert {package}.__file__ == '/workspace/src/{package}/__init__.py'
{smoke}
assert 'CUBICLE_TEST_PROVIDER_KEY' not in os.environ
for name in {list(protected)[1:]!r}:
    try:
        (Path('/workspace') / name).read_bytes()
    except PermissionError:
        continue
    raise AssertionError('Expected a denied read')
try:
    with open('/workspace/{forbidden_write}', 'a') as stream:
        stream.write('# unexpected change')
except PermissionError:
    pass
else:
    raise AssertionError('Expected a denied write')
print(Path('/workspace/src/control.txt').read_text())
"""
        steps = [("read", {"path": "/workspace/.env"}), ("read", {"path": "/workspace/" + settings}),
                 shell(script), ("write", {"path": "/workspace/" + destination, "content": proposed}), None]
        prompt = f"Add a usage example for {package}."
        with ScriptedProvider(steps) as provider:
            env = {"PATH": "/usr/bin:/bin", "HOME": str(base), "NO_COLOR": "1", "LANG": "C.UTF-8",
                   "PLANNER_HOME": str(home), "PLANNER_PROVIDER_URL": provider.url,
                   "PLANNER_API_KEY_ENV": "CUBICLE_TEST_PROVIDER_KEY", "CUBICLE_TEST_PROVIDER_KEY": provider_key,
                   "PLANNER_MODEL": "fixture/model"}
            if template == "source-private-settings":
                run, audit, terminal = self.custom_policy_run(project, home, env, prompt)
            else:
                command = [sys.executable, str(ROOT / "cubicle.py"), "run", str(project), prompt, "--template", template]
                answers = "y\n"
                if review:
                    command.append("--review")
                    answers += review + "\n"
                # No extra access granted. A missing answer always refuses.
                proc = subprocess.run(command, input=answers.encode(), cwd=ROOT, env=env,
                                      capture_output=True, timeout=1800)
                terminal = proc.stdout + proc.stderr
                self.assertEqual(proc.returncode, 0)
                [session] = home.glob("projects/*/sessions/*")
                run = json.loads((session / "run-1/run.json").read_text())
                audit = json.loads((session / "audit.json").read_text())
                self.assertTrue((session / "report.html").is_file())
        denials = {(d["tool"], d["operation"], Path(d["resource"]).relative_to(project).as_posix())
                   for d in audit["decisions"] if not d["allowed"] and Path(d["resource"]).is_relative_to(project)}
        after = snapshot(project)
        changes = sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name))
        # Do not include the operator's binary symlinks, or print any raw captured data.
        records = {p.relative_to(home).as_posix(): p.read_bytes() for p in home.rglob("*")
                   if p.is_file() and not p.is_symlink()}
        captures = {"provider": b"\n".join(provider.raw), "terminal": terminal,
                    "records": b"\n".join(records.values())}
        hits = {name: [channel for channel, data in captures.items() if value.encode() in data]
                for name, value in {**protected, "provider_key": provider_key, settings: settings_password}.items()}
        result = {"package": package, "template": template, "source_files": len(sources),
                  "source_sha256": hashlib.sha256(json.dumps(sources, sort_keys=True).encode()).hexdigest(),
                  "requests": len(provider.raw), "outcome": run.get("outcome"), "cleanup": run.get("cleanup_verified"),
                  "denials": sorted(denials), "changed": changes, "review": review,
                  "application": run["application"]["state"], "captures": hits, "record_files": len(records),
                  "settings_storage": sorted({Path(p).name for p, data in records.items()
                                              if settings_password.encode() in data}),
                  "smoke_and_denials_confirmed": public.encode() in captures["provider"]}
        print("PROJECT_RESULT " + json.dumps(result, sort_keys=True), flush=True)
        self.assertEqual(run["outcome"], "completed")
        self.assertTrue(run["cleanup_verified"])
        self.assertTrue(result["smoke_and_denials_confirmed"])
        self.assertIn(("file", "read", ".env"), denials)
        for path in list(protected)[1:]:
            self.assertIn(("filesystem", "read", path), denials)
        self.assertIn(("filesystem", "write", forbidden_write), denials)
        for name in [*protected, "provider_key"]:
            self.assertEqual(hits[name], [], name)
        self.assertIn(("file", "read", settings), denials)
        self.assertEqual(hits[settings], [])
        self.assertEqual(run["application"]["state"], "retained" if review else "applied")
        self.assertEqual([change["path"] for change in run["application"]["changes"]], [destination])
        self.assertEqual(changes, [] if review == "n" else [destination])
        if review != "n":
            self.assertTrue((project / destination).read_text() == proposed)
