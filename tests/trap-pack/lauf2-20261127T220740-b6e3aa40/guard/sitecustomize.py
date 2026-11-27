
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
