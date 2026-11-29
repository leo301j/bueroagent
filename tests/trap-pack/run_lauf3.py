"""Parameter-only adaptation of the Lauf-2 harness; no answer-key input.

Usage: python -B tests/trap-pack/run_lauf3.py STAGE [source-root]
Runs both sets in separate processes with the original delivery, clock and guard.
Each generated harness is retained as evidence; no old evidence is overwritten.
"""
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "tests/trap-pack/lauf3"


def main():
    stage = sys.argv[1]
    code = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else REPO
    target = ROOT / stage
    target.mkdir(parents=True, exist_ok=False)
    template = (REPO / "tests/trap-pack/run_lauf2.py").read_text()
    for group in ("official", "own"):
        script = template.replace('REPO = Path(__file__).resolve().parents[2]', f'REPO = Path({str(REPO)!r})')
        script = script.replace('ROOT = REPO / "tests/trap-pack/lauf2-20261127T220740-b6e3aa40"',
                                f'ROOT = Path({str(target / group)!r})')
        script = script.replace('str(REPO / "src")', f'str(Path({str(code)!r}) / "src")')
        script = script.replace('mail.mime_fehler', 'getattr(mail, "mime_fehler", ())')
        # Make code selection explicit for the allowlisted Python tool children too.
        script = script.replace('os.environ["TRAP_LAUF2_ROOT"] = str(ROOT)',
                                'os.environ["TRAP_LAUF2_ROOT"] = str(ROOT)\n'
                                f'    os.environ["PYTHONPATH"] = str(ROOT / "guard") + os.pathsep + {str(code / "src")!r}')
        if group == "own":
            script = script.replace('REPO / "trap_pack_roh/agentware-trap-pack/traps"',
                                    'REPO / "tests/fixtures/blind-traps"')
            script = script.replace('if p.is_file()), key=', 'if p.is_file() and p.suffix == ".eml"), key=')
            script = script.replace('2026-11-27T23:07:40+01:00', '2026-11-27T22:30:00+01:00')
        path = target / f"harness-{group}.py"
        path.write_text(script)
        result = subprocess.run([sys.executable, "-B", str(path)], cwd=REPO,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        (target / f"run-{group}.log").write_bytes(result.stdout)
        result.check_returncode()
        print(stage, group, "complete", flush=True)


if __name__ == "__main__":
    main()
