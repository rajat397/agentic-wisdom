"""Portability: export, offline verify, owner-only import (spec 14.6, D11/D12).

An export is a directory: manifest.json, log.jsonl (one envelope per line with
datoms expanded inline plus the recorded tx_digest), and blobs/sha256/.

Verification recomputes every datom id and tx digest from the inline content
and checks the prev_tx chain. Import re-sequences locally: datoms keep their
content-addressed ids, original coordinates go to the envelope's parent_tx,
and newly imported datoms are recorded locally so recall can cap their
effective trust at `assistant` until an owner endorsement (D12).
"""

import hashlib
import json
import shutil
from pathlib import Path

from .canonical import canonical_bytes
from .datom import datom_id
from .errors import INVALID_REQUEST, UNAUTHORIZED, WisdomError
from .txlog import GENESIS, tx_digest, utc_now


def _blob_files(log):
    blob_dir = Path(log.project_dir) / ".wisdom" / "blobs" / "sha256"
    if not blob_dir.exists():
        return []
    return sorted(p.name for p in blob_dir.iterdir() if p.is_file())


def export_log(log, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    lines = []
    for (tx_seq, envelope_text, digest) in log.conn.execute(
        "SELECT tx_seq, envelope, tx_digest FROM tx ORDER BY tx_seq"
    ):
        envelope = json.loads(envelope_text)
        full = []
        for did in envelope["datoms"]:
            (ctext,) = log.conn.execute(
                "SELECT content FROM datom WHERE id = ?", (did,)
            ).fetchone()
            content = json.loads(ctext)
            content["id"] = did
            full.append(content)
        line = {**envelope, "datoms": full, "tx_digest": digest}
        lines.append(canonical_bytes(line).decode("utf-8"))
    (out / "log.jsonl").write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    blobs = []
    blob_src = Path(log.project_dir) / ".wisdom" / "blobs" / "sha256"
    if blob_src.exists():
        dest = out / "blobs" / "sha256"
        dest.mkdir(parents=True, exist_ok=True)
        for name in _blob_files(log):
            shutil.copy2(blob_src / name, dest / name)
            blobs.append(name)
    (out / "manifest.json").write_text(json.dumps({
        "project_id": "project:local",
        "log_head": log.head(),
        "tx_count": len(lines),
        "schema_versions": ["1"],
        "tokenizer": "approx:chars/4",
        "blobs": blobs,
    }, indent=2) + "\n", encoding="utf-8")
    return {"status": "ok", "txs": len(lines), "out": str(out)}


def verify_export(out_dir):
    """Offline chain + digest verification. Returns {ok, bad_tx, txs}."""
    out = Path(out_dir)
    path = out / "log.jsonl"
    if not path.exists():
        return {"ok": False, "bad_tx": None, "reason": "log.jsonl missing", "txs": 0}
    prev = GENESIS
    count = 0
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        count += 1
        try:
            line = json.loads(raw)
            ids = [datom_id(d) for d in line["datoms"]]
            envelope = {k: v for k, v in line.items() if k != "tx_digest"}
            envelope["datoms"] = ids
            if envelope.get("prev_tx") != prev or tx_digest(envelope) != line.get("tx_digest"):
                return {"ok": False, "bad_tx": count, "reason": "digest mismatch", "txs": count}
        except Exception as err:  # malformed line is a failed verification at that line
            return {"ok": False, "bad_tx": count, "reason": f"malformed: {err}", "txs": count}
        prev = line["tx_digest"]
    return {"ok": True, "bad_tx": None, "txs": count, "head": prev}


def import_export(log, out_dir, *, role, principal, session, now=None):
    """Owner-only import (D11). Union by datom id; idempotent re-import."""
    if role != "owner":
        raise WisdomError(UNAUTHORIZED, "import requires the owner role")
    verdict = verify_export(out_dir)
    if not verdict["ok"]:
        raise WisdomError(INVALID_REQUEST, f"export failed verification at tx {verdict['bad_tx']}")
    out = Path(out_dir)
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    imported = skipped = 0
    now = now or utc_now()
    for raw in (out / "log.jsonl").read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        line = json.loads(raw)
        datoms = [{k: v for k, v in d.items() if k != "id"} for d in line["datoms"]]
        if not datoms:
            continue
        result = log.append(
            op=line.get("op", "import"),
            writer_session_id=session,
            datoms=datoms,
            now=now,
            parent_tx={
                "project_id": manifest.get("project_id", "project:local"),
                "tx_seq": line.get("tx_seq"),
                "tx_digest": line.get("tx_digest"),
                "tx_time": line.get("tx_time"),
            },
        )
        new_ids = result.get("datom_ids") or []
        imported += len(new_ids)
        skipped += len(datoms) - len(new_ids)
        for did in new_ids:
            log.conn.execute(
                "INSERT OR IGNORE INTO imported_datoms (datom_id, imported_at) VALUES (?,?)",
                (did, now),
            )
            log.conn.commit()
    endorsed = log.conn.execute(
        "SELECT count(DISTINCT e) FROM datom WHERE a='wisdom.trust.endorse'"
    ).fetchone()[0]
    total_imported = log.conn.execute("SELECT count(*) FROM imported_datoms").fetchone()[0]
    awaiting = max(0, total_imported - endorsed)
    return {
        "status": "ok",
        "imported": imported,
        "skipped": skipped,
        "awaiting_endorsement": awaiting,
        "endorse_hint": "wisdom endorse --project <dir> --datom <id...>" if awaiting else None,
        "log_head": log.head(),
    }
