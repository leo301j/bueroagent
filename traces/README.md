# traces/ — checked-in execution traces

Recorded on 30 Nov 2026 in a fresh clone of this repository (temporary directory, therefore the absolute paths in
`trace.jsonl` point to `/private/tmp/…`; no user names, no account balances). Each folder is a complete run directory:
`trace.jsonl` (hash-chained, canonical JSONL), `ANKER.txt` (anchor), input snapshots (`eingaben/`), work and test
outbox files, parked actions and the cost ledger (`kosten.jsonl`, real runs). The accepted model answer of every mail is
in `trace.jsonl` (`modell_antwort` events); the raw model I/O working folder is empty after a run and therefore not included.

| Folder | What it shows | Events | Code (`lauf_start.code`) |
|---|---|---|---|
| `trace-echt-sonnet-3011` | real run, Claude Sonnet, 9 demo mails: 5 published, 3 parked, 1 filed; $0.039738 in 9 model calls | 112 | `e75f073` |
| `trace-echt-stopp-3011` | real kill-switch run: STOP file after the 2nd model answer, exit 3, stop latency 2.4 ms, 0 publications after the latch; $0.021802 (aborted call booked at maximum cost) | 41 | `e75f073` |
| `trace-mock-3011` | mock run (no model, no key), same 9 demo mails | 103 | `e75f073` |

Check them yourself (offline, no key, no model call):

```sh
uv run verify traces/trace-echt-sonnet-3011 --anker   # -> VERIFIED (112 events, anchor matches)
uv run replay traces/trace-echt-sonnet-3011           # -> REPLAY IDENTISCH (11 gate decisions)
uv run verify traces/trace-echt-stopp-3011 --anker    # -> VERIFIED (41 events)
uv run replay traces/trace-echt-stopp-3011            # -> REPLAY IDENTISCH (3 gate decisions)
uv run python -m bueroagent.cli uebergabe traces/trace-echt-sonnet-3011   # handover note (display only)
```

Changing any byte of a trace or its anchor makes `verify` report MANIPULIERT. The traces are evidence of these runs,
not of later code: `replay` re-derives the gate decisions with the code you have checked out, so a later planner
change can make an old trace deviate (see SAFETY.md, "Audit and replay"). Other real runs of 30 Nov (stability series,
video runs) stay local because their paths contain a local user name and rewriting them would break the hash chain.
