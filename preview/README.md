# AutoPy development checkpoint

These previews are separate from the installed controller. They do not configure a scheduler, start a Codex session or grant permission to act.

* Hub 1.3.4 uses portable paths and simulated provider checks. Run the source with Python 3.10 or newer. The packaged build mentioned in the Hub notes is not included.
* Direct contains the cadence cursor, guarded retirement and adoption checks, and read-only recovery diagnostics. The host must provide authenticated claim exclusion, terminal job and delivery evidence, an independent durable decision and exclusive ownership. The test uses a disposable in-memory database and a simulated host. There is no live manager binding.

From the repository root run the offline checks with

```sh
python3 -I -B preview/direct/check.py
python3 -B preview/hub/autopy_hub.py --self-test
```

Private deployment adapters, local state, credentials, approval records and operational evidence are excluded.
