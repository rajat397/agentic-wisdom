"""WP13 interop projection differ: canonical projections of two project
logs must be identical after an export/import exchange (C-803 shape).

Usage: python3 interop/differ.py <project-a> <project-b>
Prints JSON {equal, only_a, only_b, different, counts[, error, errors]};
exit 0 iff equal. Fail-closed: missing/corrupt projects yield
equal=false with per-side error evidence and are never created or
mutated — projections are computed on a throwaway copy of each log
(R12 F1), copying only db+wal+master.key over a quiesced log. On error,
counts for unreadable sides are null (not 0) and errors maps side ->
message; a non-regular -wal entry fails closed rather than projecting
stale db-only state.

Projection fields are those of wisdom.bench.metrics.canonical_projections
(e, a, v, valid_from, valid_to, trust, rung, provenance_digest,
conflicted). Freshness state and parent_tx linkage are not part of the
projection; they are covered by the C-801 re-export tests elsewhere.
"""

import argparse
import json
import shutil
import stat as _stat
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wisdom.bench.metrics import canonical_projections  # noqa: E402
from wisdom.txlog import TxLog  # noqa: E402


def projections(project_dir):
    """Canonical projections of an existing project, computed on a copy.

    Raises FileNotFoundError for missing logs; sqlite errors propagate
    from the copy open. The original project is never touched.
    """
    db = Path(project_dir) / ".wisdom" / "wisdom.db"
    try:
        _wis_link = (Path(project_dir) / ".wisdom").is_symlink()
    except (OSError, MemoryError) as _err:
        raise ValueError(f".wisdom stat failed: {_err}") from _err
    if _wis_link:
        raise ValueError("refusing symlinked .wisdom source directory")
    try:
        _db_isfile = db.is_file()
    except (OSError, MemoryError) as _err:
        raise ValueError(f"db stat failed: {_err}") from _err
    if not _db_isfile:
        raise FileNotFoundError(f"no wisdom log at {project_dir}")
    # Symlinked db: wal/keys resolve beside the TARGET (R13 F1 secondary).
    try:
        real_db = db.resolve() if db.is_symlink() else db
    except (OSError, RuntimeError, MemoryError) as _err:
        raise ValueError(f"db resolve failed: {_err}") from _err
    with tempfile.TemporaryDirectory() as td:
        copy_root = Path(td) / "proj"
        # Minimal copy scope (R13 F3): db + wal + master key only. Blobs,
        # -shm (sqlite rebuilds it), and any other entries are excluded —
        # projections read datom rows only, and exotic entries (FIFOs,
        # symlinks) can never block or infect the copy. Requires a
        # quiesced log: the copy is point-in-time, not a live snapshot.
        dest_dir = copy_root / ".wisdom"
        dest_dir.mkdir(parents=True)
        try:
            shutil.copy2(db, dest_dir / "wisdom.db")
        except (OSError, MemoryError) as _err:
            raise ValueError(f"db copy failed: {_err}") from _err
        # Hot rollback journal: fail closed like a non-regular -wal
        # (R85 F8) — projecting without it reports stale state as current.
        _journal = real_db.with_name(real_db.name + "-journal")
        try:
            _journal_hit = _journal.exists() or _journal.is_symlink()
        except (OSError, MemoryError) as _err:
            raise ValueError(f"journal stat failed: {_err}") from _err
        if _journal_hit:
            raise ValueError(f"hot journal present at {_journal}: "
                             "quiesce or checkpoint first")
        wal = real_db.with_name(real_db.name + "-wal")
        try:
            _wal_hit = wal.exists() or wal.is_symlink()
        except (OSError, MemoryError) as _err:
            raise ValueError(f"wal stat failed: {_err}") from _err
        if _wal_hit:
            try:
                _wal_isfile = wal.is_file()
            except (OSError, MemoryError) as _err:
                raise ValueError(f"wal stat failed: {_err}") from _err
            if not _wal_isfile:
                raise ValueError(f"non-regular wal entry at {wal}")
            try:
                shutil.copy2(wal, dest_dir / (db.name + "-wal"))
            except (OSError, MemoryError) as _err:
                raise ValueError(f"wal copy failed: {_err}") from _err
        # Master key lives beside the PROJECT (link side), matching
        # TxLog/keys.py — not beside a symlinked db target (R14 F3).
        _keys_dir = db.parent / "keys"
        try:
            _keys_link = _keys_dir.is_symlink()
        except (OSError, MemoryError) as _err:
            raise ValueError(f"keys stat failed: {_err}") from _err
        if _keys_link:
            raise ValueError("refusing symlinked keys directory")
        master = _keys_dir / "master.key"
        try:
            _mst = master.lstat()
        except FileNotFoundError:
            _mst = None
        except (OSError, MemoryError) as _err:
            raise ValueError(f"master stat failed: {_err}") from _err
        if _mst is not None:
            if _stat.S_ISLNK(_mst.st_mode) or not _stat.S_ISREG(_mst.st_mode):
                raise ValueError(
                    f"symlinked or non-regular master key refused: {master}")
            try:
                (dest_dir / "keys").mkdir(parents=True, exist_ok=True)
                shutil.copy2(master, dest_dir / "keys" / "master.key")
            except (OSError, MemoryError) as _err:
                raise ValueError(f"master copy failed: {_err}") from _err
        log = TxLog.open(copy_root)
        try:
            return {row["id"]: row for row in canonical_projections(log)}
        finally:
            log.close()


def differ(a_dir, b_dir):
    # Both sides attempted (R13 F4): per-side errors and counts (null when
    # a side could not be read) instead of zeroed evidence for the other.
    errors, pa, pb = {}, None, None
    try:
        pa = projections(a_dir)
    except Exception as err:  # noqa: BLE001 - fail closed with error evidence
        errors["a"] = f"{type(err).__name__}: {err}"[:200]
    try:
        pb = projections(b_dir)
    except Exception as err:  # noqa: BLE001 - fail closed with error evidence
        errors["b"] = f"{type(err).__name__}: {err}"[:200]
    if errors:
        return {"equal": False,
                "error": "; ".join(f"{k}: {v}" for k, v in errors.items()),
                "errors": errors,
                "only_a": [], "only_b": [], "different": [],
                "counts": {"a": len(pa) if pa is not None else None,
                           "b": len(pb) if pb is not None else None}}
    only_a = sorted(set(pa) - set(pb))
    only_b = sorted(set(pb) - set(pa))
    different = sorted(i for i in set(pa) & set(pb) if pa[i] != pb[i])
    return {
        "equal": not (only_a or only_b or different),
        "only_a": only_a,
        "only_b": only_b,
        "different": different,
        "counts": {"a": len(pa), "b": len(pb)},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(prog="differ.py")
    parser.add_argument("a")
    parser.add_argument("b")
    args = parser.parse_args(argv)
    result = differ(args.a, args.b)
    try:
        print(json.dumps(result, ensure_ascii=True, sort_keys=True))
        sys.stdout.flush()
    except (OSError, MemoryError):
        import contextlib
        import os
        with contextlib.suppress(Exception):
            _fd = os.open(os.devnull, os.O_WRONLY)
            os.dup2(_fd, sys.stdout.fileno())
        return 1
    return 0 if result["equal"] else 1


if __name__ == "__main__":
    sys.exit(main())
