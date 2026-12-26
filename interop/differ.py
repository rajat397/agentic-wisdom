"""WP13 interop projection differ: canonical projections of two project
logs must be identical after an export/import exchange (C-803 shape).

Usage: python3 interop/differ.py <project-a> <project-b>
Prints JSON {equal, only_a, only_b, different, counts}; exit 0 iff equal.
Rows are canonical projections (wisdom.bench.metrics.canonical_projections):
shape-over-content digests, never raw private payloads beyond the
projection fields themselves.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wisdom.bench.metrics import canonical_projections  # noqa: E402
from wisdom.txlog import TxLog  # noqa: E402


def projections(project_dir):
    log = TxLog.open(project_dir)
    try:
        return {row["id"]: row for row in canonical_projections(log)}
    finally:
        log.close()


def differ(a_dir, b_dir):
    pa, pb = projections(a_dir), projections(b_dir)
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
