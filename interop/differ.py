"""WP13 interop projection differ: canonical projections of two project
logs must be identical after an export/import exchange (C-803 shape).

Usage: python3 interop/differ.py <project-a> <project-b>
Prints JSON {equal, only_a, only_b, different, counts[, error]}; exit 0
iff equal. Fail-closed: missing/corrupt projects yield equal=false with
an error field and are never created or mutated — projections are
computed on a throwaway copy of each log (R12 F1).

Projection fields are those of wisdom.bench.metrics.canonical_projections
(e, a, v, valid_from, valid_to, trust, rung, provenance_digest,
conflicted). Freshness state and parent_tx linkage are not part of the
projection; they are covered by the C-801 re-export tests elsewhere.
"""

import argparse
import json
import shutil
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
    if not db.is_file():
        raise FileNotFoundError(f"no wisdom log at {project_dir}")
    with tempfile.TemporaryDirectory() as td:
        copy_root = Path(td) / "proj"
        # Whole .wisdom tree: master key material must travel with the db
        # or TxLog.open mints a fresh one and wrapped values fail integrity.
        shutil.copytree(db.parent, copy_root / ".wisdom")
        log = TxLog.open(copy_root)
        try:
            return {row["id"]: row for row in canonical_projections(log)}
        finally:
            log.close()


def differ(a_dir, b_dir):
    try:
        pa = projections(a_dir)
    except Exception as err:  # noqa: BLE001 - fail closed with error evidence
        return {"equal": False, "error": f"{type(err).__name__}: {err}"[:200],
                "only_a": [], "only_b": [], "different": [],
                "counts": {"a": 0, "b": 0}}
    try:
        pb = projections(b_dir)
    except Exception as err:  # noqa: BLE001 - fail closed with error evidence
        return {"equal": False, "error": f"{type(err).__name__}: {err}"[:200],
                "only_a": [], "only_b": [], "different": [],
                "counts": {"a": len(pa), "b": 0}}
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
    print(json.dumps(result, ensure_ascii=True, sort_keys=True))
    return 0 if result["equal"] else 1


if __name__ == "__main__":
    sys.exit(main())
