"""Conformance registry (WP13): every spec section-15 C-ID is shipped,
partial, or explicitly deferred to an owning work package — the single
source consumed by tests/test_conformance.py (meta-tests) and the
`wisdom conformance` runner for third-party implementers. Pending never
renders as pass.
"""

import os
import re
import stat
from pathlib import Path


def _read_regular(path):
    """Read a regular file only (R85 F9): FIFOs/devices/symlink-to-
    special files are unreadable rather than blocking readers."""
    _mode = path.lstat().st_mode
    if not stat.S_ISREG(_mode):
        raise OSError(f"non-regular file: {path}")
    return path.read_text()


def spec_ids(root):
    """C-IDs declared in <root>/docs/09-protocol-spec.md section 15."""
    text = _read_regular(Path(root) / "docs" / "09-protocol-spec.md")
    section15 = text.split("## 15. Conformance")[1].split("## 16.")[0]
    return sorted(set(re.findall(r"\*\*(C-\d+[a-z]*)\b", section15)))


def test_names(root, problems=None):
    """Test function names under <root>/tests; unreadable files become
    problems (when a list is passed) instead of raising (R12 F4)."""
    import ast as _ast

    names = set()
    for path in (Path(root) / "tests").glob("test_*.py"):
        try:
            text = _read_regular(path)
            _tree = _ast.parse(text)
        except (OSError, UnicodeDecodeError, SyntaxError, ValueError,
                RecursionError, MemoryError) as err:
            if problems is not None:
                problems.append(f"unreadable test file {path.name}: {err}")
            continue
        for _node in _tree.body:
            if isinstance(_node, (_ast.FunctionDef, _ast.AsyncFunctionDef)) \
                    and _node.name.startswith("test_"):
                names.add(_node.name)
    return names


_test_names = test_names  # backwards-compatible alias


def _mapped_integrity_problems(tests_dir, mapped_names):
    """Shadow/hollow detection for mapped tests (R168 F3): a mapped name
    defined twice in one module (the later stub wins at runtime) or with
    zero assert nodes is a registry problem, not shipped credit."""
    import ast as _ast

    problems = []
    tests_dir = Path(tests_dir)
    if not tests_dir.is_dir():
        return problems
    for path in sorted(tests_dir.glob("test_*.py")):
        try:
            _tree = _ast.parse(_read_regular(path))
        except Exception:
            continue  # unreadable files already reported by test_names
        _seen = {}
        _shadowed = set()
        _star_import = False
        _TYPEALIAS = getattr(_ast, "TypeAlias", ())

        def _target_names(_tgt):
            if isinstance(_tgt, _ast.Name):
                yield _tgt.id
            elif isinstance(_tgt, (_ast.Tuple, _ast.List)):
                for _e in _tgt.elts:
                    yield from _target_names(_e)
            elif isinstance(_tgt, _ast.Starred):
                yield from _target_names(_tgt.value)

        def _note(_names):
            for _nm in _names:
                if _nm in mapped_names:
                    _shadowed.add(_nm)

        def _header_children(_node):
            # Decorators/defaults/annotations/bases execute in the
            # enclosing scope at def time (R173 F1): descend them so a
            # walrus there is seen as a module-level binding.
            _out = list(_node.decorator_list)
            if isinstance(_node, _ast.ClassDef):
                _out += list(_node.bases)
                _out += [kw.value for kw in _node.keywords]
            else:
                _args = _node.args
                _out += list(_args.defaults)
                _out += [d for d in _args.kw_defaults if d is not None]
                for _a in (list(getattr(_args, "posonlyargs", []))
                           + list(_args.args) + list(_args.kwonlyargs)):
                    if _a.annotation is not None:
                        _out.append(_a.annotation)
                for _a in (_args.vararg, _args.kwarg):
                    if _a is not None and _a.annotation is not None:
                        _out.append(_a.annotation)
                if getattr(_node, "returns", None) is not None:
                    _out.append(_node.returns)
            for _tp in getattr(_node, "type_params", []) or []:
                for _attr in ("bound", "default_value"):
                    _cv = getattr(_tp, _attr, None)
                    if _cv is not None:
                        _out.append(_cv)
            return _out

        def _collect(_stmts):
            # Generic module-level walk (R170 F1/R171 F1/R172 F1):
            # descend every compound statement body (If/Try/For/While/
            # With/Match/...) but never into function/class scopes,
            # except their headers (decorator/default/base expressions
            # execute at module level and can rebind via walrus). Any
            # module-level binding of a mapped name by a non-def form
            # (assign/annassign/namedexpr/class/import/delete/for/with/
            # match/except/augassign/typealias/star) is recorded as a
            # shadow (order-insensitive over-approx: a binding before
            # the def is also flagged; defs remain authoritative only
            # when nothing else binds the name).
            nonlocal _star_import
            _stack = list(_stmts)
            while _stack:
                _node = _stack.pop()
                if isinstance(_node, (_ast.FunctionDef,
                                      _ast.AsyncFunctionDef)):
                    if _node.name in mapped_names:
                        _seen.setdefault(_node.name, []).append(_node)
                    _stack.extend(_header_children(_node))
                    continue
                if isinstance(_node, _ast.ClassDef):
                    if _node.name in mapped_names:
                        _shadowed.add(_node.name)
                    _stack.extend(_header_children(_node))
                    continue
                if isinstance(_node, _ast.Lambda):
                    _stack.extend(_node.args.defaults)
                    _stack.extend(d for d in _node.args.kw_defaults
                                  if d is not None)
                    _stack.extend(
                        a.annotation for a in
                        (list(getattr(_node.args, "posonlyargs", []))
                         + list(_node.args.args)
                         + list(_node.args.kwonlyargs))
                        if a.annotation is not None)
                    continue
                if isinstance(_node, _ast.Assign):
                    for _t in _node.targets:
                        _note(_target_names(_t))
                elif isinstance(_node, _ast.AnnAssign):
                    if _node.value is not None:
                        _note(_target_names(_node.target))
                elif isinstance(_node, _ast.NamedExpr):
                    _note(_target_names(_node.target))
                elif isinstance(_node, (_ast.Import, _ast.ImportFrom)):
                    for _al in _node.names:
                        if _al.name == "*":
                            _star_import = True
                        else:
                            _bound = _al.asname or _al.name.split(".")[0]
                            if _bound in mapped_names:
                                _shadowed.add(_bound)
                elif isinstance(_node, _ast.Delete):
                    for _t in _node.targets:
                        _note(_target_names(_t))
                elif isinstance(_node, (_ast.For, _ast.AsyncFor)):
                    _note(_target_names(_node.target))
                elif isinstance(_node, _ast.AugAssign):
                    _note(_target_names(_node.target))
                elif isinstance(_node, (_ast.With, _ast.AsyncWith)):
                    for _item in _node.items:
                        if _item.optional_vars is not None:
                            _note(_target_names(_item.optional_vars))
                elif isinstance(_node, _ast.ExceptHandler):
                    if _node.name:
                        _note([_node.name])
                elif _TYPEALIAS and isinstance(_node, _TYPEALIAS):
                    _note([_node.name.id])
                elif isinstance(_node, _ast.Match):
                    for _case in _node.cases:
                        for _pat in _ast.walk(_case.pattern):
                            if isinstance(_pat, _ast.MatchAs) and _pat.name:
                                _note([_pat.name])
                            elif isinstance(_pat, _ast.MatchStar) \
                                    and _pat.name:
                                _note([_pat.name])
                            elif isinstance(_pat, _ast.MatchMapping) \
                                    and _pat.rest:
                                _note([_pat.rest])
                _stack.extend(_ast.iter_child_nodes(_node))

        _collect(_tree.body)
        if _star_import:
            _shadowed.update(_seen)
        for _nm in sorted(_shadowed):
            problems.append(
                f"shadowed test {_nm} in {path.name} (non-def binding)")

        def _catches_assertion(_t):
            _names = ("AssertionError", "Exception", "BaseException")
            if isinstance(_t, _ast.Name):
                return _t.id in _names
            if isinstance(_t, _ast.Attribute):
                return _t.attr in _names
            if isinstance(_t, _ast.Tuple):
                return any(_catches_assertion(_e) for _e in _t.elts)
            return False

        def _own_assert(_fn):
            _stack = [(_n, False) for _n in _fn.body]
            while _stack:
                _n, _swallowed = _stack.pop()
                if isinstance(_n, _ast.Assert):
                    if not _swallowed:
                        return True
                    continue
                if isinstance(_n, (_ast.FunctionDef,
                                   _ast.AsyncFunctionDef, _ast.ClassDef,
                                   _ast.Lambda)):
                    continue
                if isinstance(_n, _ast.Try) or (getattr(_ast, "TryStar", None) is not None and isinstance(_n, _ast.TryStar)):
                    _catches = any(
                        _h.type is None or _catches_assertion(_h.type)
                        for _h in _n.handlers)
                    _stack.extend((_c, _swallowed or _catches)
                                  for _c in _n.body)
                    for _h in _n.handlers:
                        _stack.append((_h, _swallowed))
                    _stack.extend((_c, _swallowed) for _c in _n.orelse)
                    _stack.extend((_c, _swallowed) for _c in _n.finalbody)
                    continue
                if isinstance(_n, (_ast.If, _ast.While)) \
                        and isinstance(_n.test, _ast.Constant):
                    _live = _n.orelse if not _n.test.value else _n.body
                    _stack.extend((_c, _swallowed) for _c in _live)
                    continue
                _stack.extend((_c, _swallowed)
                              for _c in _ast.iter_child_nodes(_n))
            return False

        for _name, _defs in _seen.items():
            if len(_defs) > 1:
                problems.append(
                    f"duplicate test def {_name} in {path.name}")
            if not any(_own_assert(_d) for _d in _defs):
                problems.append(f"hollow test {_name} in {path.name} (no assert)")
    return problems


def verify_registry(root):
    """Integrity: spec ids mapped exactly once; shipped/partial tests exist.

    Returns (ok, problems). Used by `wisdom conformance verify` and by the
    meta-tests (via the dicts below) so both check the same registry.
    """
    if not isinstance(root, (str, os.PathLike)):
        return False, [f"root must be a path: {root!r}"]
    root = Path(root)
    problems = []
    try:
        spec = set(spec_ids(root))
    except Exception as err:  # noqa: BLE001 - missing/unreadable spec
        return False, [f"cannot read spec section 15: {err}"]
    mapped = set(SHIPPED) | set(PARTIAL) | set(DEFERRED)
    if mapped != spec:
        if spec - mapped:
            problems.append(f"unmapped C-IDs: {sorted(spec - mapped)}")
        if mapped - spec:
            problems.append(f"unknown C-IDs: {sorted(mapped - spec)}")
    if set(SHIPPED) & set(PARTIAL) or set(SHIPPED) & set(DEFERRED)             or set(PARTIAL) & set(DEFERRED):
        problems.append("C-ID mapped more than once")
    names = test_names(root, problems)
    # Unreadable files already reported once above; per-C-ID "missing"
    # spam for tests they may contain would conflate root cause (R13 F6).
    if any(p.startswith("unreadable test file") for p in problems):
        problems.append(
            f"{len(SHIPPED) + len(PARTIAL)} mapped-test checks suppressed "
            "due to unreadable test file(s)")
    else:
        for cid, test_name in list(SHIPPED.items()) + \
                [(k, v[0]) for k, v in PARTIAL.items()]:
            if test_name not in names:
                problems.append(f"{cid} -> {test_name} missing")
        problems += _mapped_integrity_problems(
            root / "tests",
            set(SHIPPED.values())
            | {v[0] for v in PARTIAL.values()})
    return not problems, problems


def registry_document():
    """Machine-readable registry for third-party implementers.

    `shipped` maps each C-ID to the test asserting it today; an external
    implementer runs their own suite against these ids. `verify` checks
    this repository's registry integrity — it does not execute a
    third-party suite.
    """
    return {
        "shipped": dict(sorted(SHIPPED.items())),
        "partial": {k: {"test": v[0], "owner": v[1]}
                    for k, v in sorted(PARTIAL.items())},
        "deferred": dict(sorted(DEFERRED.items())),
        "classes": dict(CLASSES),
    }


# C-ID -> existing test function that asserts the behaviour today.
SHIPPED = {
    "C-102": "test_chain_detects_tamper",
    "C-104": "test_append_assigns_contiguous_tx_seq",
    "C-105": "test_duplicate_datom_is_noop",
    "C-106": "test_kill9_durability",
    "C-108": "test_datom_id_matches_spec_vector",
    "C-109": "test_missing_provenance_inputs_rejected",
    "C-110": "test_transaction_atomicity",
    "C-201": "test_untrusted_never_promoted",
    "C-202": "test_assistant_needs_corroboration",
    "C-205": "test_unknown_channel_fails_closed",
    "C-202b": "test_independence_same_source_ref_not_corroboration",
    "C-203": "test_correct_retracts_old_and_asserts_new",
    "C-206": "test_conflict_surfaced",
    "C-207": "test_additive_merge_unions_without_conflict",
    "C-207b": "test_additive_merge_refused_for_scalars",
    "C-212": "test_contradiction_demotes_belief",
    "C-209": "test_secret_screening",
    "C-301": "test_schema_fixtures_accept_reject_exactly",
    "C-302": "test_idempotent_replay",
    "C-302b": "test_receipt_survives_restart",
    "C-303": "test_idempotency_mismatch",
    "C-304": "test_checkpoint_trust_ceiling",
    "C-306": "test_recall_read_only",
    "C-307": "test_handoff_six_fields",
    "C-308": "test_handoff_budget_too_small",
    "C-311": "test_forget_idempotent",
    "C-313": "test_every_appendix_b_code_has_exit_and_retriable",
    "C-401": "test_recall_respects_budget",
    "C-402": "test_recall_mandatory_payload",
    "C-403": "test_tier_always_is_wisdom_only",
    "C-407": "test_cursor_resume",
    "C-407b": "test_cursor_tampered",
    "C-605": "test_imported_trust_capped_until_endorsed",
    "C-605b": "test_import_requires_owner",
    "C-605c": "test_endorse_errors",
    "C-703": "test_harness_simulator_fires_boundaries_within_deadline",
    "C-801": "test_c801_reexport_and_parent_tx",
    "C-802": "test_verify_detects_tamper",
    "C-805": "test_imported_trust_capped_until_endorsed",
    "C-905": "test_project_isolation_canary",
}

# Partial coverage: a test exists but does not yet assert the full normative
# procedure. Owners finish them in the named WP.
PARTIAL = {
    "C-103": ("test_fts_rebuild_digest", "WP8"),        # digest = fts_doc rows, not FTS internals
    "C-107": ("test_as_of_tx_sees_retracted_item", "WP4"),  # as_of_tx only, not as_of_valid/(t,s)
    "C-210": ("test_untrusted_renders_quote_only", "WP4"),  # no page nonce yet
    "C-309": ("test_wisdom_requires_owner", "WP2"),     # W1-W7 incomplete
}

# Deferred to owning work packages (docs/24).
DEFERRED = {
    "C-101": "WP1", "C-204": "WP10", "C-208": "WP4", "C-211": "WP4", "C-305": "WP3", "C-309b": "WP2", "C-310": "WP5",
    "C-312": "WP7", "C-314": "WP5", "C-315": "WP3",
    "C-404": "WP4", "C-405": "WP4", "C-406": "WP4", "C-408": "WP4",
    "C-409": "WP4", "C-410": "WP4",
    "C-501": "WP5", "C-502": "WP5", "C-503": "WP5", "C-504": "WP5",
    "C-505": "WP5", "C-506": "WP5", "C-507": "WP5",
    "C-601": "WP6", "C-602": "WP6", "C-603": "WP6", "C-604": "WP6", "C-606": "WP6",
    "C-701": "WP8", "C-702": "WP8", "C-704": "WP7", "C-705": "WP1", "C-706": "WP8",
    "C-803": "WP13", "C-804": "WP1",
    "C-901": "WP8", "C-902": "WP8", "C-903": "WP8", "C-904": "WP8",
}

CLASSES = {"core": "ABCD", "profile": "G", "extended": "EFH", "wire": "I"}
