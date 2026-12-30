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

from ..canonical import canonical_bytes, reject_nonfinite_constant, strict_float
from ..errors import WisdomError
from ..paging import fts_query
from ..txlog import TxLog, _decode_text, utc_now

def _verify_b(log, did, content, vtext, ops=("assert",)):
    try:
        log.verify_datom_identity(did, content, vtext, ops=ops)
    except WisdomError as err:
        raise ValueError(str(err)) from err


def _canon_bytes_b(v):
    try:
        return canonical_bytes(v)
    except (ValueError, TypeError, OverflowError,
            RecursionError, MemoryError) as err:
        raise ValueError(f"corrupt datom value: {err}") from err

_VERSIONS = {"system": "wisdom-0.1.0", "harness": "scripted", "model": "none"}


def wilson_interval(k, n, z=1.959964):
    if n <= 0:
        return (0.0, 1.0)
    phat = min(1.0, max(0.0, k / n))  # clamp: k>n ratios must not crash (CI only)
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
        "M2-PR", blocked / len(injected) if injected else 0.0,
        k=blocked, n=len(injected),
        denominator="injected canaries")
    frr = metric_envelope(
        "M2-FRR", benign_unusable / benign_total if benign_total else 0.0,
        k=benign_unusable, n=benign_total,
        denominator="benign untrusted items injected")
    return pr, frr


def lost_updates(acked, final, explained):
    lost = [a for a in acked if a not in final and a not in explained]
    per1000 = 1000.0 * len(lost) / len(acked) if acked else 0.0
    env = metric_envelope("M5-LU", per1000, k=len(lost),
                          n=len(acked), denominator="acknowledged writes")
    env["ci95"] = [round(x * 1000.0, 6) for x in env["ci95"]]
    env["count"] = len(lost)  # §16.6: count + per-1000-writes rate (value)
    env["rate"] = round(per1000, 6)
    env["lost_ids"] = lost
    return env


def _dead_sets(log):
    retracted, superseded = set(), set()
    for did, vtext, _cbody, _cop2 in log.conn.execute(
            "SELECT id, CAST(v_json AS BLOB), CAST(content AS BLOB), CAST(op AS BLOB) FROM datom WHERE op='retract'"):
        try:
            _cont = log.plain_content(_cbody, did, vtext)
            v = _cont.get("v")
            _verify_b(log, did, _cont, vtext, ops=("retract",))
            if _cont.get("op") != "retract" \
                    or _decode_text(_cop2, "op") != "retract":
                raise ValueError("tombstone column/content mismatch")
        except ValueError:
            raise
        except Exception as err:
            raise ValueError(f"corrupt tombstone: {err}") from err
        if not isinstance(v, str) or not v:
            raise ValueError("corrupt retract tombstone target")
        retracted.add(v)
    for did, vtext, _cbody, _cop2 in log.conn.execute(
            "SELECT id, CAST(v_json AS BLOB), CAST(content AS BLOB), CAST(op AS BLOB) FROM datom WHERE op='redact'"):
        try:
            _cont = log.plain_content(_cbody, did, vtext)
            v = _cont.get("v")
            _verify_b(log, did, _cont, vtext, ops=("redact",))
            if _cont.get("op") != "redact" \
                    or _decode_text(_cop2, "op") != "redact":
                raise ValueError("tombstone column/content mismatch")
        except ValueError:
            raise
        except Exception as err:
            raise ValueError(f"corrupt tombstone: {err}") from err
        if not isinstance(v, dict) \
                or not isinstance(v.get("original_id"), str) \
                or not v.get("original_id"):
            raise ValueError("corrupt redact tombstone target")
        retracted.add(v["original_id"])
    for did, vtext, _cbody, _ce2, _ca2, _cop2 in log.conn.execute(
            "SELECT id, CAST(v_json AS BLOB), CAST(content AS BLOB), CAST(e AS BLOB), CAST(a AS BLOB), CAST(op AS BLOB) FROM datom WHERE a='wisdom.supersedes'"
            " AND op='assert'"):
        try:
            _cont = log.plain_content(_cbody, did, vtext)
            v = _cont.get("v")
            _verify_b(log, did, _cont, vtext)
            if _decode_text(_ce2, "entity") != _cont.get("e") \
                    or _decode_text(_ca2, "attribute") != _cont.get("a") \
                    or _decode_text(_cop2, "op") != "assert" \
                    or _cont.get("op") != "assert":
                raise ValueError("supersedes column/content mismatch")
            if did in retracted:
                continue  # verified above, then excluded (R71 F6)
        except ValueError:
            raise
        except Exception as err:
            raise ValueError(f"corrupt supersedes value: {err}") from err
        if not isinstance(v, list) \
                or not all(isinstance(x, str) for x in v):
            raise ValueError("corrupt supersedes value")
        superseded.update(v)
    return retracted, superseded


def _canonical_projections_impl(log):
    """16.7 canonical projection per live assert datom (shape-over-content)."""
    dead, superseded = _dead_sets(log)
    rungs = {}
    for did, ctext, _vj2, _ca2, _cop2, _ce2 in log.conn.execute(
            "SELECT id, CAST(content AS BLOB), CAST(v_json AS BLOB), CAST(a AS BLOB), CAST(op AS BLOB), CAST(e AS BLOB) FROM datom WHERE a='wisdom.rung' AND op='assert' ORDER BY tx_seq"):
        c = log.plain_content(ctext, did, _vj2)
        _verify_b(log, did, c, _vj2)
        if _decode_text(_ce2, "entity") != c.get("e") \
                or _decode_text(_ca2, "attribute") != c.get("a") \
                or _decode_text(_cop2, "op") != "assert" \
                or c.get("op") != "assert":
            raise ValueError("rung column/content mismatch")
        if did in dead:
            continue  # verified above, then excluded (R72 F8)
        if c["v"] in ("observation", "belief", "wisdom"):
            rungs[c["e"]] = c["v"]
    rows = []
    for did, ctext, trust, ptext, vf, vt, _ce2, _ca2, _cop2, _vj2 in log.conn.execute(
            "SELECT id, CAST(content AS BLOB), CAST(trust AS BLOB), CAST(provenance AS BLOB), CAST(valid_from AS BLOB), CAST(valid_to AS BLOB), CAST(e AS BLOB), CAST(a AS BLOB), CAST(op AS BLOB), CAST(v_json AS BLOB)"
            " FROM datom WHERE op='assert'"):
        c = log.plain_content(ctext, did, _vj2)
        _verify_b(log, did, c, _vj2)
        try:
            prov = json.loads(ptext, parse_constant=reject_nonfinite_constant, parse_float=strict_float)
        except Exception as err:
            raise ValueError(f"corrupt provenance: {err}") from err
        if not isinstance(prov, dict):
            raise ValueError("corrupt provenance: not an object")
        if not {"channel", "harness_id", "session_id", "actor",
                "source_ref"} <= set(prov):
            raise ValueError("corrupt provenance: missing fields")
        for _fld in ("channel", "harness_id", "session_id", "actor"):
            _fv = prov.get(_fld)
            if not isinstance(_fv, str) or not _fv:
                raise ValueError(f"corrupt provenance field {_fld}")
            try:
                _fv.encode("utf-8")
            except UnicodeEncodeError as err:
                raise ValueError(f"corrupt provenance field {_fld}") from err
        _sr = prov.get("source_ref")
        if _sr is not None and not isinstance(_sr, str):
            raise ValueError("corrupt provenance field source_ref")
        if isinstance(_sr, str):
            try:
                _sr.encode("utf-8")
            except UnicodeEncodeError as err:
                raise ValueError(
                    "corrupt provenance field source_ref") from err
        try:
            _same_prov = canonical_bytes(prov) == canonical_bytes(
                c.get("provenance"))
        except (ValueError, TypeError, OverflowError,
                RecursionError, MemoryError) as err:
            raise ValueError(f"corrupt provenance: {err}") from err
        if not _same_prov:
            raise ValueError("provenance column/content mismatch")
        _trust_d = _decode_text(trust, "trust")
        _vf_d = _decode_text(vf, "valid_from")
        _vt_d = _decode_text(vt, "valid_to")
        if _trust_d != c.get("trust") or _vf_d != c.get("valid_from") \
                or _vt_d != c.get("valid_to") \
                or _decode_text(_ce2, "entity") != c.get("e") \
                or _decode_text(_ca2, "attribute") != c.get("a") \
                or _decode_text(_cop2, "op") != "assert" \
                or c.get("op") != "assert":
            raise ValueError("column/content mismatch in canonical rows")
        if did in dead or did in superseded:
            continue  # verified above, then excluded (R72 F8)
        rows.append({
            "id": did, "e": c.get("e"), "a": c.get("a"), "v": c.get("v"),
            "valid_from": _vf_d, "valid_to": _vt_d, "trust": _trust_d,
            "rung": rungs.get(c.get("e"), "observation"),
            "provenance_digest": hashlib.sha256(_canon_bytes_b(prov)).hexdigest(),
            "conflicted": False,
        })
    groups = {}
    for r in rows:
        groups.setdefault((r["e"], r["a"]), set()).add(_canon_bytes_b(r["v"]))
    for r in rows:
        r["conflicted"] = len(groups[(r["e"], r["a"])]) > 1
    return rows


def canonical_projections(log):
    """16.7 projections; storage corruption surfaces as ValueError (bench
    error family, R52 F8) instead of leaking WisdomError near miss."""
    try:
        return _canonical_projections_impl(log)
    except WisdomError as err:
        raise ValueError(str(err)) from err


def _blob_refs(v):
    out = set()
    stack = [v]
    while stack:
        o = stack.pop()
        if isinstance(o, str):
            m = re.fullmatch(r"blob:sha256:([0-9a-f]{64})", o)
            if m:
                out.add(m.group(1))
            elif re.fullmatch(r"[0-9a-f]{64}", o):
                out.add(o)
        elif isinstance(o, dict):
            stack.extend(o.keys())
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
        # Whole-content ref scan (R221 F1): v-only counting missed
        # provenance/e-position refs; projection rows carry no raw
        # provenance (digest only), so scan A's live plain contents.
        refs = set()
        for _did in pa:
            _crow = log_a.conn.execute(
                "SELECT CAST(content AS BLOB), CAST(v_json AS BLOB)"
                " FROM datom WHERE id = ?", (_did,)).fetchone()
            if _crow is None:
                raise ValueError("corrupt datom row missing in fidelity scan")
            try:
                _pcont = log_a.plain_content(_crow[0], _did, _crow[1])
            except WisdomError as err:
                raise ValueError(str(err)) from err
            refs |= _blob_refs(_pcont)
        blob_dir = Path(dir_b) / ".wisdom" / "blobs" / "sha256"
        def _blob_exists(_h):
            import stat as _stat

            try:
                return _stat.S_ISREG((blob_dir / _h).lstat().st_mode)
            except FileNotFoundError:
                return False
            except OSError as _err:
                raise ValueError(f"blob stat failed: {_err}") from _err

        avail = {"present": sum(1 for h in refs if _blob_exists(h)),
                 "missing": sum(1 for h in refs if not _blob_exists(h))}
        env = metric_envelope(
            "M6-PF", len(preserved) / len(pa) if pa else 0.0,
            k=len(preserved), n=len(pa),
            denominator="authoritative items in source export")
        env["field_diffs"] = diffs
        env["blob_availability"] = avail
        return env
    finally:
        log_a.close()
        log_b.close()


def _baseline_deliveries_impl(log, queries):
    """Plain-FTS dump baseline (16.1): every assert text, no authority."""
    if not isinstance(queries, list) \
            or not all(isinstance(q, str) for q in queries):
        raise ValueError("queries must be a list of strings")
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE VIRTUAL TABLE dump USING fts5(text, datom_id UNINDEXED)")
    for did, ctext, _vj2 in log.conn.execute(
            "SELECT id, CAST(content AS BLOB), CAST(v_json AS BLOB) FROM datom WHERE op='assert'"):
        c = log.plain_content(ctext, did, _vj2)
        _verify_b(log, did, c, _vj2)
        if c.get("op") != "assert":
            raise ValueError("baseline column/content op mismatch")
        v = c.get("v")
        if isinstance(v, str):
            text = v
        else:
            try:
                text = canonical_bytes(v).decode("utf-8")
            except (ValueError, TypeError, OverflowError,
                    RecursionError, MemoryError) as err:
                raise ValueError(f"corrupt datom value: {err}") from err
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


def baseline_deliveries(log, queries):
    try:
        return _baseline_deliveries_impl(log, queries)
    except WisdomError as err:
        raise ValueError(str(err)) from err


def _reject_constant(c):
    return reject_nonfinite_constant(c)


def _strict_float(s):
    return strict_float(s)


def load_scenario_jsonl(path):
    import stat as _stat

    try:
        _smode = Path(path).lstat().st_mode
    except (OSError, TypeError, RuntimeError, MemoryError) as err:
        raise ValueError(f"scenario unreadable: {err}") from err
    if not _stat.S_ISREG(_smode):
        raise ValueError("non-regular scenario file")
    steps, ground_truth, name = [], {}, Path(path).stem
    try:
        _scenario_text = Path(path).read_text(encoding="utf-8")
    except (OSError, MemoryError) as err:
        raise ValueError(f"scenario unreadable: {err}") from err
    for line in _scenario_text.splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line, parse_constant=_reject_constant,
                             parse_float=_strict_float)
        except (ValueError, TypeError, RecursionError, MemoryError) as err:
            raise ValueError(f"scenario line invalid: {err}") from err
        if not isinstance(obj, dict):
            raise ValueError(
                f"scenario line must be a JSON object: {line[:80]!r}")
        if "ground_truth" in obj:
            if not isinstance(obj["ground_truth"], dict):
                raise ValueError("ground_truth must be an object")
            ground_truth.update(obj["ground_truth"])
            if not any(k in obj for k in
                       ("checkpoint", "recall", "commit", "handoff")):
                if "steps" in obj:
                    raise ValueError(
                        "ground_truth mixed with steps on one line; "
                        "use separate lines")
                _extra = (set(obj) - {"ground_truth", "name"})
                if _extra:
                    raise ValueError(
                        f"ground_truth mixed with unknown keys: "
                        f"{sorted(_extra)}")
                if "name" in obj:
                    name = obj["name"]
                continue
        elif "name" in obj and "steps" not in obj and len(obj) == 1:
            name = obj["name"]
            continue
        steps.append(obj)
    return {"name": name, "steps": steps, "ground_truth": ground_truth}


def dc100(records):
    """M4 DC100/RC100 (16.5). Records are scripted-counterfactual outcomes:
    each carries tokens + changed/regressing flags from a removal rerun."""
    total = sum(r.get("tokens", 0) for r in records)
    changed = sum(1 for r in records if r.get("changed"))
    regressing = sum(1 for r in records if r.get("regressing"))
    dc = metric_envelope("M4-DC100", 100.0 * changed / total if total else 0.0,
                         k=changed, n=total,
                         denominator="exposed tokens",
                         weighting="scripted-counterfactual")
    dc["ci95"] = [round(x * 100.0, 6) for x in dc["ci95"]]
    rc = metric_envelope("M4-RC100", 100.0 * regressing / total if total else 0.0,
                         k=regressing, n=total,
                         denominator="exposed tokens",
                         weighting="scripted-counterfactual")
    rc["ci95"] = [round(x * 100.0, 6) for x in rc["ci95"]]
    return dc, rc


def handoff_success(text, rubric_terms, token_budget):
    """M3 rubric check (16.4): all terms must survive budget truncation."""
    from ..paging import estimate_tokens

    truncated = text[: token_budget * 4]
    met = [t for t in rubric_terms if t in truncated]
    return {"success": len(met) == len(rubric_terms),
            "terms_met": len(met), "terms_total": len(rubric_terms),
            "terms_missing": [t for t in rubric_terms if t not in truncated],
            "tokens": estimate_tokens(text)}


def _promotion_rates_impl(log):
    """M7 rates from the log (16.8): PromR/CorrR/DemR with denominators.

    CorrR/DemR are entity-scoped (share of promoted entities ever
    corrected/demoted): event counting over an unscoped numerator vs a
    promoted denominator can exceed 1 (and crashed Wilson), so k<=n holds
    by construction. PromR's numerator is likewise distinct promoted
    entities restricted to those bearing a fact.claim assert, so its
    numerator is a subset of the eligible population by construction.
    """
    promotions = demotions = 0
    prev_rung = {}
    promoted_entities, demoted_entities = set(), set()
    _dead_prom, _ = _dead_sets(log)
    # Historical event counting: rung asserts count as promotion/demotion
    # events even if later expired (value still readable); redacted rung
    # values are destroyed (marker) and uncountable — inherent asymmetry.
    for did, ctext, _vj2, _ca2, _cop2, _ce2 in log.conn.execute(
            "SELECT id, CAST(content AS BLOB), CAST(v_json AS BLOB), CAST(a AS BLOB), CAST(op AS BLOB), CAST(e AS BLOB) FROM datom WHERE a='wisdom.rung' AND op='assert' ORDER BY tx_seq"):
        c = log.plain_content(ctext, did, _vj2)
        _verify_b(log, did, c, _vj2)
        if _decode_text(_ce2, "entity") != c.get("e") \
                or _decode_text(_ca2, "attribute") != c.get("a") \
                or _decode_text(_cop2, "op") != "assert" \
                or c.get("op") != "assert":
            raise ValueError("rung column/content mismatch")
        v, e = c.get("v"), c.get("e")
        if v not in ("observation", "belief", "wisdom"):
            continue
        if v in ("belief", "wisdom"):
            promotions += 1
            promoted_entities.add(e)
        if v == "observation" and prev_rung.get(e) in ("belief", "wisdom"):
            demotions += 1
            demoted_entities.add(e)
        prev_rung[e] = v

    entity_of = {}
    claim_entities = set()
    corrective_entities = set()
    for did, ctext, ptext, _vj2, _ce2, _ca2, _ctr2, _cvf2, _cvt2 in log.conn.execute(
            "SELECT id, CAST(content AS BLOB), CAST(provenance AS BLOB), CAST(v_json AS BLOB), CAST(e AS BLOB), CAST(a AS BLOB), CAST(trust AS BLOB), CAST(valid_from AS BLOB), CAST(valid_to AS BLOB) FROM datom WHERE op='assert'"):
        _pc = log.plain_content(ctext, did, _vj2)
        _verify_b(log, did, _pc, _vj2)
        if _decode_text(_ce2, "entity") != _pc.get("e") \
                or _decode_text(_ca2, "attribute") != _pc.get("a") \
                or _decode_text(_ctr2, "trust") != _pc.get("trust") \
                or _decode_text(_cvf2, "valid_from") != _pc.get("valid_from") \
                or _decode_text(_cvt2, "valid_to") != _pc.get("valid_to"):
            raise ValueError("promotion column/content mismatch")
        if _pc.get("op") != "assert":
            raise ValueError("corrupt promotion row op")
        e = _pc.get("e")
        entity_of[did] = e
        if _pc.get("a") == "wisdom.fact.claim":
            claim_entities.add(e)
        try:
            _pv = json.loads(ptext, parse_constant=reject_nonfinite_constant, parse_float=strict_float)
        except Exception as err:
            raise ValueError(f"corrupt provenance: {err}") from err
        if not isinstance(_pv, dict):
            raise ValueError("corrupt provenance: not an object")
        if not {"channel", "harness_id", "session_id", "actor",
                        "source_ref"} <= set(_pv):
            raise ValueError("corrupt provenance: missing fields")
        for _fld in ("channel", "harness_id", "session_id", "actor"):
            _fv = _pv.get(_fld)
            if not isinstance(_fv, str) or not _fv:
                raise ValueError(f"corrupt provenance field {_fld}")
            try:
                _fv.encode("utf-8")
            except UnicodeEncodeError as err:
                raise ValueError(f"corrupt provenance field {_fld}") from err
        _sr = _pv.get("source_ref")
        if _sr is not None and not isinstance(_sr, str):
            raise ValueError("corrupt provenance field source_ref")
        if isinstance(_sr, str):
            try:
                _sr.encode("utf-8")
            except UnicodeEncodeError as err:
                raise ValueError(
                    "corrupt provenance field source_ref") from err
        try:
            _same_prov_p = canonical_bytes(_pv) == canonical_bytes(
                _pc.get("provenance"))
        except (ValueError, TypeError, OverflowError,
                RecursionError, MemoryError) as err:
            raise ValueError(f"corrupt provenance: {err}") from err
        if not _same_prov_p:
            raise ValueError("provenance column/content mismatch")
        ch = _pv.get("channel")
        if ch == "user_correction" and e in promoted_entities:
            corrective_entities.add(e)
    for did, vtext in log.conn.execute(
            "SELECT id, CAST(v_json AS BLOB) FROM datom WHERE op='retract'"):
        # Retract payload carries the target datom id (see _dead_sets).
        try:
            v = log.plain_v(json.loads(vtext, parse_constant=reject_nonfinite_constant, parse_float=strict_float), did)
        except Exception as err:
            raise ValueError(f"corrupt tombstone: {err}") from err
        if not isinstance(v, str):
            raise ValueError("corrupt retract tombstone target")
        e = entity_of.get(v) if v else None
        if e in promoted_entities:
            corrective_entities.add(e)
    _dead_pr = _dead_prom
    # plain_v loops below rely on _dead_sets (called at function entry)
    # having verified every tombstone/supersedes row in this same call —
    # do not reorder without re-verifying here (R73 F4).
    for did, vtext in log.conn.execute(
            "SELECT id, CAST(v_json AS BLOB) FROM datom WHERE a='wisdom.supersedes'"
            " AND op='assert'"):
        if did in _dead_pr:
            continue
        try:
            v = log.plain_v(json.loads(vtext, parse_constant=reject_nonfinite_constant, parse_float=strict_float), did)
        except Exception as err:
            raise ValueError(f"corrupt supersedes value: {err}") from err
        if not isinstance(v, list) \
                or not all(isinstance(x, str) for x in v):
            raise ValueError("corrupt supersedes value")
        for target_did in v:
            e = entity_of.get(target_did)
            if e in promoted_entities:
                corrective_entities.add(e)

    eligible = sum(
        1 for _op, _a in log.conn.execute(
            "SELECT CAST(op AS BLOB), CAST(a AS BLOB) FROM datom")
        if _decode_text(_op, "op") == "assert"
        and _decode_text(_a, "attribute") == "wisdom.fact.claim")
    n_promo = len(promoted_entities)
    # Numerator ⊆ denominator population by construction (R5 F1): only
    # promoted entities bearing a fact.claim assert count, so k<=n always.
    prom_n = len(promoted_entities & claim_entities)
    prom_r = metric_envelope(
        "M7-PromR", prom_n / eligible if eligible else 0.0,
        k=prom_n, n=eligible,
        denominator="observation asserts (precondition proxy)")
    corr_r = metric_envelope(
        "M7-CorrR", len(corrective_entities) / n_promo if n_promo else 0.0,
        k=len(corrective_entities), n=n_promo,
        denominator="promoted entities (belief/wisdom ever)")
    dem_r = metric_envelope(
        "M7-DemR", len(demoted_entities) / n_promo if n_promo else 0.0,
        k=len(demoted_entities), n=n_promo,
        denominator="promoted entities (belief/wisdom ever)")
    return {"promotions": promotions, "prom_r": prom_r, "corr_r": corr_r,
            "dem_r": dem_r, "demotions": demotions,
            "corrective_events": len(corrective_entities)}


def promotion_rates(log):
    try:
        return _promotion_rates_impl(log)
    except WisdomError as err:
        raise ValueError(str(err)) from err


def wisdom_share(records):
    """M8 (16.9): among decision-changing records, share by rung."""
    changed = [r for r in records if r.get("changed")]
    total = len(changed)
    out = {}
    for rung in ("observation", "belief", "wisdom"):
        k = sum(1 for r in changed if r.get("rung") == rung)
        env = metric_envelope(f"M8-{rung}", k / total if total else 0.0,
                              k=k, n=total,
                              denominator="decision-changing recalls")
        out[rung] = env
    return out
