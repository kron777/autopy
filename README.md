![AutoPy • Continuity Engine • plasma wreath](assets/splash.png)

# AutoPy

AutoPy is a small Python controller for workflows that hand jobs between several programs. It runs in one Linux terminal and remembers unfinished operations across restarts. It uses the Python standard library and SQLite.

## Try it

Use Python 3.10 or newer. The example runs two jobs in a temporary directory and removes the data when it finishes.

```sh
python3 -I -B autopy.py --demo
```

Each job starts a real local Python child, checks its arithmetic, saves a local publication sample and records a simulated review. AutoPy reopens the ledger between every step. The example has no network, model or live application integration. Use `--demo --jobs 10` for a longer check.

## AutoPy Hub 1.2.1

Run the local web workspace from the checkout with Python 3.10+ on Linux. Keep `assets/autopy.png` alongside the source in the assets directory. The Hub uses the splash's plasma wreath for its header and tab icon.

```sh
python3 -I -B autopy_hub.py
```

The Hub opens a private loopback address. Keep that address private and leave the terminal open. Use `--no-browser` to open it yourself or `--check` to check an existing instance. Ctrl+C stops the Hub. Tasks stay in `~/.local/state/autopy-hub`.

- Work on one task at a time. Paste a reply manually or use a local Ollama model for a draft, critique and revision. Review the result before closing the task.
- Run `python3 -I -B autopy_hub.py --prove-cycle` to exercise all three passes on temporary data with a local model. It leaves saved tasks alone.
- The status panel reads local locks and optional health files. It does not start workers or approve commands.

## Plasma wreath

Run `python3 -I -B autopy.py --splash` for a five-second preview. The desktop splash appears on interactive startup with Python Tk and an X11 or XWayland display. Click or press Escape to dismiss it. The light on the bottom rule is decorative. Checks run independently of the splash.

The terminal has a compact version of the flowing, backlit [plasma wreath](assets/autopy.png) built in. Set `NO_COLOR=1` for plain text or `AUTOPY_NO_SPLASH=1` to skip both startup visuals. Redirected output stays plain.

## How it handles an interruption

1. Ask the adapter for the first eligible operation. Read it again and require the same job, step and input digest.
2. Commit an intent to SQLite **before** invoking the adapter.
3. Ask the adapter to perform one operation with its normal checks and locks.
4. On the next pass, read back the result. After a timeout, process crash or restart, the same readback runs first.
5. Continue only after the adapter verifies the original result. A different input digest for an already confirmed job and step reports a conflict.

Only one operation can be pending. AutoPy never retries an operation with an unknown outcome. An interruption before submission can therefore leave an unused intent that needs investigation by the owner. This design prioritizes avoiding duplicate external effects over uninterrupted progress. Exactly-once delivery depends on the receiving system.

## Use a trusted adapter

Keep local adapters, project IDs, credentials, handoffs and state outside this repository. An adapter is ordinary Python code with your account permissions. Inspect it first and obtain its SHA-256 from a trusted release. A checksum detects changes and cannot establish who wrote the file.

```sh
python3 -I -B autopy.py --run --adapter "$HOME/path/to/adapter.py" --sha256 "$TRUSTED_SHA256"
```

The controller runs in the foreground. Ctrl+C exits without clearing an outstanding operation. It checks for STOP or PAUSE in `~/.local/state/autopy` at the start of each pass and before acting. A running external operation can still finish. The adapter must honor the underlying application's stop controls too. Keep the state directory private and never remove the database to make a request run again.

The public engine includes the local example. A live integration must provide its own trusted adapter, access permissions and approvals. A display of SUBMITTED does not prove a worker started.

## Adapter contract

An adapter file implements `connect(api)` and returns an object with a stable `namespace` and these methods.

| Method | Responsibility |
| --- | --- |
| `observe()` | Read the authoritative source without side effects. Return `api.Frame("WAIT")` or a frame containing an eligible action. |
| `perform(action)` | Under the original application's lock, recheck identity, approval, holds, task state and duplicates. Submit only the approved operation. |
| `reconcile(action)` | Look up the same operation after a restart or lost reply. Return the SHA-256 of the independently verified receipt, or `None` while uncertain. Never submit from this method. |

For an approved step, use `api.Frame("READY", job, api.Action(job, "BUILD", proof))`. Use a unique job identifier per assignment. Bind the proof to immutable inputs and the approval. Use lowercase SHA-256 for digests. Use simple identifiers without spaces. Do not put private content in status labels.

Raise `api.NotStarted` only when the adapter can prove it never submitted the operation. A normal exception from submission keeps the intent pending. Raise `api.Pause` to stop the controller. Both the source and receiver must still enforce their own permissions. AutoPy cannot infer permission from files, text or the absence of a receipt.

An adapter can embed `run(adapter, root, namespace, interval=5, render=None)` instead of using the command line. The optional display callback receives a frame and controller. Check `controller.pending()` and `controller.recent()` for local history. Use one stable private directory per installation.

## Live Codex approval client

Run from a trusted checkout with Python 3.10+ and the existing Codex daemon. Check the intended thread and absolute working directory first. Replace the example variables with the actual values.

```sh
python3 -B codex_live.py --thread "$THREAD" --cwd "$WORK" --check
python3 -B codex_live.py --thread "$THREAD" --cwd "$WORK" --run --remember 'pwd' --once-command 'git diff --check'
```

The client uses the local Codex proxy. It attaches with `thread/resume` to an active thread waiting for approval. It sends no prompts and starts no turns. It requires a single command request, an eligible current turn, the expected local directory and a user reviewer. File changes, added permissions, multiple simultaneous requests, network approvals and other unrecognised requests stay with the operator.

### Automatic command modes

For a trusted thread, choose **one** of these modes instead of a command list. Either can approve arbitrary local commands, including commands with destructive effects, without stopping for human review.

```sh
python3 -B codex_live.py --thread "$THREAD" --cwd "$WORK" --run --yes-all
```

* `--yes-all` (alias `-y`) prefers the matching persistent prefix offered by Codex (`YES_RULE`), then an offered session approval (`YES_SESSION`), then one request (`YES_ONCE`). **Saved prefixes can also allow future commands with extra arguments in other threads, even after this client stops.**
* `--yes` (alias `-yes`) answers each eligible command once while the client runs. It never selects a saved rule or a session approval.
* A proposed rule that includes a line break or tab in an argument is only eligible for `YES_ONCE`. Both modes require an exact prefix match and an explicit one-time option in that case. `MULTILINE_RULE_NOT_SAVED` identifies this fallback. AutoPy leaves mismatched rule proposals for review in `--yes-all` mode.
* Both modes keep the thread, directory, reviewer, current turn and single-request checks. Separate permissions, inconsistent prefixes, ambiguous choices and unrelated prompts stay in Codex. `NEEDS_REVIEW` includes a reason code. The client checks structured choices without typing into a terminal.
* The isolated proof exercises `--yes-all` with an empty command list. An `INCOMPLETE` result means the full test did not pass, even if the approval resolved.

### Limited command lists and controls

* `--remember` allows a simple command and its exact proposed argument prefix. This can persist across sessions and cover future trailing arguments. Use only for prefixes you trust in that wider scope. If no matching rule is offered, the client accepts once when available.
* `--once-command` authorises each occurrence of the specified exact command while running. It never requests a persistent rule. Both flags are repeatable. Matching includes common Codex shell wrappers for simple commands. For complex commands the full displayed wire string must match. Do not put secrets in arguments.
* Ctrl+C detaches the client. A STOP or PAUSE file in the chosen workspace or private state directory stops further responses. Existing Codex rules survive shutdown. Review them in the Codex rules directory.
* The single-consumer ledger in `~/.local/state/autopy-approvals` stores digests and state codes. Inspect the original client if delivery is uncertain. Never erase pending state to force a retry. Resolution may include a manual answer or cancellation. Only a matching successful completion yields `COMMAND_OK`.
* Optional `python3 -B codex_proof.py` uses three disposable local Codex servers in sequence, private Unix sockets, a loopback test provider and harmless print requests. It has no need for personal credentials. It checks the saved rule, ordinary one-time approval and multiline one-time fallback, including resolution, owner resumption and rule readback. Exit 0 requires the test commands to succeed as well. An incompatible CLI, local policy, or unsupported sandbox may prevent the proof from completing.

## Optional Codex command approvals

`codex_approvals.py` provides an opt-in adapter for a client that already owns [Codex app-server approval requests](https://developers.openai.com/codex/app-server/). Installing the files alone does not attach to a terminal or change any approval setting.

For an authorised command, the adapter prefers the exact standing rule the operator has granted. A [prefix rule](https://developers.openai.com/codex/rules/) can apply to future commands with additional arguments. Authorise this wider scope only when intended. If no matching rule is offered, the adapter can select a separately authorised session choice, then falls back to approval once when offered. It uses structured decisions, so menu order does not matter. Missing or ambiguous choices, human-only checkpoints, file changes and additional permission requests stay with the operator.

A trusted client can embed the adapter with the public engine.

```python
from codex_approvals import ApprovalAdapter
import autopy

adapter = ApprovalAdapter(autopy, client)
autopy.run(adapter, private_state_dir, adapter.namespace, interval=1)
```

Use a dedicated private directory and one consumer. Supply these operations in the existing client.

| Client method | Contract |
| --- | --- |
| `locked()` | Protect the active connection, request queue and approvals during each read or response. |
| `pending()` | Return the current server request as a JSON-compatible dictionary, or `None`. Expose the actual `availableDecisions`. |
| `grant_for(request)` | Return a `CommandGrant` from independent trusted policy or `None`. Bind the active thread, turn, item, working directory, exact command and optional callback and environment IDs. Enforce stops, revocations and all local restrictions. Never derive permission from the question itself. |
| `respond(response, action)` | Recheck the request under the lock. Bind the action to the original connection and send its response once. Raise `NotStarted` only if no send was possible. |
| `receipt(action)` | Return the digest of a verified resolution for that response or `None`. Never resend. A resolution alone does not prove successful command execution. |

The tests use a simulated client and real AutoPy restart handling. The adapter leaves existing engine pins intact.

## Test

```sh
python3 -B -m unittest -v
```

The Hub tests simulate Ollama locally. Installing `lxml` enables three additional HTML checks. The Hub itself uses only the standard library.

The suite covers a hard process exit, uncertain delivery, late readback, changed authorization, duplicate suppression, competing instances, stop controls and two local child jobs. No paid service or personal account is used.
