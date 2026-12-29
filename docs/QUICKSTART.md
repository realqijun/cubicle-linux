# Quick start

Use Python 3.11 or newer and Git from a trusted checkout of [Cubicle](https://github.com/realqijun/cubicle-linux).
Start with the [local preview](#preview-without-installing-the-sandbox), [Ubuntu installation](#install-on-ubuntu) or [SSH setup](#use-an-ubuntu-guest-from-macos-or-windows).
Keep the project you want to edit separate from this checkout and the Planner records.
Run `python3 cubicle.py --help` for the command list.

## Preview without installing the sandbox

```sh
python3 cubicle.py preview
python3 cubicle.py preview ~/code/myapp README.md src/app.py .env --mode develop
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

The [example Custom policy](examples/source-private-settings.toml) illustrates how to deny access to a specific settings file.
Its `read = ["**"]` permits all other paths outside the denials.
Narrow that list to the directories needed for your task before approving it.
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

## Install on Ubuntu

Use an Ubuntu 24.04 x86-64 VM or physical machine with sudo access.
Containers often lack AppArmor and `/dev/fuse`.
Other distributions and architectures are untested.
The installer refuses them unless you explicitly set `PLANNER_ALLOW_UNTESTED=1`.

Clone the default branch into `~/planner`.
If you already have Cubicle, open your trusted checkout and skip this block.

```sh
sudo apt-get update && sudo apt-get install -y git
git clone https://github.com/realqijun/cubicle-linux.git ~/planner
cd ~/planner
```

From that folder, run the installer as a normal user.

```sh
scripts/install-ubuntu.sh      # asks for your sudo password
```

The script installs Ubuntu dependencies and builds the FUSE helper.
It reuses an existing OpenCode 2.2.5 binary or verifies the checksum of a fresh download.
It loads the AppArmor profile from `/etc/apparmor.d/planner-connected`.
It finishes by checking the runtime.

If Ubuntu blocks Bubblewrap user namespaces, the installer makes a **system-wide change** by adding `/etc/apparmor.d/planner-bwrap`.
That profile lets any local user run Bubblewrap with user namespaces.
Review this change before installing on a shared machine.
If the installer added the profile and you later remove Cubicle, unload and remove that specific profile only after checking whether other tools depend on it.

User files go in `~/.local/share/planner`.
To choose another location, export the same absolute `PLANNER_HOME` for installation and all subsequent commands.
After updating Cubicle, rerun `scripts/install-ubuntu.sh` because the AppArmor profile name depends on the runtime source files.

Verify the installation and try the scripted demo before setting up any credentials.

```sh
python3 cubicle.py doctor
python3 cubicle.py demo
```

The check probes runtime prerequisites only.
The demo runs a real confined worker with scripted actions and no external model.
Approve the sample permissions to see the result.

## Choose a model provider

The launcher's default endpoint is `https://soclaas-api.comp.nus.edu.sg/v1` with model `soclaas/qwen3.8:27b`.
If you have access to this NUS SoC LaaS service, the interactive launcher can prompt for the key.
For another compatible provider, replace the example values below with a trusted streaming chat completions endpoint and a model that supports tool calls.

```sh
export PLANNER_PROVIDER_URL=https://api.example.com/v1
export PLANNER_MODEL=example/model-name
export PLANNER_API_KEY_ENV=EXAMPLE_API_KEY
```

The part before the slash is the provider label.
The rest is the provider's model ID.
`PLANNER_API_KEY_ENV` names the variable that contains the key.
For interactive use, leave that variable unset and enter the key at the hidden prompt after the runtime check.
For unattended use, supply the variable through your secret manager.
Keep keys out of the project, task arguments and Git.

## More demo scenarios

```sh
scripts/demo.sh
```

Pick a scenario from the menu, check the worker's permissions, and approve them.
Model-backed scenarios ask for your API key if it is missing.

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

Demo records live under `$PLANNER_HOME/demo-*`, normally `~/.local/share/planner/demo-*`.
Review individual run directories before removing any you no longer need.

## Run on your own project

```sh
python3 cubicle.py run ~/code/myapp "Fix the parser in src/parser.py" --mode develop --review
```

Commit or back up your work first.
Without `--review`, authorized edits apply automatically after the supervisor checks for conflicts.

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
4. If the worker requests extra access, the launcher groups requests by file and operation.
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

`--yes` approves the initial permissions only.
The launcher still asks about extra access, sensitive disclosures, held changes and resuming a suspended worker.

## Records and held edits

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

See the [connected runtime guide](CONNECTED_RUNTIME.md) for low-level checks and recovery.

## Move to another machine

A GitHub clone restores Cubicle's committed files, including the example policy and recorded test evidence.
It does not restore the projects you worked on, provider keys, local policies, the Ubuntu VM or run records.

Complete these checks before erasing an old machine.

1. Check the status of each project on the machine where the worker ran, including any SSH guest.
   Commit and push wanted edits to their own repositories, or back them up separately.
   Verify the remote copy and separately back up any ignored files you need to keep.
2. Resolve pending reviews on the original machine while the task is valid.
   Held edits are outside the project until applied.
   Treat retained workspaces and audit records as private.
3. Back up trusted custom policies and any required records to secure storage outside the machine.
   Preserve access to the provider through your secret manager.
   Do not publish private records or keys in the Cubicle repository.
4. On the replacement Ubuntu host, [install from GitHub](#install-on-ubuntu), configure the provider again and run `doctor` and `demo`.
   Restore each project separately and preview its permissions before starting a new task.
   If using SSH, verify the new guest's host key before connecting.

## Troubleshooting

| Message | Fix |
| --- | --- |
| Repeated refusals reading `.git/HEAD` at startup | Update Cubicle and rerun the installer. Guided runs now omit fully denied Git metadata from the private copy. Keep Git metadata protected. |
| `The runtime is not ready` or `outcome: blocked` | Re-run `scripts/install-ubuntu.sh`. The code probably changed since installation, or a profile was removed. |
| `Runtime not found in …` | Run the installer first, with the same `PLANNER_HOME`. |
| `The model made no changes and tried nothing` | Check `PLANNER_PROVIDER_URL`, `PLANNER_MODEL` and the key. The provider may have rejected the requests; the supervisor does not yet report provider errors. |
| `Bubblewrap still cannot create namespaces` | The host blocks user namespaces. Check `sysctl kernel.apparmor_restrict_unprivileged_userns` and [the sandbox guide](LINUX_SANDBOX.md). |
| `FUSE device unavailable` | `/dev/fuse` is missing (common in containers). Use a VM or bare metal. |
| `BLOCKED: …` | The supervisor refused to start without full protection. Read the reason; it never falls back to weaker execution. |
