#!/bin/sh
# One witnessed v0.11 trial in its own root, ledger copy, evidence path and work directory.
#   sh v11/run.sh <root> <clean source checkout at the locked commit> <export of 657ffef> <python>
# Nothing here writes to the tracked ledger or evidence. The trial id can be used once.
set -eu
umask 077
root=$1; src=$2; judge=$3; python=$4
export PYTHONPATH=pulse:v07:v11 PYTHONDONTWRITEBYTECODE=1
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
test ! -e "$root"
mkdir -p "$root/ratchet" "$root/temporal_audit"
# Earlier trials and their evidence, so the copy of the ledger can be verified as a whole.
cp -R "$judge/ratchet/trials" "$judge/ratchet/evidence" "$judge/ratchet/ledger.jsonl" "$root/ratchet/"
cp "$judge/temporal_audit/v07-report.json" "$root/temporal_audit/"
commit=$(git -C "$src" rev-parse HEAD)
cat > "$root/ratchet/trials/v0.11.json" <<EOF
{
  "schema": "ratchet-trial/1",
  "id": "v0.11",
  "version": "v0.11",
  "kind": "candidate",
  "parent": "v0.4",
  "author": "qxlsz/v11-blood",
  "commit": "$commit",
  "start_sha256": null,
  "evidence": [
    {
      "path": "ratchet/evidence/v0.11.json"
    }
  ]
}
EOF
"$python" "$judge/ratchet/ratchet.py" --root "$root" verify > "$root/before.json"
code=0
nice -n 10 "$python" "$judge/ratchet/ratchet.py" --root "$root" run "$root/ratchet/trials/v0.11.json" \
    --work "$root/.private/trial" --source "$src" -- "$python" v11/adapter.py --consent > "$root/run.json" || code=$?
"$python" "$judge/ratchet/ratchet.py" --root "$root" verify > "$root/after.json"
# The judge can attach another trial's report. Repeat the audit on these rows in an empty directory.
set -- pairs "$root/.private/trial/pairs.json" --out "$root/.private/recheck"
for name in fold0 fold1 fold2 fold3 full; do set -- "$@" --checkpoint "$name=$root/.private/trial/checkpoints/$name.npz"; done
"$python" "$judge/temporal_audit/v07.py" "$@" > "$root/recheck.json" || true
echo "ratchet exit $code"
