![AutoPy • Continuity Engine • plasma wreath](assets/splash.png)

# AutoPy

AutoPy is a small Python controller for workflows that hand jobs between several programs. It runs in one Linux terminal and remembers unfinished operations across restarts. It uses the Python standard library and SQLite.

## Try it

Use Python 3.10 or newer. The example runs two jobs in a temporary directory and removes the data when it finishes.

```sh
python3 -I -B autopy.py --demo
```

Each job starts a real local Python child, checks its arithmetic, saves a local publication sample and records a simulated review. AutoPy reopens the ledger between every step. The example has no network, model or live application integration. Use `--demo --jobs 10` for a longer check.

## Plasma wreath

Run `python3 -I -B autopy.py --splash` for a five-second preview. The desktop splash appears on interactive startup with Python Tk and an X11 or XWayland display. Click or press Escape to dismiss it. The light on the bottom rule is decorative. Checks run independently of the splash.

The terminal has a compact version of the thin-line, backlit [plasma wreath](assets/autopy.png) built in. Set `NO_COLOR=1` for plain text or `AUTOPY_NO_SPLASH=1` to skip both startup visuals. Redirected output stays plain.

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

## Test

```sh
python3 -B -m unittest -v
```

The suite covers a hard process exit, uncertain delivery, late readback, changed authorization, duplicate suppression, competing instances, stop controls and two local child jobs. No paid service or personal account is used.
