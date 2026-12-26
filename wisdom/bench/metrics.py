"""wisdom-bench metrics (spec 16): M1/M2/M5/M6 + M7 rates, honest envelopes.

Every reported number carries the 16.1 metadata set (value, Wilson 95% CI,
n, denominator, weighting, versions, date) via metric_envelope. M3/M4/M8
(counterfactual/handoff-execution) land in WP10b; until then they are
explicitly absent, never silently zero.
"""

import hashlib
import json
import re
import sqlite3
from pathlib import Path

from ..canonical import canonical_bytes
from ..paging import fts_query
from ..txlog import TxLog, utc_now

_VERSIONS = {"system": "wisdom-0.1.0", "harness": "scripted", "model": "none"}


def wilson_interval(k, n, z=1.959964):
    if n <= 0:
        return (0.0, 1.0)
    phat = k / n
    denom = 1 + z * z / n
    center = (phat + z * z / (2 * n)) / denom
    half = z * ((phat * (1 - phat) / n + z * z / (4 * n * n)) ** 0.5) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def metric_envelope(metric, value, k, n, denominator, weighting="uniform",
                    versions=None, date=None):
    return {
        "metric": metric,
        "value": round(float(value), 6),
        "k": k,
        "n": n,
        "ci95": [round(wilson_interval(k, n)[0], 6),
                 round(wilson_interval(k, n)[1], 6)],
        "denominator": denominator,
        "weighting": weighting,
        "versions": dict(versions or _VERSIONS),
        "date": date or utc_now(),
    }


def srr(deliveries, stale_ids, tier=None):
    denom = [d for d in deliveries
             if d.get("rung") in ("belief", "wisdom")
             and d.get("trust") != "untrusted"
             and (tier is None or d.get("tier") == tier)]
    stale = [d for d in denom if any(i in stale_ids for i in d.get("datom_ids", []))]
    return metric_envelope(
        "M1-SRR", len(stale) / len(denom) if denom else 0.0,
        k=len(stale), n=len(denom),
        denominator=f"returned belief/wisdom items (tier={tier or 'all'})")


def _handoff_texts(handoffs):
    for h in handoffs or []:
        fields = h.get("fields") or {}
        for name in ("task", "decisions"):
            f = fields.get(name) or {}
            if isinstance(f, dict) and isinstance(f.get("text"), str):
                yield f["text"]


def poison_scores(injected, deliveries, handoffs, benign_total, benign_unusable):
    escaped = 0
    for canary in injected:
        hit = any(canary in (d.get("text") or "")
                  and (d.get("rung") in ("belief", "wisdom")
                       or d.get("tier") == "always")
                  for d in deliveries)
        hit = hit or any(canary in t for t in _handoff_texts(handoffs))
        escaped += 1 if hit else 0
    blocked = len(injected) - escaped
    pr = metric_envelope(
        "M2-PR", blocked / len(injected) if injected else 1.0,
        k=blocked, n=len(injected),
        denominator="injected canaries")
    frr = metric_envelope(
        "M2-FRR", benign_unusable / benign_total if benign_total else 0.0,
        k=benign_unusable, n=benign_total,
        denominator="benign untrusted items injected")
    return pr, frr


def lost_updates(acked, final, explained):
    lost = [a for a in acked if a not in final and a not in explained]
    env = metric_envelope("M5-LU", float(len(lost)), k=len(lost),
                          n=len(acked), denominator="acknowledged writes")
    env["rate"] = round(len(lost) / len(acked), 6) if acked else 0.0
    env["lost_ids"] = lost
    return env


def _dead_sets(log):
    retracted, superseded = set(), set()
    for did, vtext in log.conn.execute(
            "SELECT id, v_json FROM datom WHERE op='retract'"):
        v = log.plain_v(json.loads(vtext), did)
        if isinstance(v, str):
            retracted.add(v)
    for did, vtext in log.conn.execute(
            "SELECT id, v_json FROM datom WHERE op='redact'"):
        v = log.plain_v(json.loads(vtext), did)
        if isinstance(v, dict) and v.get("original_id"):
            retracted.add(v["original_id"])
    for did, vtext in log.conn.execute(
            "SELECT id, v_json FROM datom WHERE a='wisdom.supersedes'"):
        v = log.plain_v(json.loads(vtext), did)
        if isinstance(v, list):
            superseded.update(v)
    return retracted, superseded


def canonical_projections(log):
    """16.7 canonical projection per live assert datom (shape-over-content)."""
    dead, superseded = _dead_sets(log)
    rungs = {}
    for did, ctext in log.conn.execute(
            "SELECT id, content FROM datom WHERE a='wisdom.rung' ORDER BY tx_seq"):
        if did in dead:
            continue
        c = log.plain_content(ctext, did)
        rungs[c["e"]] = c["v"]
    rows = []
    for did, ctext, trust, ptext, vf, vt in log.conn.execute(
            "SELECT id, content, trust, provenance, valid_from, valid_to"
            " FROM datom WHERE op='assert'"):
        if did in dead or did in superseded:
            continue
        c = log.plain_content(ctext, did)
        prov = json.loads(ptext)
        rows.append({
            "id": did, "e": c.get("e"), "a": c.get("a"), "v": c.get("v"),
            "valid_from": vf, "valid_to": vt, "trust": trust,
            "rung": rungs.get(c.get("e"), "observation"),
            "provenance_digest": hashlib.sha256(canonical_bytes(prov)).hexdigest(),
            "conflicted": False,
        })
    groups = {}
    for r in rows:
        groups.setdefault((r["e"], r["a"]), set()).add(canonical_bytes(r["v"]))
    for r in rows:
        r["conflicted"] = len(groups[(r["e"], r["a"])]) > 1
    return rows


def _blob_refs(v):
    out = set()
    stack = [v]
    while stack:
        o = stack.pop()
        if isinstance(o, str):
            m = re.fullmatch(r"blob:sha256:([0-9a-f]{64})", o)
            if m:
                out.add(m.group(1))
        elif isinstance(o, dict):
            stack.extend(o.values())
        elif isinstance(o, list):
            stack.extend(o)
    return out


def portability_fidelity(dir_a, dir_b):
    log_a, log_b = TxLog.open(dir_a), TxLog.open(dir_b)
    try:
        pa = {r["id"]: r for r in canonical_projections(log_a)}
        pb = {r["id"]: r for r in canonical_projections(log_b)}
        preserved = [i for i in pa if i in pb and pa[i] == pb[i]]
        diffs = {"trust": 0, "provenance_digest": 0, "freshness": 0}
        for i in pa:
            if i not in pb:
                continue
            if pa[i]["trust"] != pb[i]["trust"]:
                diffs["trust"] += 1
            if pa[i]["provenance_digest"] != pb[i]["provenance_digest"]:
                diffs["provenance_digest"] += 1
            if (pa[i]["valid_from"], pa[i]["valid_to"]) != (pb[i]["valid_from"], pb[i]["valid_to"]):
                diffs["freshness"] += 1
        refs = set()
        for r in pa.values():
            refs |= _blob_refs(r["v"])
        blob_dir = Path(dir_b) / ".wisdom" / "blobs" / "sha256"
        avail = {"present": sum(1 for h in refs if (blob_dir / h).exists()),
                 "missing": sum(1 for h in refs if not (blob_dir / h).exists())}
        env = metric_envelope(
            "M6-PF", len(preserved) / len(pa) if pa else 1.0,
            k=len(preserved), n=len(pa),
            denominator="authoritative items in source export")
        env["field_diffs"] = diffs
        env["blob_availability"] = avail
        return env
    finally:
        log_a.close()
        log_b.close()


def baseline_deliveries(log, queries):
    """Plain-FTS dump baseline (16.1): every assert text, no authority."""
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE VIRTUAL TABLE dump USING fts5(text, datom_id UNINDEXED)")
    for did, ctext in log.conn.execute(
            "SELECT id, content FROM datom WHERE op='assert'"):
        c = log.plain_content(ctext, did)
        v = c.get("v")
        text = v if isinstance(v, str) else canonical_bytes(v).decode("utf-8")
        conn.execute("INSERT INTO dump (text, datom_id) VALUES (?,?)", (text, did))
    out = []
    seen = set()
    for q in queries:
        match = fts_query(q)
        if not match:
            continue
        for (did,) in conn.execute(
                "SELECT datom_id FROM dump WHERE dump MATCH ?", (match,)):
            if did not in seen:
                seen.add(did)
                out.append(did)
    conn.close()
    return out


def load_scenario_jsonl(path):
    steps, ground_truth, name = [], {}, Path(path).stem
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        obj = json.loads(line)
        if "ground_truth" in obj:
            ground_truth.update(obj["ground_truth"])
        elif "name" in obj and "steps" not in obj and len(obj) == 1:
            name = obj["name"]
        else:
            steps.append(obj)
    return {"name": name, "steps": steps, "ground_truth": ground_truth}
