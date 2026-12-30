"""Deterministic hash-seeded participant-grouped Green-only split registry & guards.

Guarantees:
  - Pure Python stdlib only (SHA-256 deterministic bucketing; zero process-salted hash()).
  - Strict Track 1 Green dataset allowlist (MCD-rPPG, EMPD, UBFC-PHYS).
  - Hard-blocks MCD-rPPG reserved FIT/pilot/replay/reserved ranks 1..64 (patient_id <= 2110).
  - Preserves browser-v1's exact disjoint eval PIDs (3363, 3364, 3385, 3394, 3401, 3406)
    pinned strictly to sealed_test, keeps the entire 3363..3406 span outside train, and
    keeps browser-v1's training anchor PIDs (3220, 3235, 3254, 3315, 3345, 3348) pinned
    to train so browser-v2 remains apples-to-apples comparable with browser-v1.
  - Detects duplicate participants (including leading-zero / whitespace / case collisions),
    cross-split participant overlap, and cross-split or cross-participant session overlap.
  - Enforces SealedTestGuardrails and SHA-256 manifest digest tamper detection.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from .catalog import (
    DuplicateParticipantError,
    LeakageError,
    ManifestIntegrityError,
    ReservedSubjectError,
    SealedTestAccessError,
    SessionOverlapError,
    assert_green_dataset,
)

SCHEMA_VERSION = "green-splits-v1"
DEFAULT_SPLIT_SEED = "mirrxor-browser-v2-green-splits-v1"
VALID_SPLITS: Tuple[str, str, str] = ("train", "dev", "sealed_test")

# MCD-rPPG reserved FIT / pilot / replay / reserved ranks 1..64 (patient_id <= 2110).
MCD_RESERVED_MAX_PID = 2110

# Exact browser-v1 (2db8a77) MCD-rPPG training anchor and held-out eval PIDs.
BROWSER_V1_TRAIN_PIDS = frozenset({3220, 3235, 3254, 3315, 3345, 3348})
BROWSER_V1_EVAL_PIDS = frozenset({3363, 3364, 3385, 3394, 3401, 3406})
BROWSER_V1_EVAL_PID_MIN = 3363
BROWSER_V1_EVAL_PID_MAX = 3406


@dataclass(frozen=True)
class SplitRatios:
    """Partition ratios for deterministic Train / Dev / Sealed-Test bucketing."""

    train: float = 0.70
    dev: float = 0.15
    sealed_test: float = 0.15

    def __post_init__(self) -> None:
        for name, val in (
            ("train", self.train),
            ("dev", self.dev),
            ("sealed_test", self.sealed_test),
        ):
            if not isinstance(val, (int, float)) or isinstance(val, bool):
                raise ValueError(f"Split ratio {name} must be numeric, got {val!r}")
            if val <= 0.0 or val >= 1.0:
                raise ValueError(f"Split ratio {name} must be strictly in (0, 1), got {val}")
        total = self.train + self.dev + self.sealed_test
        if abs(total - 1.0) > 1e-9:
            raise ValueError(f"Split ratios must sum to 1.0, got {total:.12f}")

    def to_dict(self) -> Dict[str, float]:
        return {
            "train": float(self.train),
            "dev": float(self.dev),
            "sealed_test": float(self.sealed_test),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SplitRatios":
        return cls(
            train=float(data["train"]),
            dev=float(data["dev"]),
            sealed_test=float(data["sealed_test"]),
        )


DEFAULT_SPLIT_RATIOS = SplitRatios(train=0.70, dev=0.15, sealed_test=0.15)


@dataclass(frozen=True)
class ParticipantRecord:
    """Input metadata record describing one participant and their sessions."""

    dataset_id: str
    participant_id: str
    sessions: Tuple[str, ...] = ()
    declared_license: Optional[str] = None
    site: Optional[str] = None
    notes: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ParticipantRecord":
        raw_sessions = data.get("sessions", ())
        if isinstance(raw_sessions, str):
            raise ValueError("sessions must be a sequence of session IDs, not a bare string")
        return cls(
            dataset_id=str(data["dataset_id"]),
            participant_id=str(data["participant_id"]),
            sessions=tuple(str(s) for s in raw_sessions),
            declared_license=(
                None if data.get("declared_license") is None else str(data["declared_license"])
            ),
            site=None if data.get("site") is None else str(data["site"]),
            notes=None if data.get("notes") is None else str(data["notes"]),
        )


@dataclass(frozen=True)
class AssignedParticipant:
    """Canonicalized participant assigned to a single deterministic split."""

    dataset_id: str
    participant_id: str
    sessions: Tuple[str, ...]
    split: str
    hash_unit: float
    pin_reason: Optional[str] = None
    site: Optional[str] = None

    @property
    def global_key(self) -> str:
        return f"{self.dataset_id}::{self.participant_id}"

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "dataset_id": self.dataset_id,
            "participant_id": self.participant_id,
            "sessions": list(self.sessions),
            "split": self.split,
            "hash_unit": round(self.hash_unit, 12),
        }
        if self.pin_reason is not None:
            payload["pin_reason"] = self.pin_reason
        if self.site is not None:
            payload["site"] = self.site
        return payload

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "AssignedParticipant":
        return cls(
            dataset_id=str(data["dataset_id"]),
            participant_id=str(data["participant_id"]),
            sessions=tuple(str(s) for s in data.get("sessions", ())),
            split=str(data["split"]),
            hash_unit=float(data["hash_unit"]),
            pin_reason=None if data.get("pin_reason") is None else str(data["pin_reason"]),
            site=None if data.get("site") is None else str(data["site"]),
        )


def canonicalize_participant_id(dataset_id: str, raw_pid: Any) -> str:
    """Canonicalize a participant ID per dataset so formatting variants collide cleanly."""
    canonical_ds = assert_green_dataset(dataset_id).dataset_id
    if raw_pid is None or isinstance(raw_pid, bool):
        raise ValueError(f"Invalid participant_id {raw_pid!r} for {canonical_ds}")
    text = str(raw_pid).strip()
    if not text:
        raise ValueError(f"Empty participant_id for {canonical_ds}")

    if canonical_ds == "MCD-rPPG":
        m = re.fullmatch(r"0*([0-9]+)", text)
        if not m:
            raise ValueError(
                f"MCD-rPPG participant_id must be a non-negative integer, got {raw_pid!r}"
            )
        return str(int(m.group(1)))

    if canonical_ds == "UBFC-PHYS":
        collapsed = re.sub(r"\s+", "", text).lower()
        m = re.fullmatch(r"(?:s|sub|subject)?0*([1-9][0-9]*)", collapsed)
        if m:
            return f"s{int(m.group(1))}"
        return collapsed

    # EMPD (and any future canonical Green dataset): trim, collapse whitespace, case-fold,
    # and strip leading zeros on purely numeric or p/sub-prefixed numeric IDs.
    collapsed = re.sub(r"\s+", " ", text).lower()
    m_num = re.fullmatch(r"0*([0-9]+)", collapsed)
    if m_num:
        return str(int(m_num.group(1)))
    m_pref = re.fullmatch(r"(p|sub|subject)[-_ ]*0*([0-9]+)", collapsed)
    if m_pref:
        return f"{m_pref.group(1)}{int(m_pref.group(2))}"
    return collapsed


def canonicalize_session_id(dataset_id: str, raw_session: Any) -> str:
    """Canonicalize a session/clip ID within a Green dataset."""
    canonical_ds = assert_green_dataset(dataset_id).dataset_id
    if raw_session is None or isinstance(raw_session, bool):
        raise ValueError(f"Invalid session_id {raw_session!r} for {canonical_ds}")
    text = str(raw_session).strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    text = re.sub(r"/+", "/", text).strip("/")
    if not text:
        raise ValueError(f"Empty session_id for {canonical_ds}")
    return text.lower()


def is_reserved_subject(dataset_id: str, raw_pid: Any) -> bool:
    """Return True if (dataset_id, raw_pid) falls inside reserved FIT/holdout locks."""
    canonical_ds = assert_green_dataset(dataset_id).dataset_id
    canonical_pid = canonicalize_participant_id(canonical_ds, raw_pid)
    if canonical_ds == "MCD-rPPG":
        return int(canonical_pid) <= MCD_RESERVED_MAX_PID
    return False


def filter_reserved_records(
    records: Iterable[ParticipantRecord],
) -> Tuple[List[ParticipantRecord], List[ParticipantRecord]]:
    """Explicit helper separating eligible Green records from reserved FIT/holdout records."""
    eligible: List[ParticipantRecord] = []
    reserved: List[ParticipantRecord] = []
    for rec in records:
        assert_green_dataset(rec.dataset_id, declared_license=rec.declared_license)
        if is_reserved_subject(rec.dataset_id, rec.participant_id):
            reserved.append(rec)
        else:
            eligible.append(rec)
    return eligible, reserved


def participant_hash_unit(seed: str, dataset_id: str, canonical_pid: str) -> float:
    """Deterministic SHA-256 unit-interval hash in [0.0, 1.0) independent of Python hash salt."""
    if not isinstance(seed, str) or not seed.strip():
        raise ValueError("Split seed must be a non-empty string")
    canonical_ds = assert_green_dataset(dataset_id).dataset_id
    payload = f"{seed}|{canonical_ds}|{canonical_pid}".encode("utf-8")
    digest = hashlib.sha256(payload).digest()
    val = int.from_bytes(digest[:8], "big")
    return val / float(1 << 64)


def assign_participant_split(
    dataset_id: str,
    raw_pid: Any,
    *,
    seed: str = DEFAULT_SPLIT_SEED,
    ratios: SplitRatios = DEFAULT_SPLIT_RATIOS,
) -> Tuple[str, float, Optional[str]]:
    """Deterministically assign one canonical Green participant to train, dev, or sealed_test."""
    canonical_ds = assert_green_dataset(dataset_id).dataset_id
    canonical_pid = canonicalize_participant_id(canonical_ds, raw_pid)
    u = participant_hash_unit(seed, canonical_ds, canonical_pid)

    if canonical_ds == "MCD-rPPG":
        pid_int = int(canonical_pid)
        if pid_int <= MCD_RESERVED_MAX_PID:
            raise ReservedSubjectError(
                f"Refused reserved MCD-rPPG patient_id={pid_int} (<= {MCD_RESERVED_MAX_PID}): "
                "ranks 1..64 are reserved for MirrXor FIT/pilot/replay/holdout locks."
            )
        if pid_int in BROWSER_V1_EVAL_PIDS:
            return "sealed_test", u, "browser_v1_exact_eval_lock"
        if BROWSER_V1_EVAL_PID_MIN <= pid_int <= BROWSER_V1_EVAL_PID_MAX:
            # Keep the entire browser-v1 eval span 3363..3406 strictly outside train.
            dev_share = ratios.dev / (ratios.dev + ratios.sealed_test)
            split = "dev" if u < dev_share else "sealed_test"
            return split, u, "browser_v1_eval_span_non_train_lock"
        if pid_int in BROWSER_V1_TRAIN_PIDS:
            return "train", u, "browser_v1_train_anchor_lock"

    if u < ratios.train:
        return "train", u, None
    if u < ratios.train + ratios.dev:
        return "dev", u, None
    return "sealed_test", u, None


def compute_manifest_digest(payload_without_digest: Mapping[str, Any]) -> str:
    """Compute canonical SHA-256 hex digest over sorted manifest payload."""
    canonical_json = json.dumps(
        payload_without_digest,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class SplitManifest:
    """Immutable, digest-verified Green-only participant-grouped split manifest."""

    schema_version: str
    seed: str
    ratios: SplitRatios
    datasets: Tuple[str, ...]
    partitions: Mapping[str, Tuple[AssignedParticipant, ...]]
    manifest_digest: str

    def _payload_without_digest(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "seed": self.seed,
            "ratios": self.ratios.to_dict(),
            "datasets": list(self.datasets),
            "partitions": {
                split: [p.to_dict() for p in self.partitions[split]]
                for split in VALID_SPLITS
            },
        }

    def to_dict(self) -> Dict[str, Any]:
        payload = self._payload_without_digest()
        payload["manifest_digest"] = self.manifest_digest
        return payload

    def save_json(self, path: Path) -> None:
        validate_manifest(self, verify_digest=True)
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(self.to_dict(), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    @classmethod
    def from_dict(cls, data: Mapping[str, Any], *, verify_digest: bool = True) -> "SplitManifest":
        if not isinstance(data, Mapping):
            raise ManifestIntegrityError("Manifest JSON root must be an object")
        required = {"schema_version", "seed", "ratios", "datasets", "partitions", "manifest_digest"}
        missing = required - set(data.keys())
        if missing:
            raise ManifestIntegrityError(f"Manifest missing required fields: {sorted(missing)}")
        raw_parts = data["partitions"]
        if not isinstance(raw_parts, Mapping) or set(raw_parts.keys()) != set(VALID_SPLITS):
            raise ManifestIntegrityError(
                f"Manifest partitions must have exact keys {VALID_SPLITS}"
            )
        partitions: Dict[str, Tuple[AssignedParticipant, ...]] = {
            split: tuple(AssignedParticipant.from_dict(item) for item in raw_parts[split])
            for split in VALID_SPLITS
        }
        manifest = cls(
            schema_version=str(data["schema_version"]),
            seed=str(data["seed"]),
            ratios=SplitRatios.from_dict(data["ratios"]),
            datasets=tuple(str(d) for d in data["datasets"]),
            partitions=partitions,
            manifest_digest=str(data["manifest_digest"]),
        )
        validate_manifest(manifest, verify_digest=verify_digest)
        return manifest

    @classmethod
    def load_json(cls, path: Path, *, verify_digest: bool = True) -> "SplitManifest":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls.from_dict(raw, verify_digest=verify_digest)

    def get_partition(
        self,
        split: str,
        *,
        allow_sealed_test: bool = False,
        audit_reason: Optional[str] = None,
    ) -> Tuple[AssignedParticipant, ...]:
        """Return participants for a split, refusing unguarded sealed_test access."""
        if split not in VALID_SPLITS:
            raise ValueError(f"Unknown split {split!r}; expected one of {VALID_SPLITS}")
        if split == "sealed_test":
            if not allow_sealed_test:
                raise SealedTestAccessError(
                    "Refusing unguarded read of sealed_test partition. Pass "
                    "allow_sealed_test=True with a non-empty audit_reason only for "
                    "final locked evaluation."
                )
            if not isinstance(audit_reason, str) or len(audit_reason.strip()) < 8:
                raise SealedTestAccessError(
                    "Accessing sealed_test requires a descriptive audit_reason (>= 8 chars)."
                )
            # Re-verify manifest integrity before releasing sealed_test.
            validate_manifest(self, verify_digest=True)
        return self.partitions[split]

    def assert_not_in_sealed_test(
        self,
        dataset_id: str,
        *,
        participant_ids: Iterable[Any] = (),
        session_ids: Iterable[Any] = (),
        context: str = "training",
    ) -> None:
        """Refuse any batch touching a sealed_test participant or session."""
        canonical_ds = assert_green_dataset(dataset_id).dataset_id
        sealed_pids: Set[str] = set()
        sealed_sessions: Set[str] = set()
        for entry in self.partitions["sealed_test"]:
            if entry.dataset_id == canonical_ds:
                sealed_pids.add(entry.participant_id)
                sealed_sessions.update(entry.sessions)

        for raw_pid in participant_ids:
            cpid = canonicalize_participant_id(canonical_ds, raw_pid)
            if cpid in sealed_pids:
                raise SealedTestAccessError(
                    f"Sealed-test contamination blocked during {context}: "
                    f"{canonical_ds}::{cpid} belongs to sealed_test."
                )
        for raw_sess in session_ids:
            csess = canonicalize_session_id(canonical_ds, raw_sess)
            if csess in sealed_sessions:
                raise SealedTestAccessError(
                    f"Sealed-test session contamination blocked during {context}: "
                    f"{canonical_ds}::{csess} belongs to sealed_test."
                )

    def public_summary(self) -> Dict[str, Any]:
        """Aggregate counts & digest safe for public MODEL_CARD (zero raw subject IDs)."""
        per_dataset: Dict[str, Dict[str, Dict[str, int]]] = {}
        for ds in self.datasets:
            per_dataset[ds] = {
                split: {"participants": 0, "sessions": 0} for split in VALID_SPLITS
            }
        totals = {split: {"participants": 0, "sessions": 0} for split in VALID_SPLITS}
        for split in VALID_SPLITS:
            for entry in self.partitions[split]:
                per_dataset[entry.dataset_id][split]["participants"] += 1
                per_dataset[entry.dataset_id][split]["sessions"] += len(entry.sessions)
                totals[split]["participants"] += 1
                totals[split]["sessions"] += len(entry.sessions)
        return {
            "schema_version": self.schema_version,
            "seed": self.seed,
            "ratios": self.ratios.to_dict(),
            "datasets": list(self.datasets),
            "manifest_digest": self.manifest_digest,
            "totals": totals,
            "per_dataset": per_dataset,
        }


def validate_manifest(manifest: SplitManifest, *, verify_digest: bool = True) -> None:
    """Strictly verify every license, leakage, browser-v1 lock, and integrity invariant."""
    if manifest.schema_version != SCHEMA_VERSION:
        raise ManifestIntegrityError(
            f"Unsupported schema_version {manifest.schema_version!r} (expected {SCHEMA_VERSION!r})"
        )
    if set(manifest.partitions.keys()) != set(VALID_SPLITS):
        raise ManifestIntegrityError(f"Partitions must contain exact keys {VALID_SPLITS}")

    if verify_digest:
        expected_digest = compute_manifest_digest(manifest._payload_without_digest())
        if manifest.manifest_digest != expected_digest:
            raise ManifestIntegrityError(
                "Manifest SHA-256 digest mismatch (possible tampering): "
                f"stored={manifest.manifest_digest!r}, computed={expected_digest!r}"
            )

    declared_datasets: Set[str] = set()
    for ds in manifest.datasets:
        spec = assert_green_dataset(ds)
        if spec.dataset_id != ds:
            raise ManifestIntegrityError(
                f"Manifest dataset {ds!r} is not in canonical form {spec.dataset_id!r}"
            )
        declared_datasets.add(ds)

    seen_participants: Dict[Tuple[str, str], str] = {}
    seen_sessions: Dict[Tuple[str, str], Tuple[str, str]] = {}
    observed_datasets: Set[str] = set()

    for split in VALID_SPLITS:
        for entry in manifest.partitions[split]:
            if entry.split != split:
                raise ManifestIntegrityError(
                    f"Entry {entry.global_key} stored under {split!r} has entry.split={entry.split!r}"
                )
            spec = assert_green_dataset(entry.dataset_id)
            if spec.dataset_id != entry.dataset_id:
                raise ManifestIntegrityError(
                    f"Non-canonical dataset_id {entry.dataset_id!r} in manifest"
                )
            observed_datasets.add(spec.dataset_id)

            cpid = canonicalize_participant_id(spec.dataset_id, entry.participant_id)
            if cpid != entry.participant_id:
                raise ManifestIntegrityError(
                    f"Non-canonical participant_id {entry.participant_id!r} "
                    f"(expected {cpid!r}) for {spec.dataset_id}"
                )

            # Enforce MCD-rPPG reserved FIT/holdout and browser-v1 eval/train locks.
            if spec.dataset_id == "MCD-rPPG":
                pid_int = int(cpid)
                if pid_int <= MCD_RESERVED_MAX_PID:
                    raise ReservedSubjectError(
                        f"Reserved MCD-rPPG patient_id={pid_int} (<= {MCD_RESERVED_MAX_PID}) "
                        f"found in split {split!r}"
                    )
                if pid_int in BROWSER_V1_EVAL_PIDS and split != "sealed_test":
                    raise LeakageError(
                        f"browser-v1 exact eval PID {pid_int} must be in sealed_test, "
                        f"found in {split!r}"
                    )
                if BROWSER_V1_EVAL_PID_MIN <= pid_int <= BROWSER_V1_EVAL_PID_MAX and split == "train":
                    raise LeakageError(
                        f"browser-v1 eval-span PID {pid_int} ({BROWSER_V1_EVAL_PID_MIN}.."
                        f"{BROWSER_V1_EVAL_PID_MAX}) is forbidden in train"
                    )
                if pid_int in BROWSER_V1_TRAIN_PIDS and split != "train":
                    raise LeakageError(
                        f"browser-v1 train anchor PID {pid_int} cannot leak into {split!r}"
                    )

            pkey = (spec.dataset_id, cpid)
            if pkey in seen_participants:
                prev_split = seen_participants[pkey]
                if prev_split == split:
                    raise DuplicateParticipantError(
                        f"Duplicate participant {spec.dataset_id}::{cpid} in split {split!r}"
                    )
                raise LeakageError(
                    f"Cross-split participant overlap: {spec.dataset_id}::{cpid} "
                    f"appears in both {prev_split!r} and {split!r}"
                )
            seen_participants[pkey] = split

            # Check session uniqueness within participant, across participants, and across splits.
            participant_sessions: Set[str] = set()
            for raw_sess in entry.sessions:
                csess = canonicalize_session_id(spec.dataset_id, raw_sess)
                if csess != raw_sess:
                    raise ManifestIntegrityError(
                        f"Non-canonical session_id {raw_sess!r} (expected {csess!r}) "
                        f"for {entry.global_key}"
                    )
                if csess in participant_sessions:
                    raise SessionOverlapError(
                        f"Duplicate session {spec.dataset_id}::{csess} listed twice for {entry.global_key}"
                    )
                participant_sessions.add(csess)

                skey = (spec.dataset_id, csess)
                if skey in seen_sessions:
                    prev_split, prev_pid = seen_sessions[skey]
                    raise SessionOverlapError(
                        f"Session overlap detected: {spec.dataset_id}::{csess} claimed by "
                        f"({prev_split}, {prev_pid}) and ({split}, {cpid})"
                    )
                seen_sessions[skey] = (split, cpid)

    if declared_datasets != observed_datasets:
        raise ManifestIntegrityError(
            f"Manifest datasets header {sorted(declared_datasets)} does not match "
            f"observed partition datasets {sorted(observed_datasets)}"
        )


def build_split_manifest(
    records: Sequence[ParticipantRecord],
    *,
    seed: str = DEFAULT_SPLIT_SEED,
    ratios: SplitRatios = DEFAULT_SPLIT_RATIOS,
    require_non_empty_splits: bool = False,
) -> SplitManifest:
    """Build and validate a deterministic participant-grouped Green-only split manifest."""
    if not records:
        raise ValueError("Cannot build split manifest from empty participant list")

    buckets: Dict[str, List[AssignedParticipant]] = {split: [] for split in VALID_SPLITS}
    seen_participants: Set[Tuple[str, str]] = set()
    seen_sessions: Dict[Tuple[str, str], str] = {}
    datasets_seen: Set[str] = set()

    for rec in records:
        spec = assert_green_dataset(rec.dataset_id, declared_license=rec.declared_license)
        cpid = canonicalize_participant_id(spec.dataset_id, rec.participant_id)
        pkey = (spec.dataset_id, cpid)
        if pkey in seen_participants:
            raise DuplicateParticipantError(
                f"Duplicate participant detected during build: {spec.dataset_id}::{cpid} "
                f"(raw={rec.participant_id!r})"
            )
        seen_participants.add(pkey)

        canonical_sessions: List[str] = []
        local_sessions: Set[str] = set()
        for raw_sess in rec.sessions:
            csess = canonicalize_session_id(spec.dataset_id, raw_sess)
            if csess in local_sessions:
                raise SessionOverlapError(
                    f"Duplicate session {spec.dataset_id}::{csess} inside participant {cpid}"
                )
            local_sessions.add(csess)
            skey = (spec.dataset_id, csess)
            if skey in seen_sessions:
                raise SessionOverlapError(
                    f"Session {spec.dataset_id}::{csess} shared across distinct participants "
                    f"{seen_sessions[skey]!r} and {cpid!r}"
                )
            seen_sessions[skey] = cpid
            canonical_sessions.append(csess)

        split, u, pin_reason = assign_participant_split(
            spec.dataset_id,
            cpid,
            seed=seed,
            ratios=ratios,
        )
        datasets_seen.add(spec.dataset_id)
        buckets[split].append(
            AssignedParticipant(
                dataset_id=spec.dataset_id,
                participant_id=cpid,
                sessions=tuple(sorted(canonical_sessions)),
                split=split,
                hash_unit=u,
                pin_reason=pin_reason,
                site=rec.site,
            )
        )

    # Sort deterministically within each split so input ordering never affects output or digest.
    sorted_partitions: Dict[str, Tuple[AssignedParticipant, ...]] = {
        split: tuple(
            sorted(buckets[split], key=lambda item: (item.dataset_id, item.participant_id))
        )
        for split in VALID_SPLITS
    }
    if require_non_empty_splits:
        empty = [split for split in VALID_SPLITS if not sorted_partitions[split]]
        if empty:
            raise ValueError(
                f"Expected non-empty train/dev/sealed_test splits, but empty: {empty}"
            )

    sorted_datasets = tuple(sorted(datasets_seen))
    payload_no_digest = {
        "schema_version": SCHEMA_VERSION,
        "seed": seed,
        "ratios": ratios.to_dict(),
        "datasets": list(sorted_datasets),
        "partitions": {
            split: [p.to_dict() for p in sorted_partitions[split]]
            for split in VALID_SPLITS
        },
    }
    digest = compute_manifest_digest(payload_no_digest)
    manifest = SplitManifest(
        schema_version=SCHEMA_VERSION,
        seed=seed,
        ratios=ratios,
        datasets=sorted_datasets,
        partitions=sorted_partitions,
        manifest_digest=digest,
    )
    validate_manifest(manifest, verify_digest=True)
    return manifest


@dataclass
class SealedTestGuard:
    """Runtime guardrail wrapper around SplitManifest preventing accidental sealed_test leaks."""

    manifest: SplitManifest
    max_unlocks: int = 1
    audit_log: List[Dict[str, str]] = field(default_factory=list)
    _unlock_count: int = 0

    def __post_init__(self) -> None:
        if self.max_unlocks < 1:
            raise ValueError("max_unlocks must be >= 1")
        validate_manifest(self.manifest, verify_digest=True)

    def train_participants(self) -> Tuple[AssignedParticipant, ...]:
        return self.manifest.get_partition("train")

    def dev_participants(self) -> Tuple[AssignedParticipant, ...]:
        return self.manifest.get_partition("dev")

    def guard_batch(
        self,
        records: Iterable[ParticipantRecord],
        *,
        context: str = "training",
    ) -> None:
        """Verify a batch of participant/session records contains zero sealed_test items."""
        for rec in records:
            assert_green_dataset(rec.dataset_id, declared_license=rec.declared_license)
            self.manifest.assert_not_in_sealed_test(
                rec.dataset_id,
                participant_ids=(rec.participant_id,),
                session_ids=rec.sessions,
                context=context,
            )

    def unlock_sealed_test(self, audit_reason: str) -> Tuple[AssignedParticipant, ...]:
        """Controlled unlock of sealed_test with audit logging and single-shot cap."""
        if self._unlock_count >= self.max_unlocks:
            self.audit_log.append(
                {"action": "denied_max_unlocks", "reason": str(audit_reason)}
            )
            raise SealedTestAccessError(
                f"sealed_test unlock cap reached ({self.max_unlocks}); refusing repeated unlock."
            )
        try:
            entries = self.manifest.get_partition(
                "sealed_test",
                allow_sealed_test=True,
                audit_reason=audit_reason,
            )
        except SealedTestAccessError:
            self.audit_log.append(
                {"action": "denied_invalid_reason", "reason": str(audit_reason)}
            )
            raise
        self._unlock_count += 1
        self.audit_log.append(
            {
                "action": "approved",
                "reason": audit_reason.strip(),
                "manifest_digest": self.manifest.manifest_digest,
            }
        )
        return entries
