import os
import time
import urllib.request

key = os.environ["CONTAINER_API_KEY"]
ident = int(os.environ["CONTAINER_ID"])
assert ident > 0 and key
req = urllib.request.Request(
    f"https://console.vast.ai/api/v0/instances/{ident}/",
    headers={"Authorization": "Bearer " + key},
    method="DELETE",
)
with open("/tmp/armed-rank", "w") as marker:
    marker.write(str(os.getpid()))
time.sleep(max(0, min(780, int(os.environ["WATCH_END"]) - time.time())))
for i in range(30):
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            if response.status in (200, 204):
                break
    except Exception:  # noqa: BLE001 - retry all failed deletes
        time.sleep(1)
    time.sleep(10)
