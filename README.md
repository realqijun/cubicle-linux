# Cubicle

Cubicle runs an OpenCode coding agent on a private copy of your project.
You approve what it can read and change.
The supervisor checks edits against those permissions and checks for conflicts before applying them.

## Try it without an API key

Use Git and Python 3.11 or newer.
Keep Cubicle separate from the project you want the agent to work on.

```sh
git clone https://github.com/realqijun/cubicle-linux.git planner
cd planner
python3 cubicle.py preview
```

The preview shows how the default policy treats example paths.
It starts no worker and sends nothing to a model.

On **Ubuntu 24.04 x86-64**, review the [installer's system changes](docs/QUICKSTART.md#install-on-ubuntu), then run these commands as a normal user with sudo access.

```sh
scripts/install-ubuntu.sh
python3 cubicle.py doctor
python3 cubicle.py demo
```

Approve the demo to see the worker fix a greeting while Cubicle blocks two attempts to read a dummy secret and one attempt to change a test.
The demo uses a local scripted provider.

**On macOS or Windows**, use the [SSH launcher](docs/QUICKSTART.md#use-an-ubuntu-guest-from-macos-or-windows) with a trusted Ubuntu guest.
The project, worker and edits stay on the guest.
The macOS client has been tested.
The Windows client is unverified, and neither platform runs a native worker.

## Choose a mode

| Mode | What the worker can read | What it can change |
| --- | --- | --- |
| Safe (default) | `src/`, `tests/`, `README.md` | Nothing without extra approval |
| Develop (`--mode develop`) | Same as Safe | `src/` and `outputs/` |
| Custom (`--policy FILE`) | Paths in a trusted TOML policy | Paths in that policy |

All three block common credential paths and existing paths matched by project `.gitignore` files.
**The model provider can receive anything the worker can read**, including secrets embedded in ordinary source files.
Check your [paths and exceptions](docs/QUICKSTART.md#choose-a-mode) before granting access.

## Run a task

[Configure a provider](docs/QUICKSTART.md#choose-a-model-provider) on Ubuntu.
Replace `~/code/myapp` and the example filenames with your project's paths.

```sh
python3 cubicle.py preview ~/code/myapp src/parser.py tests/test_parser.py .env --mode develop
python3 cubicle.py run ~/code/myapp "Fix the parser in src/parser.py" --mode develop --review
python3 cubicle.py log ~/code/myapp
```

`--review` lets you inspect edits before applying them.
Without it, authorized conflict-free edits apply automatically.
The log shows decisions and changed paths.
[Held workspaces and older logs](docs/QUICKSTART.md#records-and-held-edits) can contain private data.

## Guides and verification

- [Quick start](docs/QUICKSTART.md) covers setup, approvals, troubleshooting and [moving to another machine](docs/QUICKSTART.md#move-to-another-machine).
- [Operator guide](docs/USAGE.md) covers the lower-level `python3 -m planner` commands, custom policies, exceptions, delegation and memory.
- [Architecture](docs/ARCHITECTURE.md), [Linux runtime](docs/CONNECTED_RUNTIME.md) and [known limitations](docs/KNOWN_LIMITATIONS.md) explain FUSE, Bubblewrap, AppArmor and seccomp.
- [Guided release checks](evidence/guided-release.json) record 10 passing Ubuntu checks with a real worker, synthetic credentials and a local scripted provider.
  The [evaluation](docs/EVALUATION.md) and [course report](docs/CS5231-Final-Project-Report.pdf) cover earlier experiments.

The compatibility command `scripts/run.sh PROJECT "TASK"` also defaults to Safe.
Add `--mode develop` for source edits.

## Development

Python code uses the standard library.
Install Node for the bridge tests and mypy for type checking.
Run these commands from the [repository root](docs/REPOSITORY.md).

```sh
python3 -W error::ResourceWarning -m unittest discover -s planner/tests
python3 -m mypy --config-file pyproject.toml
```

Some tests need loopback sockets.
Run the [Ubuntu project checks](docs/CONNECTED_RUNTIME.md#password-and-project-checks) separately to verify confinement.
Skipped tests provide no confinement evidence.
