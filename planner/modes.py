"""Guided permission presets. Only the trusted operator installs these decisions."""

from dataclasses import replace
import glob
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from .policy import Policy

MODES = ("safe", "develop", "custom")
PROTECTED = (
    ".git/**", "**/.git/**", "**/.env*", "**/.ssh/**", "**/.aws/**", "**/.npmrc",
    "**/.netrc", "**/*.pem", "**/*.key", "**/*.p12", "**/*.pfx", "**/id_rsa*",
    "**/id_ed25519*", "**/credentials*", "**/secrets*", "**/settings.json",
    "**/*.log", "**/*.sqlite*", "**/*.db", "**/node_modules/**", "**/.venv/**",
)


def ignored_paths(root: Path) -> tuple[str, ...]:
    """Freeze existing .gitignore matches, including untracked and tracked files.

    Use an empty index and isolated Git metadata. Never use the project's
    config, hooks, index or the operator's global exclude list.
    """
    with tempfile.TemporaryDirectory(prefix="cubicle-git-") as tmp:
        meta = Path(tmp) / "git"
        # Resolve Git before entering the project, ignoring relative PATH entries.
        search = os.pathsep.join(d for d in os.get_exec_path() if os.path.isabs(d))
        git = shutil.which("git", path=search)
        if not git or not os.path.isabs(git):
            raise ValueError("Cannot check ignore rules. Install Git and check your PATH.")
        env = {"PATH": search, "GIT_CONFIG_NOSYSTEM": "1",
               "GIT_CONFIG_GLOBAL": os.devnull, "HOME": tmp, "XDG_CONFIG_HOME": tmp}
        if "SYSTEMROOT" in os.environ:
            env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        try:
            subprocess.run([git, "init", "--bare", "--quiet", "--template=", str(meta)],
                           cwd=tmp, env=env, capture_output=True, timeout=30, check=True)
            result = subprocess.run([git, f"--git-dir={meta}", f"--work-tree={root}", "ls-files",
                                     "--others", "--ignored", "--exclude-standard", "--directory", "-z"],
                                    cwd=root, env=env, capture_output=True, timeout=60, check=True)
        except (OSError, subprocess.SubprocessError):
            raise ValueError("Cannot check ignore rules. Install Git and check project access.") from None
        # Apple's Git wrapper can warn about the temporary directory inside a sandbox.
        warning = b"git: warning: confstr() failed with code 5: couldn't get path of DARWIN_USER_TEMP_DIR;"
        if any(not line.startswith(warning) for line in result.stderr.splitlines()):
            raise ValueError("Git reported a problem reading ignore rules. Check project access.")
    # Literal file names must not turn into globs. A denied directory covers its descendants.
    names = [glob.escape(os.fsdecode(item).rstrip("/")) for item in result.stdout.split(b"\0") if item]
    if len(names) > 10000:
        raise ValueError("Too many ignored paths. Use a smaller project or exclude whole directories.")
    return tuple(sorted(names))


def preset(root: Path, name: str) -> Policy:
    """Keep the old template names as explicit choices with narrower read scopes."""
    reads = ("src/**", "tests/**", "README.md")
    if name in ("safe", "inspection", "develop", "source"):
        writes = ("src/**", "outputs/**") if name in ("develop", "source") else ()
        return Policy(root, read=reads, write=writes, deny_write=("tests/**",), tools=("file", "shell", "search"))
    if name not in ("tests", "documentation"):
        raise ValueError("Unknown permission mode")
    policy = Policy.load(root, Path(__file__).parent / "templates" / f"{name}.toml")
    return replace(policy, read=(*reads, "docs/**")) if name == "documentation" else policy


def protect(policy: Policy) -> Policy:
    """Add denials to the reviewed policy, never to a worker-controlled config."""
    denied = (*PROTECTED, *ignored_paths(policy.root))
    return replace(policy, deny_read=tuple(dict.fromkeys((*policy.deny_read, *denied))),
                   deny_write=tuple(dict.fromkeys((*policy.deny_write, *denied))))


def guided_policy(project: Path, name: str, path: Path | None = None) -> Policy:
    if name == "custom":
        if path is None:
            raise ValueError("Custom mode requires --policy FILE.")
        policy = Policy.load(project, path)
        if "shell" not in policy.tools:
            raise ValueError("The connected runtime requires shell in tools.allow.")
        if policy.external_inputs:
            raise ValueError("Use the operator CLI for individually approved external inputs.")
    else:
        policy = preset(project, name)
    return protect(policy)
