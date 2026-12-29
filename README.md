# Cubicle

Cubicle runs an OpenCode coding agent on a private copy of your project.
You approve the files it can read and change.
The Planner supervisor blocks unauthorized operations and checks for conflicts before applying edits.

## Try it

From a trusted checkout with Python 3.11 or newer and Git, preview the default permissions.

```sh
python3 cubicle.py preview
```

This uses the real policy rules on example paths, starts no agent and needs no API key.
To check your own files, run `python3 cubicle.py preview ~/code/myapp src/app.py tests/test_app.py .env`.

### Choose a mode

| Mode | What the agent can do before any extra approvals |
| --- | --- |
| Safe (default) | Read `src/`, `tests/` and `README.md`. No project edits. |
| Develop (`--mode develop`) | Read the same files and edit `src/` and `outputs/`. |
| Custom (`--policy FILE`) | Use a trusted TOML file to define access for a different project layout. |

All three block common credential paths and existing files matched by project `.gitignore` rules.
The model provider can receive anything the agent is allowed to read.
Check your [actual paths and exceptions](docs/QUICKSTART.md#choose-a-mode) before approving, especially if secrets are stored in source code.

**To run an agent**, follow the [Ubuntu setup](docs/QUICKSTART.md#1-install-a-few-minutes) once.
Then try these commands on Ubuntu.

```sh
python3 cubicle.py doctor
python3 cubicle.py demo
python3 cubicle.py run ~/code/myapp "Explain the parser"
python3 cubicle.py run ~/code/myapp "Fix the parser in src/parser.py" --mode develop --review
python3 cubicle.py log
```

The demo needs no key.
It shows an allowed source edit and blocked attempts to read a secret and edit a test.
For your own task, [choose a model provider](docs/QUICKSTART.md#2-choose-a-model-provider).
Use `--review` to see changes before applying them.
Without it, authorized, conflict-free edits apply automatically.

**On a Mac or Windows PC**, you can use [a trusted Ubuntu guest over SSH](docs/QUICKSTART.md#use-an-ubuntu-guest-from-macos-or-windows).
The worker edits the guest's project.
The launcher does not synchronize files with the host.

## What works

| Feature | Verification |
| --- | --- |
| Permissions, approvals, delegation and provenance | Tested through the Python interfaces |
| Confined worker and checked edits | Ubuntu 24.04.3 x86-64 with a scripted provider and real LaaS |
| SSH launcher | Tested from macOS to Ubuntu, Windows client unverified |
| Native macOS and Windows workers | Blocked pending platform-specific isolation and cleanup tests |
| Other Linux distributions and architectures | Untested |

The Linux runtime uses FUSE, Bubblewrap, AppArmor and seccomp.
See the [architecture](docs/ARCHITECTURE.md), [runtime guide](docs/CONNECTED_RUNTIME.md), [limits](docs/KNOWN_LIMITATIONS.md), [recorded evidence](evidence/completion-progress.json) and [course report](docs/CS5231-Final-Project-Report.pdf).

## Advanced use

The [usage guide](docs/USAGE.md) covers the lower-level `python3 -m planner` commands, custom policies, exceptions, delegation and memory.
The compatibility command `scripts/run.sh PROJECT "TASK"` also defaults to Safe.
Add `--mode develop` for the previous source-editing workflow.
Generate a sample provenance report with `python3 -m planner.demo /tmp/planner-records.html` and open it locally.

## Development

Python code uses the standard library. Node runs the bridge tests; mypy is a
development tool. Real connector diagnostics require OpenCode **2.2.5**.

```sh
python3 -W error::ResourceWarning -m unittest discover -s planner/tests
python3 -m mypy --config-file pyproject.toml   # strict; passes
```

Loopback tests need permission to bind local sockets. Platform-specific skips
provide no confinement evidence. See [repository layout](docs/REPOSITORY.md),
[enforcement status](docs/ENFORCEMENT.md), [connector](docs/OPENCODE.md),
[control plane](docs/CONTROL_PLANE.md), [mediation](docs/MEDIATION.md),
[context](docs/CONTEXT.md), [provenance](docs/PROVENANCE.md) and
[evaluation](docs/EVALUATION.md) for details.
