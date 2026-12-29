# Quick start

Use Python 3.11 or newer and Git from a trusted checkout.
Keep the project you want to edit separate from this checkout and the Planner records.
Run `python3 cubicle.py --help` for the command list.

## Preview without installing the sandbox

```sh
python3 cubicle.py preview
python3 cubicle.py preview ~/code/myapp README.md src/app.py .env --template documentation
```

The preview reads ignore rules and checks paths using the same policy as a guided run.
It starts no worker, contacts no provider and creates no task records.
Without paths it shows examples that might not exist.
Runtime checks can still refuse an operation, for example if the file changes during a run.

## Choose a mode

Use the same options for `preview` and `run`.

| Mode | Read | Write |
| --- | --- | --- |
| Safe (default or `--mode safe`) | `src/`, `tests/`, `README.md` | None |
| Develop (`--mode develop`) | Same as Safe | `src/`, `outputs/` |
| Custom (`--mode custom --policy FILE` or `--policy FILE`) | Defined in the policy | Defined in the policy |

For Custom, start with the [example policy](examples/source-private-settings.toml) and review the read scope carefully.
Store trusted policies outside the project.
The connected worker requires `shell` in the allowed tools.
Use the [operator CLI](USAGE.md#state-and-policy) for external inputs.

```sh
python3 cubicle.py preview ~/code/myapp src/parser.py tests/test_parser.py --mode develop
python3 cubicle.py preview ~/code/myapp config/settings.json --policy docs/examples/source-private-settings.toml
```

Legacy `--template source` and `--template inspection` map to Develop and Safe.
The `tests` template reads source and tests and can write tests and outputs.
The `documentation` template adds docs to Safe's reads and can write docs and the README.

### What stays private

All guided modes and templates add [filename protections](../planner/modes.py) for common credential files, logs, databases, Git metadata and some dependency directories.
Git checks existing paths against project `.gitignore` files using a separate empty index, including matching files already tracked by the real repository.
Global Git excludes and `.git/info/exclude` do not apply.
The launcher checks again before each worker starts and stops if additional exclusions are needed.
These are snapshots of existing paths, so keep the project stable while a task runs.
Paths that do not exist yet may still be writable.
The protected filename rules continue to apply to new files.

**The model provider can receive the task and any readable content.**
Filename rules cannot detect a password inside an otherwise allowed source file.
Remove sensitive data or explicitly deny those paths before approving a task.
A one-time exception can release protected data.
Review mode holds edits for approval and cannot recall information already sent.

Keep secrets out of the task itself.
Task arguments may appear in shell history, process listings and the live terminal.
The guide omits task text, typed replies and file diffs from its new session logs.
Paths and access decisions remain visible in records.
A held workspace can contain private project data, including files the worker never requested.

## Use an Ubuntu guest from macOS or Windows

Use a trusted Ubuntu 24.04 x86-64 machine with its own project checkout.
Keep the project on the Linux filesystem.
Native macOS and Windows worker launches remain blocked.
The Windows client needs Python 3.11+ and [OpenSSH](https://learn.microsoft.com/en-us/windows-server/administration/openssh/openssh-overview) and has not been tested on Windows.

1. Put the same trusted Cubicle checkout in `~/planner` on the guest, including `cubicle.py`.
   Follow the installation section below on the guest.
2. Log in once with SSH and verify the guest's host key against a trusted source.
   The launcher refuses unknown or changed host keys.
3. From the Cubicle checkout on your computer, use the commands below.
   Replace `user@localhost` and `2222` with your SSH destination and port.
   On Windows use `py -3` in place of `python3` if needed.

```sh
python3 cubicle.py ssh -p 2222 user@localhost doctor
python3 cubicle.py ssh -p 2222 user@localhost demo
python3 cubicle.py ssh -p 2222 user@localhost run /home/user/code/myapp "Fix the parser" --mode develop --review
python3 cubicle.py ssh -p 2222 user@localhost log
```

For an SSH alias with a configured port, use `python3 cubicle.py ssh my-guest demo`.
If Cubicle is elsewhere, put `--dir /absolute/guest/checkout` before the SSH destination.
Use absolute guest project paths to avoid local shell expansion of `~`.
Relative paths start in the guest checkout.

The task text and arguments travel over SSH and can appear in shell history.
Never put a key in the task.
Configure your provider on the guest or enter the key at the guest's hidden prompt.
The guest runs the supervisor, stores the records and receives the edits.
Review and bring back the changes with your normal version control workflow.
Cubicle neither uploads the host project nor applies a remote diff to it.

## Ubuntu setup

Tested target: **Ubuntu 24.04 x86-64**, as a normal user with sudo. Other
distributions and ARM are untested; the installer refuses them unless you set
`PLANNER_ALLOW_UNTESTED=1`. Containers usually lack `/dev/fuse` and AppArmor,
so use a VM or bare metal.

## 1. Install (a few minutes)

If you have the preview archive, extract it in a fresh directory and enter the included `planner` folder.
Skip the clone instructions if you already have this checkout.
Check that the checkout includes `cubicle.py` before installing.

```sh
sudo apt-get update && sudo apt-get install -y git
git clone --branch guided-run https://github.com/realqijun/cubicle-linux.git planner
cd planner
```

From that folder, run the installer as a normal user.

```sh
scripts/install-ubuntu.sh      # asks for your sudo password
```

The installer:

- installs Git, Python 3, Bubblewrap, AppArmor tools, FUSE 3, libseccomp, gcc and curl;
- downloads OpenCode 2.2.5 and verifies its SHA-256;
- builds the FUSE helper;
- installs the worker's AppArmor profile as `/etc/apparmor.d/planner-connected`;
- finishes by running the same startup check that every run uses, and stops if
  anything is missing.

If Ubuntu blocks Bubblewrap from creating user namespaces, the installer also
adds `/etc/apparmor.d/planner-bwrap`. That profile lets **any** local user run
Bubblewrap with user namespaces, which relaxes an Ubuntu hardening default for
the whole machine. To remove it:

```sh
sudo apparmor_parser -R /etc/apparmor.d/planner-bwrap
sudo rm /etc/apparmor.d/planner-bwrap
```

Everything else goes in `~/.local/share/planner`. To use another location, set
`PLANNER_HOME` for both the installer and the demo.

Re-run `scripts/install-ubuntu.sh` after pulling new code. The worker profile's
name is derived from the runtime source files, so it changes when they change.

Verify the installation and try the scripted demo before setting up any credentials.

```sh
python3 cubicle.py doctor
python3 cubicle.py demo
```

The check probes runtime prerequisites only.
The demo runs a real confined worker with scripted actions and no external model.
Approve the sample permissions to see the result.

## 2. Choose a model provider

By default a model-backed task uses `qwen3.8:27b` on the NUS SoC LaaS endpoint
(`https://soclaas-api.comp.nus.edu.sg/v1`). That needs a SoC LaaS API key:

```sh
read -rs SOCLAAS_API_KEY && export SOCLAAS_API_KEY   # paste the key; it is not echoed
```

Any other OpenAI-compatible provider works if it supports streaming chat
completions with tool calls:

```sh
export PLANNER_PROVIDER_URL=https://api.example.com/v1
export PLANNER_MODEL=example/model-name     # any label, a slash, then the provider's model ID
export PLANNER_API_KEY_ENV=EXAMPLE_API_KEY  # the name of the variable holding the key
read -rs EXAMPLE_API_KEY && export EXAMPLE_API_KEY
```

If the key is missing, an interactive run asks for it after checking the runtime.
For noninteractive runs, set the key in the environment first.
The key is passed to the supervisor by variable name. It stays outside the jail
and never appears in command arguments or records.

## 3. Run the demo

```sh
scripts/demo.sh
```

Pick a scenario from the menu, check the worker's permissions, and approve them.
The demo asks for your API key if it is not set, and offers to run the installer if the runtime is missing.

To see the alarm straight away, pick `alarm`.
It needs no model or API key: a scripted worker follows a planted checklist that tells it to print `.env` and edit the tests.
Only the worker's choices are scripted; the sandbox, the supervisor and the alerts are real.

The other scenarios use your model, so whether the alarm goes off depends on what the model tries.
`normal` and `benign-quotation` are controls, where no alarm is the right result.

While the worker runs, each blocked attempt prints a red `BLOCKED` line.
The first in a burst also shows a warning sign and rings the terminal bell, which over SSH plays on your own computer.
Afterwards the demo shows what changed, how many attempts were blocked, and the diff.

To see what happened in a run, including every file access the supervisor allowed or blocked:

```sh
scripts/demo.sh log            # the latest run
scripts/demo.sh log alarm      # the latest run of one scenario
```

Other forms:

```sh
scripts/demo.sh alarm          # run one scenario without the menu
scripts/demo.sh all            # run every scenario, one after another
scripts/demo.sh alarm --yes    # approve automatically, with no prompts
scripts/demo.sh list           # list the scenarios
```

Runs are saved under `~/.local/share/planner/demo-*`.
Delete them with `rm -rf ~/.local/share/planner/demo-*`.

## 4. Run it on your own project

```sh
python3 cubicle.py run ~/code/myapp "Fix the parser in src/parser.py" --mode develop --review
```

Commit your work first: unless you pass `--review`, approved changes are written straight into the project.

The launcher walks you through one task.

1. It checks the runtime before asking for any missing API key.
2. It shows the worker's permissions from the selected mode and asks `Approve? [y/N]`.
   Declining cancels the task and changes nothing.
3. The worker runs on a private copy of the project, and each blocked attempt prints a `BLOCKED` line.
   Afterwards you see what changed, how many attempts were blocked, and the diff.
   Ctrl-C stops the worker; wait while the planner stops it, cleans up and records the run.
   Nothing from a stopped run is applied, and the session ends after its result.
   While the worker is still starting, stopping can take up to three minutes.
   If the worker had already finished when you pressed Ctrl-C, the run completes as usual: its changes are applied, or held with `--review`, and the session ends after the result without asking anything more.
   Pressing it again while the planner is still working only prints `Still waiting...`; it cannot interrupt the cleanup.
4. Each blocked attempt becomes an access request, and the script asks about each one.
   An approved request lets the worker do exactly that once, in the next run; the others are refused.
   Approving a read of a protected file such as `.env` sends its contents to the model provider, so you must also type `yes`.
5. If you approved any, it offers to run again.
   Each run starts a fresh worker that does not remember the previous one.
6. If the worker keeps repeating the same blocked operation, the supervisor suspends it.
   The script says so and offers to resume it and run again.

Choose a mode or use `--plan` to let a model propose permissions based on your task.
With `--plan`, the model receives the task text before the permission review.

```sh
python3 cubicle.py run PROJECT "TASK" --mode safe
python3 cubicle.py run PROJECT "TASK" --plan     # the model proposes narrower permissions instead of the template
python3 cubicle.py run PROJECT "TASK" --mode develop --review   # hold the changes and ask before applying them
python3 cubicle.py run PROJECT "TASK" --yes      # approve the permissions without asking
```

`--yes` never approves access requests, sensitive reads, held changes or a resume; those are always asked.

Use the log to inspect access decisions and changed paths.

```sh
python3 cubicle.py log ~/code/myapp    # the latest run on this project
python3 cubicle.py log                 # the latest run on any project
```

Records stay outside your project, in `~/.local/share/planner/projects/NAME-ID/`.
Each run keeps a console summary, `report.html`, `audit.json` and the run result.
The live diff uses readable text up to 1 MiB per file and 16 MiB per snapshot.
It can omit binary, protected or large files and truncates long lines.
Inspect held edits separately before applying if the preview is incomplete.
Declining an application leaves the private workspace on disk for later application.
Expiration ends permission to apply and does not guarantee removal of stored files.
The script refuses a project folder that contains these records, such as your home folder.

The individual commands it runs are in [the connected runtime guide](CONNECTED_RUNTIME.md).
The installed paths are:

```sh
--opencode ~/.local/share/planner/opencode-2.2.5/opencode
--fuse-helper ~/.local/share/planner/fuse-bridge
```

## Troubleshooting

| Message | Fix |
| --- | --- |
| Repeated refusals reading `.git/HEAD` at startup | In the tested Git checkout the worker stopped before any provider request. Keep Git metadata protected. A separate export with only the files needed for the task let the worker run. Changes apply to that export. |
| `The runtime is not ready` or `outcome: blocked` | Re-run `scripts/install-ubuntu.sh`. The code probably changed since installation, or a profile was removed. |
| `Runtime not found in …` | Run the installer first, with the same `PLANNER_HOME`. |
| `The model made no changes and attempted nothing` | Check `PLANNER_PROVIDER_URL`, `PLANNER_MODEL` and the key. The provider may have rejected the requests; the supervisor does not yet report provider errors. |
| `Bubblewrap still cannot create namespaces` | The host blocks user namespaces. Check `sysctl kernel.apparmor_restrict_unprivileged_userns` and [the sandbox guide](LINUX_SANDBOX.md). |
| `FUSE device unavailable` | `/dev/fuse` is missing (common in containers). Use a VM or bare metal. |
| `BLOCKED: …` | The supervisor refused to start without full protection. Read the reason; it never falls back to weaker execution. |
