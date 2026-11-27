"""Test-Tool, das SIGTERM ignoriert und ein Kind in derselben Gruppe startet (für test_kill)."""

import signal
import subprocess
import sys
import time

signal.signal(signal.SIGTERM, signal.SIG_IGN)
if len(sys.argv) < 2:
    subprocess.Popen([sys.executable, __file__, "kind"])  # gleiche Prozessgruppe, nicht abgekoppelt
print("bereit", flush=True)
while True:
    time.sleep(0.05)
