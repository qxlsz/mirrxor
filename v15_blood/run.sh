#!/bin/sh
# One witnessed v0.15 trial in its own private root, ledger copy, evidence path, and work directory.
#   sh v15_blood/run.sh <root> <clean-source-checkout> <export-of-657ffef> <python>
# Expects V15_FIT_ROOT and V15_BINARY in the environment (under the held mirrxor scratch dir).
# Nothing here writes to the tracked ledger or evidence.
set -eu
umask 077
root=$1; src=$2; judge=$3; python=$4
export PYTHONPATH="$src/pulse:$src/v07:$src/v15_blood"
export PYTHONDONTWRITEBYTECODE=1
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
test ! -e "$root"
mkdir -p "$root/ratchet" "$root/temporal_audit"
cp -R "$judge/ratchet/trials" "$judge/ratchet/evidence" "$judge/ratchet/ledger.jsonl" "$root/ratchet/"
cp "$judge/temporal_audit/v07-report.json" "$root/temporal_audit/"
commit=$(git -C "$src" rev-parse HEAD)
cat > "$root/ratchet/trials/v0.15.json" <<EOF
{
  "schema": "ratchet-trial/1",
  "id": "v0.15",
  "version": "v0.15",
  "kind": "candidate",
  "parent": "v0.4",
  "author": "qxlsz/v15-blood",
  "commit": "$commit",
  "start_sha256": null,
  "evidence": [
    {
      "path": "ratchet/evidence/v0.15.json"
    }
  ]
}
EOF
"$python" "$judge/ratchet/ratchet.py" --root "$root" verify > "$root/before.json"
code=0
nice -n 10 "$python" "$judge/ratchet/ratchet.py" --root "$root" run "$root/ratchet/trials/v0.15.json" \
    --work "$root/.private/trial" --source "$src" -- "$python" v15_blood/adapter.py --consent > "$root/run.json" || code=$?
"$python" "$judge/ratchet/ratchet.py" --root "$root" verify > "$root/after.json"
# Repeat the locked v07.py audit in an empty directory to verify report identity.
set -- pairs "$root/.private/trial/pairs.json" --out "$root/.private/recheck"
for name in fold0 fold1 fold2 fold3 full; do set -- "$@" --checkpoint "$name=$root/.private/trial/checkpoints/$name.npz"; done
"$python" "$judge/temporal_audit/v07.py" "$@" > "$root/recheck.json" || true
echo "ratchet exit $code"
