"""Run from watch_reference, passing the compiled Swift test binary."""
import subprocess
import sys

from watch_relay import Receiver

receiver = Receiver("127.0.0.1")
try:
    link = receiver.start()
    for flags in (["--wrong-pin"], []):
        subprocess.run([sys.argv[1], "--loopback", *flags], input=link + "\n",
                       text=True, check=True, timeout=10)
    if receiver.poll() != [(1767323045.125, 72.5)]:
        raise RuntimeError("Missing or incorrect sample")
finally:
    receiver.close()
print("Swift to Python TLS loopback passed")
