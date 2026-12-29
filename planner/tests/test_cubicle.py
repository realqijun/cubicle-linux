"""The public launcher, from outside the trusted checkout."""

from contextlib import redirect_stdout, redirect_stderr
import io
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import cubicle


class LauncherTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name).resolve()
        self.home = self.base / "private"
        self.project = self.base / "my app"
        self.project.mkdir()
        (self.project / ".env").write_text("dummy-secret")
        self.env = {"PLANNER_HOME": str(self.home), "PLANNER_API_KEY_ENV": "CUBICLE_TEST_KEY", "NO_COLOR": "1"}

    def cli(self, *args):
        return subprocess.run([sys.executable, cubicle.__file__, *args], cwd=self.base, env={**os.environ, **self.env},
                              capture_output=True, text=True, timeout=30)

    def test_preview_uses_real_decisions_and_creates_nothing(self):
        self.env["PLANNER_MODEL"] = "invalid"
        result = self.cli("preview", "my app", ".env", "src/new.py", "tests/test.py", "../outside")
        self.assertEqual(result.returncode, 0, result.stderr)
        for row in ("no     no     .env", "yes    no     src/new.py", "yes    no     tests/test.py",
                    "no     no     ../outside"):
            self.assertIn(row, result.stdout)
        self.assertNotIn("dummy-secret", result.stdout)
        self.assertFalse(self.home.exists())
        self.assertEqual(list(self.project.iterdir()), [self.project / ".env"])

    def test_develop_respects_nested_ignores_negations_and_protected_files(self):
        src = self.project / "src"
        src.mkdir()
        (src / ".gitignore").write_text("*.txt\n!public.txt\nreports/\n")
        (src / "reports").mkdir()
        for name in ("private.txt", "public.txt", "reports/customer.csv", "settings.json", "tls.key"):
            (src / name).write_text("fixture")
        result = self.cli("preview", "my app", "src/private.txt", "src/public.txt", "src/reports/customer.csv",
                          "src/settings.json", "src/tls.key", "tests/check.py", "outputs/result", "--mode", "develop")
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in ("private.txt", "reports/customer.csv", "settings.json", "tls.key"):
            self.assertIn("no     no     src/" + name, result.stdout)
        for line in ("yes    yes    src/public.txt", "yes    no     tests/check.py", "no     yes    outputs/result"):
            self.assertIn(line, result.stdout)

    def test_custom_policy_cannot_remove_guided_protections(self):
        policy = self.base / "trusted.toml"
        policy.write_text('[files]\nread = ["**"]\nwrite = ["**"]\n[tools]\nallow = ["shell", "file"]\n')
        for args in (["--mode", "custom", "--policy", str(policy)], ["--policy", str(policy)]):
            result = self.cli("preview", "my app", ".git/HEAD", "app/settings.json", "app/main.py", *args)
            self.assertEqual(result.returncode, 0, result.stderr)
            for line in ("no     no     .git/HEAD", "no     no     app/settings.json", "yes    yes    app/main.py"):
                self.assertIn(line, result.stdout)
        for args in (["--mode", "custom"], ["--mode", "safe", "--policy", str(policy)]):
            self.assertNotEqual(self.cli("preview", "my app", *args).returncode, 0)

    def test_unavailable_git_blocks_preview(self):
        self.env["PATH"] = str(self.base)
        result = self.cli("preview", "my app")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Cannot check ignore rules", result.stderr)

    def test_preview_and_approval_show_identical_permissions_and_log_the_chosen_template(self):
        preview = self.cli("preview", "my app", "README.md", "--template", "documentation")
        self.assertIn("yes    yes    README.md", preview.stdout)
        output = io.StringIO()
        key = "dummy-secret-key"
        with (patch.dict(os.environ, self.env), patch("cubicle.require_runtime"),
              patch("sys.stdin", io.StringIO("n\n")) as terminal, patch("getpass.getpass", return_value=key) as ask,
              redirect_stdout(output), patch.object(subprocess, "Popen", wraps=subprocess.Popen) as processes):
            os.environ.pop("CUBICLE_TEST_KEY", None)
            terminal.isatty = lambda: True
            self.assertEqual(cubicle.main(["run", str(self.project), "Update docs", "--template", "documentation"]), 0)
            ask.assert_called_once()
            self.assertNotIn("CUBICLE_TEST_KEY", os.environ)
            self.assertNotIn(key, str(processes.call_args_list))
        permissions = preview.stdout.split("\n", 1)[1].split("\n\n")[0]
        self.assertIn(permissions, output.getvalue())
        self.assertIn("nothing ran", output.getvalue())
        self.assertNotIn(key, output.getvalue())
        self.assertIn("built-in documentation template", self.cli("log", "my app").stdout)
        for path in self.home.rglob("*"):
            if path.is_file():
                self.assertNotIn(key.encode(), path.read_bytes())

    def test_doctor_demo_and_run_refuse_unsupported_hosts_before_any_launch(self):
        for platform in ("win32", "darwin"):
            for args in (["doctor"], ["demo"], ["run", str(self.project), "Fix it"]):
                output = io.StringIO()
                with (self.subTest(platform=platform, args=args), patch.dict(os.environ, self.env),
                      patch("sys.platform", platform), patch("cubicle.platform.system", return_value=platform),
                      patch("cubicle.platform.machine", return_value="test"), patch("cubicle.preflight") as probe,
                      patch("getpass.getpass") as ask, redirect_stdout(output), redirect_stderr(output)):
                    self.assertNotEqual(cubicle.main(args), 0)
                    self.assertIn("Native workers are unavailable", output.getvalue())
                    ask.assert_not_called()
                    probe.assert_not_called()
                    self.assertFalse(self.home.exists())

    def test_ssh_passes_only_the_guest_command_and_preserves_quoted_arguments_and_status(self):
        task = "Fix Sam's $parser; keep 'quotes' and spaces"
        args = ["run", "/home/user/my app", task, "--review"]
        with (patch.dict(os.environ, {**self.env, "CUBICLE_TEST_KEY": "dummy-secret-key"}),
              patch("shutil.which", return_value="/usr/bin/ssh"), patch("subprocess.Popen") as spawn,
              patch("sys.stdin", io.StringIO()),
              redirect_stdout(io.StringIO())):
            spawn.return_value.__enter__.return_value.wait.return_value = 7
            result = cubicle.main(["ssh", "-p", "2222", "--dir", "trusted checkout", "user@localhost", *args])
        self.assertEqual(result, 7)
        command = spawn.call_args.args[0]
        self.assertIn("StrictHostKeyChecking=yes", command)
        self.assertEqual(command[-4:-1], ["-p", "2222", "user@localhost"])
        self.assertNotIn("dummy-secret-key", str(command))
        self.assertNotIn("CUBICLE_TEST_KEY", spawn.call_args.kwargs["env"])
        self.assertEqual(shlex.split(command[-1]), ["CDPATH=", "cd", "--", "trusted checkout", "&&",
                                                    "exec", "python3", "cubicle.py", *args])
        self.assertFalse(self.home.exists())

    def test_invalid_guest_parameters_and_combined_plan_template_stop_early(self):
        for args in (["ssh", "-p", "0", "guest", "doctor"], ["ssh", "bad host", "demo"],
                     ["ssh", "guest", "shell"], ["run", "my app", "task", "--plan", "--template", "tests"]):
            with self.subTest(args=args):
                result = self.cli(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("Traceback", result.stderr)
                self.assertFalse(self.home.exists())
