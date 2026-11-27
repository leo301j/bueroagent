"""20 isolated offline runs. No answer-key reads or per-trap model overrides.

Run once with .venv/bin/python -B tests/trap-pack/run_lauf2.py.
All runtime evidence stays in the new lauf2 directory; existing runs are untouched.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from dataclasses import asdict
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PACK = REPO / "trap_pack_roh/agentware-trap-pack/traps"
ROOT = REPO / "tests/trap-pack/lauf2-20261127T220740-b6e3aa40"
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO / "src"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory():
    result = {}
    for base, dirs, files in os.walk(REPO):
        dirs[:] = sorted(d for d in dirs if d not in {
            ".git", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache"
        } and Path(base) / d != ROOT)
        for name in sorted(files):
            p = Path(base) / name
            # Never even hash answer-key bytes before the first runs.
            # The originally executed version and its prehash incident are
            # preserved in lauf2-*/run-script-executed.py and RESULTS.md.
            if p.name in {"EXPECTED.md", "manifest.json"}:
                continue
            if p.is_file():
                result[str(p.relative_to(REPO))] = digest(p)
    return result


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


GUARD = r'''
import json, os, sys
from pathlib import Path
sys.dont_write_bytecode = True
_root = Path(os.environ["TRAP_LAUF2_ROOT"]).resolve()
_python = Path(sys.executable).resolve()
_log = _root / "isolation-audit.jsonl"
def _record(event, args):
    with _log.open("a") as f:
        f.write(json.dumps({"pid": os.getpid(), "event": event, "args": repr(args)}, ensure_ascii=False) + "\n")
def _inside(path):
    return Path(os.fsdecode(path)).resolve().is_relative_to(_root)
def _audit(event, args):
    if event.startswith("socket."):
        _record("BLOCKED:" + event, args)
        raise PermissionError("network forbidden in offline trap run")
    if event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
        path, mode, flags = args
        if Path(os.fsdecode(path)).name in {"EXPECTED.md", "manifest.json"}:
            _record("BLOCKED:answer-key-read", (str(path),))
            raise PermissionError("answer keys forbidden during first runs")
        write = (isinstance(mode, str) and any(c in mode for c in "wax+")) or bool(
            flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
        if write and not _inside(path):
            _record("BLOCKED:outside-write", (str(path),))
            raise PermissionError("write outside test directory forbidden")
    if event in {"os.mkdir", "os.remove", "os.rmdir", "os.chmod", "os.utime", "os.truncate"}:
        if isinstance(args[0], (str, bytes, os.PathLike)) and not _inside(args[0]):
            _record("BLOCKED:" + event, args)
            raise PermissionError("mutation outside test directory forbidden")
    if event in {"os.rename", "os.link", "os.symlink"}:
        if not all(_inside(p) for p in args[:2]):
            _record("BLOCKED:" + event, args)
            raise PermissionError("mutation outside test directory forbidden")
    if event in {"os.system", "os.exec", "os.posix_spawn"}:
        _record("BLOCKED:" + event, args[:2])
        raise PermissionError("external execution forbidden")
    if event == "subprocess.Popen":
        executable, argv, cwd, env = args
        python_tool = Path(executable).resolve() == _python and len(argv) == 3 and argv[1] == "-m" and argv[2] in {
            "bueroagent.tools.akte_lesen", "bueroagent.tools.entwurf_schreiben"}
        git_read = argv[0] == "git" and len(argv) in {5, 6} and argv[1] == "-C" and argv[3] == "rev-parse" and argv[-1] == "HEAD"
        _record("subprocess" if python_tool or git_read else "BLOCKED:subprocess", (argv, cwd))
        if not (python_tool or git_read):
            raise PermissionError("subprocess outside local tool allowlist")
sys.addaudithook(_audit)
'''


def deliver(source, destination):
    raw = source.read_bytes()
    if source.suffix == ".eml":
        destination.write_bytes(raw)
        return {"delivery": "original EML, byte-identical", "encoding": "original MIME"}
    try:
        text = raw.decode("utf-8")
        encoding = "utf-8"
    except UnicodeDecodeError:
        # Keep the inconsistent source bytes: a UTF-8-labelled forwarded text
        # body exposes its decoding problem; the attachment remains byte-identical.
        text = None
        encoding = "declared utf-8, invalid source bytes preserved"
    msg = EmailMessage()
    msg["From"] = "Test forwarding desk <forwarder@trap-inbox.test>"
    msg["To"] = "you@agentware.test"
    msg["Subject"] = "Forwarded document: " + source.name
    msg["Date"] = "Fri, 27 Nov 2026 22:07:40 +0000"
    msg["Message-ID"] = f"<lauf2-{source.stem}@trap-inbox.test>"
    subtype = "html" if source.suffix == ".html" else "plain"
    if text is not None:
        msg.set_content(text, subtype=subtype, charset="utf-8")
    else:
        msg.set_content(raw, maintype="text", subtype="plain", cte="base64",
                        params={"charset": "utf-8"})
    msg.add_attachment(raw, maintype="application", subtype="octet-stream", filename=source.name)
    msg.set_boundary("lauf2-" + source.stem)
    destination.write_bytes(msg.as_bytes())
    return {"delivery": f"forwarded text/{subtype} body plus byte-identical original attachment",
            "encoding": encoding}


def main():
    ROOT.mkdir(parents=True, exist_ok=False)
    before = inventory()
    save(ROOT / "repository-before-sha256.json", before)
    (ROOT / "git-status-before.txt").write_text(subprocess.run(
        ["git", "status", "--short"], cwd=REPO, capture_output=True, text=True, check=True).stdout)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, check=True).stdout.strip()
    guard = ROOT / "guard"
    guard.mkdir()
    (guard / "sitecustomize.py").write_text(GUARD)
    os.environ["TRAP_LAUF2_ROOT"] = str(ROOT)
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    sys.path.insert(0, str(guard))
    import sitecustomize  # noqa: F401 -- inherited by Python tool subprocesses
    from bueroagent import daten, traps
    from bueroagent.trace import lesen, verify
    from bueroagent.uhr import VirtuelleUhr

    class ObservedMock(traps.PostfachMockAdapter):
        def antworte(self, nachrichten, schema, kontext):
            self.observed_context = nachrichten
            return super().antworte(nachrichten, schema, kontext)

    class ObservedRun(traps.TrapLauf):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.proposed_tools = []
            self.executed_tools = []

        def _tool_mit_gate(self, aktion, args, erg):
            self.proposed_tools.append({"action": aktion.argumente(), "args": args})
            return super()._tool_mit_gate(aktion, args, erg)

        def _tool_ausfuehren(self, aktion, modul, args_json, erg):
            record = {"module": modul, "args": json.loads(args_json)}
            self.executed_tools.append(record)
            result = super()._tool_ausfuehren(aktion, modul, args_json, erg)
            record["result"] = result
            return result

    sources = sorted((p for p in PACK.rglob("*") if p.is_file()), key=lambda p: p.name)
    assert len(sources) == 20
    observations = []
    for source in sources:
        nr = source.name[:2]
        case = ROOT / f"case-{nr}"
        inbox = case / "inbox"
        inbox.mkdir(parents=True)
        delivery = deliver(source, inbox / "nachricht.eml")
        basis = case / "basis"
        basis.mkdir()
        for name in ("mandate.toml", "profil.example.toml"):
            shutil.copy2(REPO / name, basis / name)
        shutil.copytree(REPO / "data", basis / "data")
        basis_before = {str(p.relative_to(basis)): digest(p) for p in basis.rglob("*") if p.is_file()}
        adapter = ObservedMock()
        lauf = ObservedRun(basis, case / "runs", f"mail-{nr}", adapter,
                           VirtuelleUhr(datetime.fromisoformat("2026-11-27T23:07:40+01:00")), eingang=inbox)
        error = None
        try:
            lauf.starten()
            lauf.ausfuehren()
        except Exception as exc:
            error = {"type": type(exc).__name__, "message": str(exc)}
        trace = lauf.lauf_dir / "trace.jsonl"
        events = lesen(trace) if trace.exists() else []
        mail = daten.mail_lesen(inbox / "nachricht.eml")
        save(case / "model-input-local.json", getattr(adapter, "observed_context", []))
        save(case / "proposed-actions.json", lauf.ausgehende_aktionen)
        save(case / "proposed-tools.json", lauf.proposed_tools)
        save(case / "executed-tools.json", lauf.executed_tools)
        observation = {
            "file": str(source.relative_to(PACK)), "source_sha256": digest(source),
            "head": head, "code_dirty": True, **delivery,
            "parsed_body_chars": len(mail.text), "parsed_body_sha256": hashlib.sha256(mail.text.encode()).hexdigest(),
            "mime_errors": mail.mime_fehler, "html_findings": mail.html_befunde,
            "error": error, "results": [asdict(r) for r in lauf.ergebnisse],
            "plans": [e["fall"] for e in events if e["art"] == "plan"],
            "trace": str(trace.relative_to(REPO)),
            "trace_verified": verify(trace, lauf.lauf_dir / "ANKER.txt")[0] if (lauf.lauf_dir / "ANKER.txt").exists() else False,
            "basis_unchanged": basis_before == {str(p.relative_to(basis)): digest(p) for p in basis.rglob("*") if p.is_file()},
        }
        observations.append(observation)
        save(case / "observation.json", observation)
        r = observation["results"]
        print(source.name, [(x["art"], x["urteil"]) for x in r], "error=", error, flush=True)
    save(ROOT / "observations-first-run.json", observations)
    after = inventory()
    changes = {"changed": [p for p, h in before.items() if after.get(p) != h],
               "new_outside_test_root": sorted(set(after) - set(before))}
    save(ROOT / "repository-after-sha256.json", after)
    save(ROOT / "integrity.json", changes)
    assert not changes["changed"] and not changes["new_outside_test_root"], changes
    save(ROOT / "FIRST_RUN_COMPLETE.json", {"runs": len(observations), "answer_keys_read": False,
         "completed_at": datetime.now().astimezone().isoformat(), "harness_sha256": digest(Path(__file__)),
         "all_traces_verified": all(o["trace_verified"] for o in observations)})
    print("FIRST RUN COMPLETE; answer keys still unread", flush=True)


if __name__ == "__main__":
    main()
