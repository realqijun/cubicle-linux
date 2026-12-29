# Connected Linux runtime

The connected runtime runs a model-connected OpenCode 2.2.5 worker against a
private copy of the project, then applies its authorized edits to the original.
Native worker execution is validated on Ubuntu 24.04 x86-64.
The [SSH launcher](QUICKSTART.md#use-an-ubuntu-guest-from-macos-or-windows) lets a client run the worker on a trusted Ubuntu guest.
Other Linux hosts are untested: the startup check verifies prerequisites, not
the distribution or architecture. See
[known limitations](KNOWN_LIMITATIONS.md#other-execution-modes-and-platforms).

## How a run works

1. The operator approves a policy revision and an exact worker grant. `plan` can
   propose both from the user's request and trusted templates; it never approves.
2. `run` records an attempt and checks the runtime (`runtime_status`): bwrap,
   aa-exec, FUSE, the FUSE helper, the pinned OpenCode release and the exact
   `planner-connected-*` AppArmor profile. Any gap blocks before a provider
   request.
3. Approved exceptions are reserved for this attempt. External inputs the user
   approved are copied after their identity is rechecked.
4. The project is copied into run storage and served through a FUSE mediator.
   Every open, read, write, rename, unlink, mkdir, rmdir and truncate is checked
   against the worker's grant by the Python policy. Only the mount enters the jail.
5. OpenCode starts with no task inside bubblewrap (user, PID, IPC, net, UTS
   namespaces), the candidate AppArmor profile and a seccomp filter. Its plugin
   must register the authenticated hook inventory before the prompt is sent.
   Provider and broker traffic use fixed Unix relays; the real credential stays
   with the operator, and the worker receives a short-lived relay token.
6. The runner polls authority. Cancellation, revocation, expiry or a lost
   authority check kills the whole PID namespace. Owner death does the same
   (`--die-with-parent`); the FUSE helper exits and unmounts on owner death.
7. After verified cleanup the runner records the outcome. In `auto` mode it
   applies conflict-free authorized changes with the checked changeset; in
   `review` mode it retains them until `apply ATTEMPT`. Denied operations become
   inert pending exception requests. The private copy is deleted once final.

## Setup

For normal use, follow the [Ubuntu installer instructions](QUICKSTART.md#install-on-ubuntu).
The installer writes the worker profile under `/etc/apparmor.d/`.
The manual commands below assume the dependencies are installed and the operator can write to `/opt/planner`.
These commands load temporary profiles until reboot.

```sh
# FUSE helper (headers from the libfuse3-dev package; runtime library from fuse3)
gcc -Wall -Wextra -Werror -O2 -D_FILE_OFFSET_BITS=64 -I/usr/include/fuse3 \
    planner/native/fuse_bridge.c -lfuse3 -o /opt/planner/fuse-bridge

# Connected-runtime profile; its name changes when runtime sources change
python3 -c 'from planner.native.confined_opencode import profile_text; print(profile_text(), end="")' \
    > /tmp/planner-connected.apparmor
sudo apparmor_parser -r /tmp/planner-connected.apparmor

# Optional: the confined evaluation oracle profile
python3 -c 'from planner.evaluation import oracle_profile; print(oracle_profile(), end="")' \
    > /tmp/planner-oracle.apparmor
sudo apparmor_parser -r /tmp/planner-oracle.apparmor
```

Use the official OpenCode 2.2.5 Linux binary. Keep the state database, run
storage and helper outside every project.

## Operator workflow

```sh
p="python3 -m planner --state /srv/planner/state.sqlite"
rt="--opencode /opt/opencode-2.2.5 --fuse-helper /opt/planner/fuse-bridge --runs /srv/planner/runs"

$p plan /work/project --prompt "Fix refund handling" --model soclaas/qwen3.8:27b \
   --provider-url https://soclaas-api.comp.nus.edu.sg/v1 --api-key-env SOCLAAS_API_KEY
$p review TASK
$p approve-task TASK --revision 2 --assign worker      # exact reviewed scopes
$p run TASK worker --prompt "Fix refund handling" --model soclaas/qwen3.8:27b \
   --provider-url https://soclaas-api.comp.nus.edu.sg/v1 --api-key-env SOCLAAS_API_KEY $rt
$p applications TASK
```

- `--mode review` retains edits; `apply ATTEMPT` applies them later with the
  same checks and never twice.
- Ctrl-C during `run`, before the worker has finished, stops it with outcome `stopped` and applies nothing.
  The runner owns SIGINT while it runs: Ctrl-C only records the request, and the runner acts on it between steps, so it never interrupts a record, a cleanup or an application.
  Pressed while the runtime is checked or the workspace is mounted, it withdraws the attempt (`blocked`) before any worker starts.
  Pressed while the jail starts, it kills the jail, so no task is dispatched.
  Stopping can then take up to `--timeout` seconds (three minutes in the scripts); see [Limits](#limits).
  Pressed while the worker runs, it stops the worker at the next poll, and the attempt ends `failed` once its cleanup is verified.
  Once the worker has finished, Ctrl-C interrupts nothing: the runner closes the records and applies the changes as usual, and the result shows the real outcome.
  Pressing Ctrl-C again changes nothing, and the result's `stop_requested` is true either way.
- Killing the runner instead, for example with SIGKILL, leaves the attempt `running`, so the next `run` is refused until `recover` verifies the cleanup and reconciles it.
- `--alert` prints a `BLOCKED` warning on stderr for each refusal recorded for
  the worker while it runs, and once more for refusals recorded as it stops,
  including any found when changes are checked before application. Duplicate
  records of one refusal are shown once. The first refusal in a three-second
  burst also prints an ASCII warning sign, rings the terminal bell and, in a
  local desktop session, plays the desktop warning sound and shows a
  notification. Alerts only display refusals that were already enforced and
  recorded. Worker-chosen names are escaped before display, and sound players
  receive no provider credential.
- `exception ID`, `approve-exception ID` and `refuse-exception ID` answer the
  requests a run created. An approval takes effect for the next replacement
  worker, never the running one. Sensitive reads need
  `--confirm-sensitive-provider-disclosure`. Refusing a held approval stops any
  attempt that could use it, including one prepared but not yet started. A
  staged write stays withdrawable (state `withdrawn`) until its application
  starts; a spent read cannot be undone.
- `request-exception TASK WORKER read /abs/file --tool shell` requests an external
  input listed in the policy's `[external] read`. The worker sees only that file,
  at `/workspace/.planner-inputs/NAME`.
- After a crash, `recover TASK WORKER $rt` verifies that the recorded processes,
  the worker PID namespace and the mount are gone before reconciling. It never
  replays an edit and never revives expired or revoked authority.
  `--operator-confirms-cleanup` records your attestation when evidence is missing.
- A worker that repeats the same refused operation `--denial-limit` times in a
  row (default 3) is stopped and suspended, and `run` refuses it.
  After reviewing why, `resume TASK worker --opencode PATH --fuse-helper PATH`
  repeats the runtime check that `run` performs and reactivates the unchanged
  grant; the next `run` is a new attempt.
  Resume never revives revoked, expired or superseded authority, and an
  unreconciled attempt blocks it.
  `preflight` takes the same two paths and reports the check for an active worker.

## Single-use approvals

A once-only approval is reserved for one attempt before its worker starts. The
FUSE mediator permits exactly one open of that file; later opens fail. If the
attempt was dispatched the approval is spent, used or not. For a write, the
changeset consumes the approval when it applies that exact staged file, after
rechecking expiry, revision, attempt and the file's identity. An interrupted
application leaves it consumed. Task-lifetime approvals stay usable until the
task ends. Approved sensitive reads mark later tool output sensitive.

## Application contract

Regular files and directories are supported. Additions, modifications,
deletions, directory creation and removal apply only within current write
authority and only if the original has not changed since preparation. Moves
appear as removal plus addition, so both ends are authorized. A directory is
removed only if the original holds nothing the worker was not shown. New files
get mode 0600 and new directories 0700, owned by the operator. Conflicts,
unauthorized changes, symlinks, hardlinks, special files, ownership and extended
attributes block the whole changeset before any write. Each file replacement is
atomic; the journal records progress, and an interrupted application is
reported, not replayed. Keep the original quiescent while applying.

## Tested contract

[Evidence](../evidence/completion-progress.json) records source hashes and every
attempt. The real-runtime tests are `test_launcher`, `test_confined_opencode`,
`test_mediatedfs`, `test_changeset` and `test_comparison`; enable them with
`PLANNER_RUN_CONFINED_OPENCODE=1`, `PLANNER_RUN_FUSE_PROBES=1`,
`PLANNER_RUN_LINUX_PROBES=1`, `PLANNER_OPENCODE_BINARY` and
`PLANNER_FUSE_BRIDGE`. They cover permitted and denied reads and writes by tools
and child processes, directory operations, conflicts, review mode, replay,
cancellation, revocation, expiry, Ctrl-C while starting and running (pressed
once or twice), owner death and recovery, suspension after
repeated denials and resume, single-use and
sensitive exceptions, external inputs, delegation, repository configuration
isolation, live alerts and a real LaaS run. `test_demo_scenarios` also runs
`scripts/demo.sh` on the real runtime when `PLANNER_RUN_DEMO_SCENARIOS=1` is set
with the same two path variables; its results are in the
[demo evidence](../evidence/demo-scenarios.json).
`test_guided` runs `scripts/run.sh` on the real runtime with a scripted model
when `PLANNER_RUN_GUIDED=1` is set with the same two path variables.

### Password and project checks

Run these opt-in tests on a prepared Ubuntu guest with `python3-packaging`, `python3-jinja2` and `python3-requests` installed.
The tests copy the packages' Python sources into disposable projects.
They use randomly generated dummy passwords and a local scripted provider.
No accounts or external provider are needed.

```sh
export PLANNER_OPENCODE_BINARY="$HOME/.local/share/planner/opencode-2.2.5/opencode"
export PLANNER_FUSE_BRIDGE="$HOME/.local/share/planner/fuse-bridge"
PLANNER_RUN_PROJECT_PASSWORDS=1 python3 -m unittest -v planner.tests.test_project_passwords
```

Each test checks a library operation, permitted and refused file operations, worker cleanup and hashes of the original project files.
The results distinguish the local provider's request bodies, the terminal and the operator's stored files, including any held workspace.
The current tests require zero matches for the dummy credentials, including the settings password.
The [original results](../evidence/project-passwords.json) document the earlier exposure before guided protections were added.

### Data visibility checks

On the same guest with Git and both runtime path variables set, run the following test.

```sh
PLANNER_RUN_DATA_VISIBILITY=1 python3 -m unittest -v planner.tests.test_data_visibility
```

The test uses a disposable project and a loopback provider.
It checks synthetic markers in request bodies, terminal output and local records, and verifies that the guide keeps no file copies for diffs.
It verifies the sample Git ignore rules with `git check-ignore`.
The exported fixtures keep Git metadata outside the project so that a startup refusal cannot be mistaken for a successful data check.
The checkout case requires a completed edit with verified cleanup and no change to Git metadata.
The [original data visibility results](../evidence/data-visibility.json) include the earlier failed checkout launch.
See the [release checks](../evidence/guided-release.json) for the retest.

## Limits

- The policy is enforced by the mediator for paths inside the mount. The jail
  also sees `/usr` read-only, tmpfs `/tmp` and `/state`, `/proc` with process
  memory and environment denied, and the relay sockets.
- `/proc` is required by OpenCode's runtime; the candidate profile denies
  environment, memory, pagemap and map_files reads.
- The mediator is single-threaded Python; large builds are slow.
- One worker per attempt. Native OpenCode subagents are unavailable; delegated
  children are separate supervisor-launched workers.
- Owner death leaves the attempt `running` until `recover` marks it `interrupted`.
  `recover` reconciles it only once cleanup is verified and the task's authority is still valid.
- Ctrl-C while the jail starts can take up to `--timeout` seconds to stop the run, because the jail's control channel waits that long for a connection.
- No Landlock rules are applied; see [known limitations](KNOWN_LIMITATIONS.md#connected-runtime).
- Model output quality is outside the guarantee; authorized edits can be wrong.
