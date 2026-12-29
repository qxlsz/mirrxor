"""Local read-only permission check. Suppress CLI output even on errors."""
import json
from pathlib import Path
import subprocess
import sys


def read(resource):
    cli = Path(sys.executable).with_name("vastai")
    proc = subprocess.run([cli, "show", resource, "--raw"], timeout=20,
                          capture_output=True, check=True)
    return json.loads(proc.stdout)


if __name__ == "__main__":
    try:
        grants = read("user")["rights"]["api"]
        rows = read("instances")
        if not isinstance(rows, list):
            raise ValueError()
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        raise SystemExit("Unable to verify Vast access")
    print(json.dumps({"instances": len(rows),
                      "instance_read": grants.get("instance_read") == {},
                      "instance_write": grants.get("instance_write") == {}}))
