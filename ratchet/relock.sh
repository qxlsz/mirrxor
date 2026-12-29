#!/bin/sh
# Rewrite ratchet.sha256. Run only before a trial exists under the new lock, and commit the result.
cd "$(dirname "$0")" && shasum -a 256 ratchet-lock.json ratchet.py ../temporal_audit/v07.sha256 > ratchet.sha256
