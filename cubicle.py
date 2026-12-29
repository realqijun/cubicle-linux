#!/usr/bin/env python3
"""Run from this trusted checkout, even when the project is elsewhere."""

import sys

if sys.version_info < (3, 11):
    sys.exit("Cubicle needs Python 3.11 or newer.")

import argparse
from contextlib import chdir
import getpass
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess
import warnings

from planner.alerts import printable
from planner.connector import PINNED_VERSION
from planner.display import show_policy, wait
from planner.guided import ROOT, WORKER, Guide, Settings, Stop, check_provider, latest, locate, preflight, show_log
from planner.modes import MODES, guided_policy
from planner.records import Action, Grant
from planner.workflow import TEMPLATES


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(prog="cubicle.py", description="Review permissions and run a confined coding agent.")
    commands = cli.add_subparsers(dest="command", required=True)
    preview = commands.add_parser("preview", help="show file permissions without a worker, key or installation")
    preview.add_argument("project", nargs="?", default=".")
    preview.add_argument("paths", nargs="*", help="paths relative to the project (default: examples)")
    commands.add_parser("doctor", help="check local runtime prerequisites without contacting a model")
    commands.add_parser("demo", help="try a blocked read and write on a sample project, without an API key")
    run = commands.add_parser("run", allow_abbrev=False, help="approve permissions and run a task")
    run.add_argument("project")
    run.add_argument("prompt", metavar="task")
    selection = run.add_mutually_exclusive_group()
    selection.add_argument("--plan", action="store_true", help="ask the model to propose narrower permissions")
    for command, group in ((run, selection), (preview, preview.add_mutually_exclusive_group())):
        group.add_argument("--mode", choices=MODES, help="safe (default), develop or custom")
        group.add_argument("--template", choices=TEMPLATES, help="select a task-specific preset")
        command.add_argument("--policy", type=Path, help="trusted TOML file for custom mode")
    run.add_argument("--review", action="store_true", help="ask before applying edits (default: apply authorized edits)")
    run.add_argument("--yes", action="store_true", help="approve initial permissions only, never extra access")
    log = commands.add_parser("log", help="show the latest decisions and changed paths")
    log.add_argument("project", nargs="?")
    remote = commands.add_parser("ssh", help="run a command on a trusted Ubuntu guest, using guest paths")
    remote.add_argument("-p", "--port", type=int)
    remote.add_argument("--dir", default="planner", help="trusted checkout on the guest (default: planner in home)")
    remote.add_argument("host", help="SSH alias or user@host")
    remote.add_argument("args", nargs=argparse.REMAINDER, help="guest command, e.g. doctor or run /path/to/app TASK")
    return cli


def remote_command(args: argparse.Namespace) -> int:
    """OpenSSH sends a single command to the guest's POSIX shell. Quote every argument."""
    if not args.args or args.args[0] not in ("doctor", "preview", "demo", "run", "log"):
        raise Stop("Specify a guest command after the host: doctor, preview, demo, run or log.")
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_@.-]*", args.host):
        raise Stop("Use a simple SSH host alias or user@host.")
    if args.port is not None and not 1 <= args.port <= 65535:
        raise Stop("The SSH port must be between 1 and 65535.")
    ssh = shutil.which("ssh")
    if not ssh:
        raise Stop("Install the OpenSSH client to use a guest.")
    options = ["-a", "-x", "-o", "ClearAllForwardings=yes", "-o", "StrictHostKeyChecking=yes"]
    if args.port:
        options.extend(["-p", str(args.port)])
    if sys.stdin.isatty():
        options.append("-t")
    command = shlex.join(["exec", "python3", "cubicle.py", *args.args])
    print(f"Using {args.host}. Projects, settings and edits stay on the guest.", flush=True)
    # Even if the user's SSH config sends environment variables, keep the local provider key out.
    env = os.environ.copy()
    env.pop(env.get("PLANNER_API_KEY_ENV") or "SOCLAAS_API_KEY", None)
    remote = f"CDPATH= cd -- {shlex.quote(args.dir)} && {command}"
    with subprocess.Popen([ssh, *options, args.host, remote], env=env) as process:
        result = wait(process)
    if result == 255:
        print("SSH connection failed. Verify the guest and host key with ssh first.", file=sys.stderr)
    return result


def preview_policy(project: Path, template: str, paths: list[str], path: Path | None = None) -> None:
    policy = guided_policy(project, template, path)
    grant = Grant("preview", WORKER, policy.read, policy.write, policy.tools)
    print(f"Policy preview ({template}). No agent runs and no permissions are installed.")
    print(show_policy({"policy": policy.as_dict()}))
    print("\nRead   Write  " + ("Project path" if paths else "Example path"))
    for name in paths or ["README.md", "src/app.py", "tests/test_app.py", ".env"]:
        read = policy.decide(Action("preview", WORKER, "read", name), grant)
        write = policy.decide(Action("preview", WORKER, "write", name), grant)
        print(f"{'yes' if read.allowed else 'no':7}{'yes' if write.allowed else 'no':7}{printable(name)}")
    print("These are file policy decisions. Runtime checks can further restrict access.")


def require_runtime(settings: Settings) -> None:
    if sys.platform != "linux":
        name = {"darwin": "macOS", "win32": "Windows"}.get(sys.platform, sys.platform)
        raise Stop(f"Native workers are unavailable on {name}. Use 'preview' locally or "
                   "'ssh HOST doctor' with an Ubuntu 24.04 x86-64 guest. See docs/QUICKSTART.md.")
    with chdir(ROOT):  # Keep the version probe out of an untrusted project.
        reason = preflight(settings)
    if reason is not None:
        raise Stop(f"The planner cannot run safely yet. {printable(reason, limit=500)}. "
                   "On Ubuntu 24.04 x86-64 see scripts/install-ubuntu.sh and docs/QUICKSTART.md.")


def run_session(settings: Settings, project: Path, args: argparse.Namespace) -> int:
    """Ask only in a terminal, after validation, before starting the session log."""
    prompted = not os.environ.get(settings.key_env)
    if prompted:
        if not sys.stdin.isatty():
            raise Stop(f"No API key. Set {settings.key_env} or run in a terminal.")
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            try:
                key = getpass.getpass(f"API key for {printable(settings.provider_url)} (hidden): ")
            except (getpass.GetPassWarning, EOFError):
                raise Stop(f"Cannot read a hidden key. Set {settings.key_env} in your terminal.") from None
        if not key:
            raise Stop("No API key supplied.")
        os.environ[settings.key_env] = key
    try:
        return Guide(settings, project, args.prompt, plan=args.plan, review=args.review, yes=args.yes,
                     template=args.template, policy_path=args.policy).main()
    finally:
        if prompted:
            del os.environ[settings.key_env]


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "ssh":
            with chdir(ROOT):
                return remote_command(args)
        # Preserve the original script's trusted base for relative runtime paths.
        home = (ROOT / (os.getenv("PLANNER_HOME") or Path.home() / ".local/share/planner")).resolve()
        if args.command == "log":
            show_log(latest(home, args.project), sys.stdout)
            return 0
        if args.command in ("preview", "run"):
            if args.policy and (args.template or getattr(args, "plan", False) or args.mode not in (None, "custom")):
                raise Stop("--policy requires custom mode and cannot be combined with --template or --plan.")
            args.template = args.template or args.mode or ("custom" if args.policy else "safe")
            if args.template == "custom" and not args.policy:
                raise Stop("Custom mode requires --policy FILE.")
            if args.policy:
                args.policy = args.policy.resolve(strict=True)
        if args.command == "preview":
            project, _ = locate(home, args.project)
            preview_policy(project, args.template, args.paths, args.policy)
            return 0
        settings = Settings(home, os.getenv("PLANNER_MODEL") or "soclaas/qwen3.8:27b",
                            os.getenv("PLANNER_PROVIDER_URL") or "https://soclaas-api.comp.nus.edu.sg/v1",
                            os.getenv("PLANNER_API_KEY_ENV") or "SOCLAAS_API_KEY",
                            home / f"opencode-{PINNED_VERSION}/opencode", home / "fuse-bridge")
        if args.command == "run":
            project, _ = locate(home, args.project)
            if not args.prompt.strip():
                raise Stop('Say what the worker should do, e.g. "Fix the failing test".')
            check_provider(settings)
            require_runtime(settings)
            return run_session(settings, project, args)
        if args.command == "demo":
            require_runtime(settings)
            os.environ["PLANNER_HOME"] = str(home)
            os.execl(str(ROOT / "scripts/demo.sh"), "demo.sh", "alarm")
        print(f"{platform.system()} {platform.machine()} | Python {platform.python_version()}", flush=True)
        require_runtime(settings)
        print(f"Runtime checks passed for OpenCode {PINNED_VERSION}. Try 'python3 cubicle.py demo'.")
        return 0
    except (Stop, OSError, ValueError) as error:
        print("ERROR: " + printable(str(error), limit=1200), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
