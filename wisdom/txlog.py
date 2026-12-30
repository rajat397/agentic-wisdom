"""Append-only transaction log over SQLite.

The log is the truth: every row is immutable, transactions are hash-chained,
and derived views can be dropped and rebuilt from here. Sequence order is
``tx_seq`` - never wall-clock time.

``TxLog.append`` is trusted-internal: ops/portability validate envelopes
and datom shapes before calling; direct callers must pass well-formed
datoms (the append gates here are defense-in-depth, not the full
envelope schema).
"""

import hashlib
import json
import re
import sqlite3
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

from .canonical import canonical_bytes, reject_nonfinite_constant, strict_float
from .datom import datom_id
from .errors import IDEMPOTENCY_MISMATCH, INVALID_REQUEST, LEASE_LOST, STORAGE, WisdomError
from .keys import decrypt_value, encrypt_value, load_or_create_master

TX_DOMAIN = b"wisdom-tx-v1\n"
GENESIS = "GENESIS"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tx (
    tx_seq            INTEGER PRIMARY KEY,
    tx_time           TEXT NOT NULL,
    prev_tx           TEXT NOT NULL,
    tx_digest         TEXT NOT NULL UNIQUE,
    envelope          TEXT NOT NULL,
    op                TEXT NOT NULL,
    writer_session_id TEXT NOT NULL,
    lease_token       TEXT,
    idempotency_key   TEXT
);
CREATE TABLE IF NOT EXISTS datom (
    id         TEXT PRIMARY KEY,
    tx_seq     INTEGER NOT NULL REFERENCES tx(tx_seq),
    content    TEXT NOT NULL,
    e          TEXT NOT NULL,
    a          TEXT NOT NULL,
    v_json     TEXT NOT NULL,
    v_hash     TEXT,
    valid_from TEXT,
    valid_to   TEXT,
    op         TEXT NOT NULL CHECK (op IN ('assert','retract','redact')),
    trust      TEXT NOT NULL CHECK (trust IN ('untrusted','assistant','system','user')),
    provenance TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS datom_keys (
    datom_id TEXT PRIMARY KEY,
    wrapped  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS imported_datoms (
    datom_id  TEXT PRIMARY KEY,
    imported_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS leases (
    id            INTEGER PRIMARY KEY CHECK (id = 1),
    lease_id      TEXT NOT NULL,
    holder        TEXT NOT NULL,
    expires_at    TEXT NOT NULL,
    fencing_token INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS tx_datom (
    tx_seq   INTEGER NOT NULL REFERENCES tx(tx_seq),
    datom_id TEXT    NOT NULL REFERENCES datom(id),
    ordinal  INTEGER NOT NULL,
    PRIMARY KEY (tx_seq, datom_id)
);
CREATE TRIGGER IF NOT EXISTS tx_no_update BEFORE UPDATE ON tx
BEGIN SELECT RAISE(ABORT,'append-only'); END;
CREATE TRIGGER IF NOT EXISTS tx_no_delete BEFORE DELETE ON tx
BEGIN SELECT RAISE(ABORT,'append-only'); END;
CREATE TRIGGER IF NOT EXISTS datom_no_update BEFORE UPDATE ON datom
BEGIN SELECT RAISE(ABORT,'append-only'); END;
CREATE TRIGGER IF NOT EXISTS datom_no_delete BEFORE DELETE ON datom
BEGIN SELECT RAISE(ABORT,'append-only'); END;
CREATE TRIGGER IF NOT EXISTS txd_no_update BEFORE UPDATE ON tx_datom
BEGIN SELECT RAISE(ABORT,'append-only'); END;
CREATE TRIGGER IF NOT EXISTS txd_no_delete BEFORE DELETE ON tx_datom
BEGIN SELECT RAISE(ABORT,'append-only'); END;
CREATE TRIGGER IF NOT EXISTS tx_seq_contiguous BEFORE INSERT ON tx
WHEN NEW.tx_seq <> (SELECT COALESCE(MAX(tx_seq),0)+1 FROM tx)
BEGIN SELECT RAISE(ABORT,'tx_seq gap'); END;
CREATE TRIGGER IF NOT EXISTS tx_prev_links BEFORE INSERT ON tx
WHEN NEW.prev_tx <> COALESCE((SELECT tx_digest FROM tx WHERE tx_seq = NEW.tx_seq-1),'GENESIS')
BEGIN SELECT RAISE(ABORT,'prev_tx mismatch'); END;
"""


_VIEW_SCHEMA = """
CREATE TABLE IF NOT EXISTS fts_doc (
    datom_id TEXT PRIMARY KEY REFERENCES datom(id),
    text     TEXT NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(
    text, content='fts_doc', content_rowid='rowid', tokenize='unicode61'
);
CREATE TRIGGER IF NOT EXISTS fts_doc_ai AFTER INSERT ON fts_doc BEGIN
    INSERT INTO fts(rowid, text) VALUES (NEW.rowid, NEW.text);
END;
CREATE TRIGGER IF NOT EXISTS fts_doc_ad AFTER DELETE ON fts_doc BEGIN
    INSERT INTO fts(fts, rowid, text) VALUES ('delete', OLD.rowid, OLD.text);
END;
CREATE TABLE IF NOT EXISTS idempotency (
    key            TEXT NOT NULL,
    op             TEXT NOT NULL,
    payload_digest TEXT NOT NULL,
    response_json  TEXT NOT NULL,
    tx_seq         INTEGER,
    PRIMARY KEY (key, op)
);
CREATE TABLE IF NOT EXISTS delivery_audit (
    id         INTEGER PRIMARY KEY,
    datom_id   TEXT NOT NULL,
    session_id TEXT NOT NULL,
    tier       TEXT NOT NULL,
    tokens     INTEGER NOT NULL,
    tx_head    TEXT NOT NULL,
    delivered_at TEXT NOT NULL,
    exposed    INTEGER NOT NULL DEFAULT 0,
    decision_id TEXT,
    outcome    TEXT,
    page_id    TEXT,
    verdict    TEXT,
    reason_codes TEXT,
    freshness_state TEXT
);
CREATE TABLE IF NOT EXISTS view_head (
    view            TEXT PRIMARY KEY,
    built_from_head TEXT NOT NULL
);
"""


def _parse_ts(value):
    if value is None:
        return None
    if isinstance(value, (bytes, bytearray)):
        try:
            value = bytes(value).decode("utf-8")
        except UnicodeDecodeError:
            return None
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def normalize_now(now):
    """Shared now-param normalization (R32 F1): None passes through,
    datetime/date normalize to ISO strings, strings must parse via
    _parse_ts; anything else is INVALID_REQUEST before any use."""
    if now is None:
        return None
    if isinstance(now, datetime):
        return now.isoformat().replace("+00:00", "Z")
    if isinstance(now, date):
        return now.isoformat()
    if isinstance(now, str) and _parse_ts(now) is not None:
        return now
    raise WisdomError(INVALID_REQUEST, "now must be an ISO timestamp or null")


def _lease_fields(lease):
    """Typed (lease_id, fencing_token) extraction for renew/release (R36 F1):
    mistyped values are INVALID_REQUEST before any bind."""
    if not isinstance(lease, dict) or "lease_id" not in lease \
            or "fencing_token" not in lease:
        raise WisdomError(INVALID_REQUEST,
                          "lease must be an acquire_lease result")
    lid, tok = lease["lease_id"], lease["fencing_token"]
    if not isinstance(lid, str) or not lid:
        raise WisdomError(INVALID_REQUEST,
                          "lease_id must be a non-empty string")
    try:
        lid.encode("utf-8")
    except UnicodeEncodeError as err:
        raise WisdomError(INVALID_REQUEST,
                          "lease_id must be UTF-8 encodable") from err
    if not isinstance(tok, int) or isinstance(tok, bool):
        raise WisdomError(INVALID_REQUEST, "fencing_token must be an integer")
    if tok < -9223372036854775808 or tok > 9223372036854775807:
        raise WisdomError(INVALID_REQUEST, "fencing_token out of range")
    return lid, tok


def _validate_ttl(ttl_seconds):
    import math
    from datetime import timedelta

    if isinstance(ttl_seconds, bool) \
            or not isinstance(ttl_seconds, (int, float)):
        raise WisdomError(INVALID_REQUEST,
                          "ttl_seconds must be a non-negative number")
    try:
        _f = float(ttl_seconds)
        _ok = math.isfinite(_f) and _f >= 0
        if _ok:
            timedelta(seconds=_f)  # representability bound (OverflowError)
    except (OverflowError, ValueError, TypeError) as err:
        raise WisdomError(INVALID_REQUEST,
                          "ttl_seconds must be a non-negative number") from err
    if not _ok:
        raise WisdomError(INVALID_REQUEST,
                          "ttl_seconds must be a non-negative number")


def _expiry_iso(now, ttl_seconds):
    """Lease expiry instant (R38 F1): a timedelta-representable ttl can
    still overflow the calendar (now + 10**12s); that is INVALID_REQUEST,
    never a raw OverflowError, at every acquire/renew site."""
    from datetime import timedelta

    try:
        exp = _parse_ts(now) + timedelta(seconds=ttl_seconds)
    except OverflowError as err:
        raise WisdomError(INVALID_REQUEST,
                          "ttl_seconds expiry out of range") from err
    return exp.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _lease_token_value(lease_token):
    """Shared lease-dict unwrap (R35 F1/R37 F1): dicts must carry a
    non-None int fencing_token; scalars must be None (unleashed) or a
    non-bool int — bool/float/str aliases never earn pin credit."""
    if isinstance(lease_token, dict):
        try:
            tok = lease_token["fencing_token"]
        except (KeyError, TypeError) as err:
            raise WisdomError(
                INVALID_REQUEST,
                "lease_token must carry fencing_token") from err
        if tok is None:
            raise WisdomError(INVALID_REQUEST,
                              "lease_token fencing_token must not be None")
        if isinstance(tok, bool) or not isinstance(tok, int):
            raise WisdomError(INVALID_REQUEST,
                              "lease_token fencing_token must be an integer")
        return tok
    if lease_token is None:
        return None
    if isinstance(lease_token, bool) or not isinstance(lease_token, int):
        raise WisdomError(
            INVALID_REQUEST,
            "lease_token must be an integer fencing token or lease dict")
    return lease_token




_INDEX_SCHEMA = """
CREATE INDEX IF NOT EXISTS idx_datom_ea ON datom(e, a, tx_seq);
CREATE INDEX IF NOT EXISTS idx_datom_a ON datom(a, tx_seq);
CREATE INDEX IF NOT EXISTS idx_datom_op ON datom(op, tx_seq);
CREATE INDEX IF NOT EXISTS idx_datom_vhash ON datom(v_hash);
"""


def _search_text(content):
    """What a datom contributes to the full-text view."""
    value = content.get("v")
    if isinstance(value, str):
        text = value
    else:
        try:
            text = canonical_bytes(value).decode("utf-8")
        except (ValueError, TypeError, OverflowError,
                RecursionError, MemoryError) as err:
            raise WisdomError(
                STORAGE, f"corrupt datom value: {err}") from err
    return f"{content.get('a', '')} {text}"


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _digest_bytes(payload):
    return "sha256:" + hashlib.sha256(TX_DOMAIN + payload).hexdigest()


def tx_digest(envelope):
    return _digest_bytes(canonical_bytes(envelope))


def _decode_text(value, label):
    """BLOB-fetched TEXT decoded strict (R63 F5): surrogate/corrupt bytes
    are STORAGE, never a raw driver decode crash."""
    if isinstance(value, (bytes, bytearray)):
        try:
            return bytes(value).decode("utf-8")
        except UnicodeDecodeError as err:
            raise WisdomError(
                STORAGE, f"corrupt {label}: {err}") from err
    return value


def _assert_no_surrogates(value, label):
    """Lone-surrogate strings in stored values are STORAGE (R58 F2):
    strict JSON parses admit \\ud800 escapes that later canonicalization
    would crash on raw."""
    stack = [value]
    while stack:
        cur = stack.pop()
        if isinstance(cur, str):
            try:
                cur.encode("utf-8")
            except UnicodeEncodeError as err:
                raise WisdomError(
                    STORAGE, f"corrupt {label}: lone surrogate") from err
        elif isinstance(cur, dict):
            stack += list(cur.keys()) + list(cur.values())
        elif isinstance(cur, list):
            stack += cur


class TxLog:
    def __init__(self, project_dir):
        if not isinstance(project_dir, (str, Path)) \
                or not str(project_dir) or "\x00" in str(project_dir):
            raise WisdomError(INVALID_REQUEST,
                              "project_dir must be a non-empty path")
        try:
            str(project_dir).encode("utf-8")
        except UnicodeEncodeError as err:
            raise WisdomError(INVALID_REQUEST,
                              "project_dir must be UTF-8 encodable") from err
        self.project_dir = Path(project_dir)
        self.db_path = self.project_dir / ".wisdom" / "wisdom.db"
        try:
            import stat as _stat_pm

            _pmode = self.db_path.parent.lstat().st_mode
        except FileNotFoundError:
            _pmode = None
        except OSError as err:
            raise WisdomError(
                STORAGE, f"store dir stat failed: {err}") from err
        if _pmode is not None and _stat_pm.S_ISLNK(_pmode):
            # Planted .wisdom link redirects the whole store incl. the
            # master key — refuse at the choke point (R87 F1).
            raise WisdomError(
                STORAGE, "refusing symlinked .wisdom directory")
        if _pmode is not None and not _stat_pm.S_ISDIR(_pmode):
            raise WisdomError(STORAGE, ".wisdom is not a directory")
        _db_ok = True
        try:
            import stat as _stat
            _db_ok = _stat.S_ISREG(self.db_path.stat().st_mode)
        except FileNotFoundError:
            _db_ok = True  # absent/dangling: sqlite creates (R14 db symlinks)
        except OSError as err:
            raise WisdomError(
                STORAGE, f"db stat failed: {err}") from err
        if not _db_ok:
            raise WisdomError(STORAGE, "db path is not a regular file")
        # Sidecar symlinks write WAL frames through the link (R90 F3)
        for _suffix in ("-wal", "-shm", "-journal"):
            _side = Path(str(self.db_path) + _suffix)
            if _side.is_symlink() or (_side.exists()
                                       and not _side.is_file()):
                raise WisdomError(
                    STORAGE, f"refusing non-regular db sidecar {_suffix}")
        try:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self.conn = sqlite3.connect(self.db_path)
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA synchronous=FULL")
            self.conn.execute("PRAGMA busy_timeout=5000")
            self.conn.execute("PRAGMA secure_delete=ON")
        except (OSError, sqlite3.Error) as err:
            raise WisdomError(
                STORAGE, f"cannot open log store: {err}") from err

    def _master_key(self):
        if getattr(self, "_master", None) is None:
            try:
                self._master = load_or_create_master(self.project_dir)
            except ValueError as err:
                raise WisdomError(STORAGE, f"master key unusable: {err}") from err
        return self._master

    def plain_v(self, v, did):
        """Decrypt an encrypted value wrapper; shredded keys yield a marker."""
        if not (isinstance(v, dict) and set(v) == {"enc"}):
            _assert_no_surrogates(v, "datom value")
            return v
        _cache = getattr(self, "_key_cache", None)
        if _cache is None:
            _cache = self._key_cache = {}
        if did in _cache:
            # Cross-instance revalidation (R54 F8): a key destroyed by
            # another instance must not decrypt from this cache.
            _live = self.conn.execute(
                "SELECT CAST(wrapped AS BLOB) FROM datom_keys"
                " WHERE CAST(datom_id AS BLOB) = CAST(? AS BLOB)",
                (did,)).fetchone()
            if _live is None:
                _cache.pop(did, None)
                return {"shredded": True, "original_id": did}
            row = (_decode_text(_live[0], "wrapped key"),)
        else:
            row = self.conn.execute(
                "SELECT CAST(wrapped AS BLOB) FROM datom_keys"
                " WHERE CAST(datom_id AS BLOB) = CAST(? AS BLOB)", (did,)
            ).fetchone()
            if row is not None:
                row = (_decode_text(row[0], "wrapped key"),)
                _cache[did] = row[0]
        if row is None:
            return {"shredded": True, "original_id": did}
        try:
            plain = decrypt_value(self._master_key(), row[0], v["enc"],
                                  context=str(did).encode("utf-8"))
        except Exception as err:
            raise WisdomError(STORAGE,
                            f"datom {did} failed integrity check") from err
        try:
            _parsed = json.loads(plain.decode("utf-8"),
                                 parse_constant=reject_nonfinite_constant,
                                 parse_float=strict_float)
        except Exception as err:
            raise WisdomError(
                STORAGE,
                f"datom {did} plaintext is not valid JSON: {err}") from err
        _assert_no_surrogates(_parsed, "datom plaintext")
        return _parsed

    def plain_content(self, content_text, did, v_json_text=None):
        """Stored datom content with its value decrypted.

        v_json_text (optional): when supplied, the raw content value must
        canonical-equal the parsed v_json wrapper (R67 F5) — shredded rows
        carry the identical wrapper in both columns, so this is safe."""
        try:
            content = json.loads(content_text,
                                 parse_constant=reject_nonfinite_constant,
                                 parse_float=strict_float)
        except Exception as err:
            raise WisdomError(
                STORAGE, f"corrupt datom content: {err}") from err
        if not isinstance(content, dict) \
                or not {"e", "a", "v"} <= set(content) \
                or not isinstance(content.get("e"), str) \
                or not isinstance(content.get("a"), str):
            raise WisdomError(STORAGE,
                              "corrupt datom content: invalid shape")
        _assert_no_surrogates(content, "datom content")
        if v_json_text is not None:
            try:
                _vj = json.loads(v_json_text,
                                 parse_constant=reject_nonfinite_constant,
                                 parse_float=strict_float)
            except Exception as err:
                raise WisdomError(
                    STORAGE, f"corrupt v_json: {err}") from err
            try:
                _same_w = canonical_bytes(_vj) \
                    == canonical_bytes(content.get("v"))
            except (ValueError, TypeError, OverflowError,
                    RecursionError, MemoryError) as err:
                raise WisdomError(
                    STORAGE,
                    f"corrupt datom value: {err}") from err
            if not _same_w:
                raise WisdomError(
                    STORAGE, "content/v_json wrapper mismatch")
        content["v"] = self.plain_v(content.get("v"), did)
        return content

    def destroy_key(self, did):
        """Destroy one value's wrapped key (shred/redact key material)."""
        self.conn.execute(
            "DELETE FROM datom_keys"
            " WHERE CAST(datom_id AS BLOB) = CAST(? AS BLOB)", (did,))
        # NULL-keyed rows are corrupt orphans (legit keys always bind a
        # TEXT datom id); CAST equality never matches NULL (R149 F1).
        self.conn.execute(
            "DELETE FROM datom_keys WHERE typeof(datom_id) = 'null'")
        self.conn.commit()
        if hasattr(self, "_key_cache"):
            self._key_cache.pop(did, None)

    def has_key(self, did):
        return self.conn.execute(
            "SELECT 1 FROM datom_keys"
            " WHERE CAST(datom_id AS BLOB) = CAST(? AS BLOB)", (did,)
        ).fetchone() is not None

    @classmethod
    def open(cls, project_dir):
        log = cls(project_dir)
        try:
            log.db_path.parent.mkdir(parents=True, exist_ok=True)
            log.conn.executescript(_SCHEMA)
            _cols = {r[1] for r in log.conn.execute("PRAGMA table_info(datom)")}
            if "v_hash" not in _cols:
                log.conn.execute("ALTER TABLE datom ADD COLUMN v_hash TEXT")
                log.conn.commit()
            log.conn.executescript(_INDEX_SCHEMA)
            log.conn.executescript(_VIEW_SCHEMA)
            _acols = {r[1] for r in log.conn.execute("PRAGMA table_info(delivery_audit)")}
            for _col, _ddl in (("exposed", "INTEGER NOT NULL DEFAULT 0"),
                               ("decision_id", "TEXT"), ("outcome", "TEXT"),
                               ("page_id", "TEXT"), ("verdict", "TEXT"),
                               ("reason_codes", "TEXT"), ("freshness_state", "TEXT")):
                if _col not in _acols:
                    log.conn.execute(f"ALTER TABLE delivery_audit ADD COLUMN {_col} {_ddl}")
            log.conn.commit()
            if not log.conn.execute("SELECT 1 FROM meta WHERE key='cursor_secret'").fetchone():
                import secrets as _secrets

                log.conn.execute(
                    "INSERT OR IGNORE INTO meta (key, value) VALUES ('cursor_secret', ?)",
                    (_secrets.token_hex(32),),
                )  # concurrent first-open: loser ignores the winner's secret
            _cols = {r[1] for r in log.conn.execute("PRAGMA table_info(datom)")}
            if "v_hash" not in _cols:
                log.conn.execute("ALTER TABLE datom ADD COLUMN v_hash TEXT")
                log.conn.commit()
            _needs_mig = log.get_meta("enc_version") != "1" or log.conn.execute(
                "SELECT 1 FROM datom d JOIN datom_keys k"
                " ON CAST(k.datom_id AS BLOB) = CAST(d.id AS BLOB)"
                " WHERE d.v_hash IS NULL LIMIT 1").fetchone()
            if _needs_mig:
                log._migrate_encrypt()
            if not log.conn.execute("SELECT 1 FROM view_head WHERE view='fts'").fetchone():
                log.rebuild_views()
            log.conn.commit()
            return log
        except WisdomError:
            raise
        except (OSError, sqlite3.Error) as err:
            raise WisdomError(
                STORAGE, f"cannot open log store: {err}") from err

    def close(self):
        self.conn.close()

    def _migrate_encrypt(self):
        """One-time encryption-at-rest migration (WP5b), explicit tx:
        BEGIN IMMEDIATE, rewrite plaintext values, restore the append-only
        trigger, set enc_version, COMMIT; any failure rolls back whole.
        Ids/digests are untouched (they bind plaintext content hashes)."""
        master = self._master_key()
        self.conn.commit()  # flush schema/secret implicit tx before explicit BEGIN
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            self.conn.execute("DROP TRIGGER IF EXISTS datom_no_update")
            for did, ctext, vj in self.conn.execute(
                    "SELECT id, CAST(content AS BLOB), CAST(v_json AS BLOB)"
                    " FROM datom ORDER BY tx_seq").fetchall():
                if not isinstance(did, str):
                    raise WisdomError(
                        STORAGE,
                        "corrupt legacy datom id storage class")
                try:
                    content = json.loads(
                        ctext, parse_constant=reject_nonfinite_constant,
                        parse_float=strict_float)
                except Exception as err:
                    raise WisdomError(
                        STORAGE,
                        f"corrupt legacy content: {err}") from err
                if not isinstance(content, dict):
                    raise WisdomError(
                        STORAGE,
                        "corrupt legacy content: not an object")
                _assert_no_surrogates(content, "legacy content")
                v = content.get("v")
                if isinstance(v, dict) and set(v) == {"enc"}:
                    _krow = self.conn.execute(
                        "SELECT CAST(wrapped AS BLOB) FROM datom_keys"
                        " WHERE CAST(datom_id AS BLOB) = CAST(? AS BLOB)",
                        (did,)).fetchone()
                    if _krow is None:
                        continue  # key destroyed: original hash unrecoverable; stays NULL
                    _pv = self.plain_v(v, did)
                    try:
                        _vh = hashlib.sha256(
                            canonical_bytes(_pv)).hexdigest()
                    except (ValueError, TypeError, OverflowError,
                            RecursionError, MemoryError) as err:
                        raise WisdomError(
                            STORAGE,
                            f"corrupt legacy value: {err}") from err
                    self.conn.execute(
                        "UPDATE datom SET v_hash = ? WHERE id = ?", (_vh, did))
                    continue
                try:
                    _vh = hashlib.sha256(canonical_bytes(v)).hexdigest()
                    wrapper, wrapped = encrypt_value(
                        master, canonical_bytes(v),
                        context=str(did).encode("utf-8"))
                    stored = {**content, "v": {"enc": wrapper}}
                    _stored_t = canonical_bytes(stored).decode("utf-8")
                    _vj_t = canonical_bytes(
                        {"enc": wrapper}).decode("utf-8")
                except (ValueError, TypeError, OverflowError,
                        RecursionError, MemoryError) as err:
                    raise WisdomError(
                        STORAGE,
                        f"corrupt legacy value: {err}") from err
                self.conn.execute(
                    "UPDATE datom SET content = ?, v_json = ?, v_hash = ? WHERE id = ?",
                    (_stored_t, _vj_t, _vh, did))
                self.conn.execute(
                    "INSERT OR REPLACE INTO datom_keys (datom_id, wrapped)"
                    " VALUES (?,?)", (did, wrapped))
            self.conn.execute(
                "CREATE TRIGGER IF NOT EXISTS datom_no_update BEFORE UPDATE ON datom"
                " BEGIN SELECT RAISE(ABORT,'append-only'); END;")
            self.conn.execute(
                "INSERT OR REPLACE INTO meta (key, value)"
                " VALUES ('enc_version', '1')")
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        self.conn.execute("VACUUM")

    def _envelope_obj(self, tx_seq):
        """Parsed tx envelope, digest- and link-verified (R71 F2, R72 F2).

        Cache keyed by the stored digest: a recomputed-digest UPDATE
        misses and re-verifies; an envelope-bytes-only flip with the digest
        column unchanged returns the cached verified parse on a warm
        instance (fail-closed: pre-flip semantics, R72 F3 pin) and
        STORAGEs on a cold one.
        Local linkage: envelope tx_seq/prev_tx match the chain neighbors
        and the prev_tx column; the next envelope (if any) must point back.
        Full-prefix chain verification remains verify_chain/export duty;
        a suffix-cascade rewrite is undetectable internally (recorded).
        """
        _cache = getattr(self, "_env_cache", None)
        if _cache is None:
            _cache = self._env_cache = {}
        _drow = self.conn.execute(
            "SELECT CAST(tx_digest AS BLOB) FROM tx WHERE tx_seq = ?",
            (tx_seq,)).fetchone()
        if _drow is None:
            raise WisdomError(STORAGE, "corrupt tx row missing")
        _digest_now = _decode_text(_drow[0], "tx digest")
        _hit = _cache.get(tx_seq)
        if _hit is not None and _hit[0] == _digest_now:
            return _hit[1]
        row = self.conn.execute(
            "SELECT CAST(envelope AS BLOB), CAST(tx_digest AS BLOB)"
            " FROM tx WHERE tx_seq = ?",
            (tx_seq,)).fetchone()
        if row is None:
            raise WisdomError(STORAGE, "corrupt tx row missing")
        _raw_env = row[0]
        if isinstance(_raw_env, (bytes, bytearray)):
            _raw_bytes = bytes(_raw_env)
        elif isinstance(_raw_env, str):
            try:
                _raw_bytes = _raw_env.encode("utf-8")
            except UnicodeEncodeError as err:
                raise WisdomError(
                    STORAGE, "corrupt tx envelope: unencodable") from err
        else:
            raise WisdomError(STORAGE, "corrupt tx envelope: bad type")
        _digest_col = _decode_text(row[1], "tx digest")
        if _digest_bytes(_raw_bytes) != _digest_col:
            raise WisdomError(
                STORAGE, "tx envelope digest mismatch")
        _env_text = _decode_text(row[0], "tx envelope")
        try:
            _env = json.loads(_env_text,
                              parse_constant=reject_nonfinite_constant,
                              parse_float=strict_float)
        except Exception as err:
            raise WisdomError(
                STORAGE, f"corrupt tx envelope: {err}") from err
        if not isinstance(_env, dict):
            raise WisdomError(STORAGE,
                              "corrupt tx envelope: not an object")
        _assert_no_surrogates(_env, "tx envelope")
        _es = _env.get("tx_seq")
        if type(_es) is not int or _es != tx_seq:
            raise WisdomError(
                STORAGE, "tx envelope tx_seq mismatch")
        _eprev = _env.get("prev_tx")
        if not isinstance(_eprev, str) or not _eprev:
            raise WisdomError(
                STORAGE, "tx envelope prev_tx malformed")
        if tx_seq == 1:
            _expected_prev = GENESIS
        else:
            _prow = self.conn.execute(
                "SELECT CAST(tx_digest AS BLOB) FROM tx WHERE tx_seq = ?",
                (tx_seq - 1,)).fetchone()
            if _prow is None:
                raise WisdomError(STORAGE, "corrupt tx row missing")
            _expected_prev = _decode_text(_prow[0], "tx digest")
        if _eprev != _expected_prev:
            raise WisdomError(STORAGE, "tx envelope prev_tx mismatch")
        _crow = self.conn.execute(
            "SELECT CAST(prev_tx AS BLOB) FROM tx WHERE tx_seq = ?",
            (tx_seq,)).fetchone()
        if _crow is None:
            raise WisdomError(STORAGE, "corrupt tx row missing")
        if _decode_text(_crow[0], "tx prev_tx") != _eprev:
            raise WisdomError(
                STORAGE, "tx prev_tx column/envelope mismatch")
        _frow = self.conn.execute(
            "SELECT CAST(envelope AS BLOB) FROM tx WHERE tx_seq = ?",
            (tx_seq + 1,)).fetchone()
        if _frow is not None:
            try:
                _fenv = json.loads(
                    _decode_text(_frow[0], "tx envelope"),
                    parse_constant=reject_nonfinite_constant,
                    parse_float=strict_float)
            except Exception as err:
                raise WisdomError(
                    STORAGE, f"corrupt next tx envelope: {err}") from err
            if not isinstance(_fenv, dict) \
                    or _fenv.get("prev_tx") != _digest_col:
                raise WisdomError(
                    STORAGE, "next tx envelope prev_tx mismatch")
        _cache[tx_seq] = (_digest_col, _env)
        return _env

    def _envelope_tx_time(self, tx_seq):
        """Column tx_time cross-checked against the envelope's tx_time
        (R68 F5, tightened R70 F10): STORAGE unless BOTH sides are
        unparseable (pre-gate legacy rows wrote the same string to both).
        A parseable envelope with garbage/mismatched column is tampering."""
        row = self.conn.execute(
            "SELECT CAST(tx_time AS BLOB) FROM tx WHERE tx_seq = ?",
            (tx_seq,)).fetchone()
        if row is None:
            raise WisdomError(STORAGE, "corrupt tx row missing")
        _col = _decode_text(row[0], "tx_time")
        _env = self._envelope_obj(tx_seq)
        _env_time = _env.get("tx_time")
        if not isinstance(_env_time, str):
            raise WisdomError(
                STORAGE, "corrupt tx envelope: tx_time not a string")
        _col_dt = _parse_ts(_col)
        _env_dt = _parse_ts(_env_time)
        if _col_dt is None and _env_dt is None:
            return _col
        if _col_dt is None or _env_dt is None or _col_dt != _env_dt:
            raise WisdomError(
                STORAGE, "tx_time column/envelope mismatch")
        return _col

    def _envelope_datoms(self, tx_seq):
        """Digest-bound datom membership list from the tx envelope."""
        _env = self._envelope_obj(tx_seq)
        _members = _env.get("datoms")
        if not isinstance(_members, list) \
                or not all(isinstance(m, str) for m in _members):
            raise WisdomError(
                STORAGE, "corrupt tx envelope: datoms not a string list")
        return _members

    def _stored_checkable(self, did, v_json_text):
        """True unless the stored value is an enc wrapper whose DEK was
        destroyed (shredded): plaintext is unrecoverable, so datom_id
        recomputation is impossible. Keyed on stored state, never on
        decrypted plaintext shape (R70 F1)."""
        try:
            _parsed = json.loads(
                _decode_text(v_json_text, "stored value"),
                parse_constant=reject_nonfinite_constant,
                parse_float=strict_float)
        except Exception:
            return True  # corruption is raised by plain_content parity
        if isinstance(_parsed, dict) and set(_parsed) == {"enc"}:
            _row = self.conn.execute(
                "SELECT CAST(wrapped AS BLOB) FROM datom_keys"
                " WHERE CAST(datom_id AS BLOB) = CAST(? AS BLOB)",
                (did,)).fetchone()
            return _row is not None
        return True

    def verify_datom_identity(self, did, content, v_json_text,
                              ops=("assert",), tx_seq=None):
        """Row integrity: envelope membership (always) + datom_id
        recomputation for checkable rows of the given ops (R70).

        tx_seq may be supplied by callers that already fetched the row
        (avoids a per-row lookup on bulk paths)."""
        if tx_seq is None:
            _row = self.conn.execute(
                "SELECT tx_seq FROM datom WHERE id = ?", (did,)).fetchone()
            if _row is None:
                raise WisdomError(STORAGE, "corrupt datom row missing")
            tx_seq = _row[0]
        if did not in self._envelope_datoms(tx_seq):
            raise WisdomError(
                STORAGE, "datom not in tx envelope datoms")
        if not isinstance(content, dict) or content.get("op") not in ops:
            return
        if not self._stored_checkable(did, v_json_text):
            return
        if datom_id(content) != did:
            raise WisdomError(STORAGE, "datom id/content mismatch")

    def _lease_row(self):
        row = self.conn.execute(
            "SELECT CAST(lease_id AS BLOB), CAST(holder AS BLOB),"
            " CAST(expires_at AS BLOB), fencing_token"
            " FROM leases WHERE id = 1").fetchone()
        if row is None:
            return None
        _lid = _decode_text(row[0], "lease_id")
        _holder = _decode_text(row[1], "lease holder")
        _exp = _decode_text(row[2], "lease expiry")
        if _parse_ts(_exp) is None:
            raise WisdomError(STORAGE, "corrupt lease expiry")
        if isinstance(row[3], bool) or not isinstance(row[3], int):
            raise WisdomError(STORAGE, "corrupt lease fencing token")
        return (_lid, _holder, _exp, row[3])

    def acquire_lease(self, holder, ttl_seconds=30, lease=None):
        """Take the singleton writer lease (12.3). Token increases
        monotonically per acquisition. A live lease is only re-acquired by
        presenting the current lease dict (treated as renewal, same token);
        any other acquisition while live raises LEASE_LOST. Expiry is
        store-side wall clock, never caller-supplied envelope time."""
        if not isinstance(holder, str) or not holder:
            raise WisdomError(INVALID_REQUEST,
                              "holder must be a non-empty string")
        try:
            holder.encode("utf-8")
        except UnicodeEncodeError as err:
            raise WisdomError(INVALID_REQUEST,
                              "holder must be UTF-8 encodable") from err
        _validate_ttl(ttl_seconds)
        if lease is not None and not isinstance(lease, dict):
            raise WisdomError(INVALID_REQUEST,
                              "lease must be an acquire_lease result")
        from datetime import timedelta
        now = utc_now()
        self.conn.commit()
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            row = self._lease_row()
            _live = row and _parse_ts(row[2]) and _parse_ts(row[2]) > _parse_ts(now)
            if _live:
                _presented = (isinstance(lease, dict)
                              and lease.get("lease_id") == row[0]
                              and isinstance(lease.get("fencing_token"), int)
                              and not isinstance(lease.get("fencing_token"), bool)
                              and lease.get("fencing_token") == row[3])
                if not _presented:
                    raise WisdomError(LEASE_LOST,
                                      f"lease held by {row[1]} until {row[2]}")
                expires_at = _expiry_iso(now, ttl_seconds)
                self.conn.execute(
                    "UPDATE leases SET expires_at = ? WHERE id = 1", (expires_at,))
                self.conn.commit()
                return {"lease_id": row[0], "holder": row[1],
                        "expires_at": expires_at, "fencing_token": row[3]}
            try:
                _hw = int(self.get_meta("lease_token_highwater", "0") or 0)
            except (TypeError, ValueError) as err:
                raise WisdomError(
                    STORAGE,
                    f"corrupt lease highwater: {err}") from err
            token = max(_hw, row[3] if row else 0) + 1
            if token > 9223372036854775807:
                raise WisdomError(
                    STORAGE, "corrupt lease highwater: token overflow")
            expires_at = _expiry_iso(now, ttl_seconds)
            lease_id = uuid.uuid4().hex
            self.conn.execute(
                "INSERT OR REPLACE INTO leases (id, lease_id, holder, expires_at,"
                " fencing_token) VALUES (1, ?, ?, ?, ?)",
                (lease_id, holder, expires_at, token))
            self.conn.execute(
                "INSERT OR REPLACE INTO meta (key, value)"
                " VALUES ('lease_token_highwater', ?)", (str(token),))
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        return {"lease_id": lease_id, "holder": holder,
                "expires_at": expires_at, "fencing_token": token}

    def renew_lease(self, lease, ttl_seconds=30):
        """Extend a held lease; stale/expired leases raise LEASE_LOST."""
        from datetime import timedelta
        now = utc_now()
        _validate_ttl(ttl_seconds)
        lid, tok = _lease_fields(lease)
        self.conn.commit()
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            row = self._lease_row()
            if (not row or row[0] != lid or row[3] != tok
                    or not (_parse_ts(row[2]) and _parse_ts(row[2]) > _parse_ts(now))):
                raise WisdomError(LEASE_LOST, "lease no longer held")
            expires_at = _expiry_iso(now, ttl_seconds)
            self.conn.execute(
                "UPDATE leases SET expires_at = ? WHERE id = 1", (expires_at,))
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        return {"lease_id": lid, "holder": row[1],
                "expires_at": expires_at, "fencing_token": tok}

    def release_lease(self, lease):
        _lid, _tok = _lease_fields(lease)
        cur = self.conn.execute(
            "DELETE FROM leases WHERE id = 1 AND lease_id = ?"
            " AND fencing_token = ?",
            (_lid, _tok))
        self.conn.commit()
        return cur.rowcount == 1

    def head(self):
        row = self.conn.execute(
            "SELECT CAST(tx_digest AS BLOB) FROM tx"
            " ORDER BY tx_seq DESC LIMIT 1"
        ).fetchone()
        if not row:
            return GENESIS
        _dig = row[0]
        if isinstance(_dig, (bytes, bytearray)):
            try:
                _dig = bytes(_dig).decode("utf-8")
            except UnicodeDecodeError as err:
                raise WisdomError(
                    STORAGE,
                    f"corrupt tx digest: {err}") from err
        if not isinstance(_dig, str):
            raise WisdomError(STORAGE, "corrupt tx digest: not a string")
        return _dig

    def append(self, *, op, writer_session_id, datoms, now=None, lease_token=None,
               idempotency_key=None, parent_tx=None, mark_imported=False,
               destroy_keys=()):
        """Append one transaction atomically and durably; return its receipt."""
        tx_time = normalize_now(now) or utc_now()
        if not isinstance(datoms, list) or not all(
                isinstance(d, dict) for d in datoms):
            raise WisdomError(INVALID_REQUEST,
                              "datoms must be a list of objects")
        if not isinstance(op, str) or not op:
            raise WisdomError(INVALID_REQUEST,
                              "op must be a non-empty string")
        if not isinstance(writer_session_id, str) or not writer_session_id:
            raise WisdomError(INVALID_REQUEST,
                              "writer_session_id must be a non-empty string")
        for _label, _s in (("op", op),
                           ("writer_session_id", writer_session_id),
                           ("idempotency_key", idempotency_key)):
            if _s is None:
                continue
            if not isinstance(_s, str):
                raise WisdomError(INVALID_REQUEST,
                                  f"{_label} must be a string")
            try:
                _s.encode("utf-8")
            except UnicodeEncodeError as err:
                raise WisdomError(
                    INVALID_REQUEST,
                    f"{_label} must be UTF-8 encodable") from err
        if parent_tx is not None:
            if not isinstance(parent_tx, dict) \
                    or not all(isinstance(k, str) for k in parent_tx):
                raise WisdomError(
                    INVALID_REQUEST,
                    "parent_tx must be an object with string keys")
            try:
                canonical_bytes(parent_tx)
            except (ValueError, TypeError, OverflowError,
                    RecursionError, MemoryError) as err:
                raise WisdomError(
                    INVALID_REQUEST,
                    "parent_tx is not canonicalizable") from err
        if not isinstance(destroy_keys, (list, tuple)) or not all(
                isinstance(k, str) for k in destroy_keys):
            raise WisdomError(INVALID_REQUEST,
                              "destroy_keys must be a list of strings")
        for _k in destroy_keys:
            try:
                _k.encode("utf-8")
            except UnicodeEncodeError as err:
                raise WisdomError(
                    INVALID_REQUEST,
                    "destroy_keys must be UTF-8 encodable") from err
        for _d in datoms:
            if not all(k in _d for k in ("e", "a", "v")):
                raise WisdomError(INVALID_REQUEST, "datom needs e, a, v")
            for _k in ("e", "a"):
                if not isinstance(_d[_k], str) or not _d[_k]:
                    raise WisdomError(
                        INVALID_REQUEST,
                        f"datom {_k} must be a non-empty string")
            if not all(k in _d for k in ("op", "trust", "provenance")):
                raise WisdomError(
                    INVALID_REQUEST, "datom needs op, trust, provenance")
            if _d["op"] not in ("assert", "retract", "redact"):
                raise WisdomError(INVALID_REQUEST, "unknown datom op")
            if _d["trust"] not in ("untrusted", "assistant", "system", "user"):
                raise WisdomError(INVALID_REQUEST, "unknown trust class")
            if not isinstance(_d["provenance"], dict):
                raise WisdomError(
                    INVALID_REQUEST,
                    "datom provenance must be an object")
            if _d["op"] == "assert" and _d["a"] == "wisdom.supersedes" \
                    and (not isinstance(_d["v"], list)
                         or not all(isinstance(x, str) for x in _d["v"])):
                raise WisdomError(
                    INVALID_REQUEST,
                    "wisdom.supersedes value must be a list of datom ids")
            if _d["op"] == "retract":
                if not isinstance(_d.get("v"), str) or not _d["v"]:
                    raise WisdomError(
                        INVALID_REQUEST,
                        "retract target must be a non-empty string")
            elif _d["op"] == "redact":
                _v = _d.get("v")
                if not isinstance(_v, dict) \
                        or not isinstance(_v.get("original_id"), str) \
                        or not _v.get("original_id"):
                    raise WisdomError(
                        INVALID_REQUEST,
                        "redact v must carry a string original_id")
                _refs = _v.get("blob_refs")
                if "blob_refs" in _v and (not isinstance(_refs, list)
                        or not all(isinstance(r, str) for r in _refs)):
                    raise WisdomError(
                        INVALID_REQUEST,
                        "redact blob_refs must be a list of strings")
                if "blob_refs" in _v and not all(
                        re.fullmatch(r"[0-9a-f]{64}", r)
                        or re.fullmatch(
                            r"blob:sha256:[0-9a-f]{64}", r) for r in _refs):
                    raise WisdomError(
                        INVALID_REQUEST,
                        "redact blob_refs entries must be sha256 hex "
                        "or blob:sha256 refs")
            for _k in ("valid_from", "valid_to"):
                if _k in _d and _d[_k] is not None \
                        and not isinstance(_d[_k], str):
                    raise WisdomError(
                        INVALID_REQUEST,
                        f"datom {_k} must be a string or null")
            try:
                canonical_bytes(_d)
            except (ValueError, TypeError, OverflowError,
                    RecursionError, MemoryError) as err:
                raise WisdomError(
                    INVALID_REQUEST,
                    "datom is not canonicalizable") from err
        lease_token = _lease_token_value(lease_token)
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            ids = [datom_id(d) for d in datoms]
            _seen_ids = set()
            _uniq = []
            for _d, _did in zip(datoms, ids):
                if _did not in _seen_ids:
                    _seen_ids.add(_did)
                    _uniq.append(_d)
            datoms = _uniq
            ids = [datom_id(d) for d in datoms]
            request_digest = hashlib.sha256(
                b"wisdom-idem-v1\n" + canonical_bytes({"op": op, "datoms": ids})
            ).hexdigest()
            if idempotency_key:
                row = self.conn.execute(
                    "SELECT CAST(payload_digest AS BLOB),"
                    " CAST(response_json AS BLOB) FROM idempotency"
                    " WHERE CAST(key AS BLOB) = CAST(? AS BLOB)"
                    " AND CAST(op AS BLOB) = CAST(? AS BLOB)",
                    (idempotency_key, op),
                ).fetchone()
                if row is not None:
                    try:
                        row = tuple(
                            bytes(_c).decode("utf-8")
                            if isinstance(_c, (bytes, bytearray)) else _c
                            for _c in row)
                    except UnicodeDecodeError as err:
                        raise WisdomError(
                            STORAGE,
                            f"corrupt idempotency row: {err}") from err
                if row:
                    if row[0] != request_digest:
                        raise WisdomError(
                            IDEMPOTENCY_MISMATCH,
                            "the same key was reused with a different payload",
                        )
                    try:
                        _stored = json.loads(
                            row[1],
                            parse_constant=reject_nonfinite_constant,
                            parse_float=strict_float)
                    except Exception as err:
                        raise WisdomError(
                            STORAGE,
                            f"corrupt idempotency response: {err}") from err
                    if not isinstance(_stored, dict) \
                            or set(_stored) != {"tx_seq", "tx_digest",
                                                "datom_ids"} \
                            or not isinstance(_stored.get("tx_seq"), int) \
                            or isinstance(_stored.get("tx_seq"), bool) \
                            or _stored.get("tx_seq", 0) < 1 \
                            or _stored.get("tx_seq", 0) > 9223372036854775807 \
                            or not isinstance(_stored.get("tx_digest"), str) \
                            or not re.fullmatch(
                                r"sha256:[0-9a-f]{64}",
                                _stored.get("tx_digest", "")) \
                            or not isinstance(_stored.get("datom_ids"), list) \
                            or not all(isinstance(x, str) and x
                                       for x in _stored.get("datom_ids", [])):
                        raise WisdomError(
                            STORAGE,
                            "corrupt idempotency response: invalid shape")
                    for _x in _stored.get("datom_ids", []):
                        try:
                            _x.encode("utf-8")
                        except UnicodeEncodeError as err:
                            raise WisdomError(
                                STORAGE,
                                "corrupt idempotency response: "
                                "datom id malformed") from err
                    _txrow = self.conn.execute(
                        "SELECT CAST(tx_digest AS BLOB),"
                        " CAST(envelope AS BLOB) FROM tx"
                        " WHERE tx_seq = ?",
                        (_stored["tx_seq"],)).fetchone()
                    if _txrow is not None:
                        try:
                            _txrow = tuple(
                                bytes(_c).decode("utf-8")
                                if isinstance(_c, (bytes, bytearray)) else _c
                                for _c in _txrow)
                        except UnicodeDecodeError as err:
                            raise WisdomError(
                                STORAGE,
                                f"corrupt tx row: {err}") from err
                    if _txrow is None \
                            or _txrow[0] != _stored["tx_digest"]:
                        raise WisdomError(
                            STORAGE,
                            "corrupt idempotency response: "
                            "tx binding mismatch")
                    try:
                        _env = json.loads(
                            _txrow[1],
                            parse_constant=reject_nonfinite_constant,
                            parse_float=strict_float)
                    except Exception as err:
                        raise WisdomError(
                            STORAGE,
                            f"corrupt tx envelope: {err}") from err
                    if not isinstance(_env, dict) \
                            or _env.get("datoms") != _stored["datom_ids"]:
                        raise WisdomError(
                            STORAGE,
                            "corrupt idempotency response: "
                            "datom_ids mismatch")
                    try:
                        _recomputed = tx_digest(_env)
                    except (ValueError, TypeError, OverflowError,
                            RecursionError, MemoryError) as err:
                        raise WisdomError(
                            STORAGE,
                            f"corrupt tx envelope: {err}") from err
                    if _recomputed != _txrow[0]:
                        raise WisdomError(
                            STORAGE,
                            "corrupt idempotency response: "
                            "digest mismatch")
                    # Linkage (R73 F3): parent/forward chain must verify
                    _env_v = self._envelope_obj(_stored["tx_seq"])
                    if _env_v.get("datoms") != _stored["datom_ids"]:
                        raise WisdomError(
                            STORAGE,
                            "corrupt idempotency response: "
                            "datom_ids mismatch")
                    self.conn.rollback()
                    return _stored
            # A datom id already in the log makes the append a no-op: identity is
            # content-addressed, so there is nothing new to record.
            # Rowid-table TEXT PKs admit NULL ids (no NOT NULL historically);
            # a NULL-id row is invisible to the CAST-equality probe below,
            # so probe for the class explicitly (R148 F2).
            if self.conn.execute(
                    "SELECT 1 FROM datom WHERE id IS NULL"
                    " LIMIT 1").fetchone():
                raise WisdomError(
                    STORAGE, "corrupt datom id storage class")
            existing = {}
            for did in ids:
                row = self.conn.execute(
                    "SELECT typeof(id), tx_seq FROM datom"
                    " WHERE CAST(id AS BLOB) = CAST(? AS BLOB)", (did,)
                ).fetchone()
                if row:
                    if row[0] != "text":
                        raise WisdomError(
                            STORAGE,
                            "corrupt datom id storage class")
                    existing[did] = row[1]
            if ids and len(existing) == len(ids):
                first = existing[ids[0]]
                _drow = self.conn.execute(
                    "SELECT CAST(tx_digest AS BLOB) FROM tx"
                    " WHERE tx_seq = ?", (first,)
                ).fetchone()
                if _drow is None:
                    raise WisdomError(
                        STORAGE,
                        "corrupt tx digest: missing tx row")
                digest = _drow[0]
                if isinstance(digest, (bytes, bytearray)):
                    try:
                        digest = bytes(digest).decode("utf-8")
                    except UnicodeDecodeError as err:
                        raise WisdomError(
                            STORAGE,
                            f"corrupt tx digest: {err}") from err
                if not isinstance(digest, str):
                    raise WisdomError(
                        STORAGE, "corrupt tx digest: not a string")
                self.conn.rollback()
                return {"tx_seq": first, "tx_digest": digest, "datom_ids": [],
                        "noop": True}
            if existing:
                pairs = [(d, did) for d, did in zip(datoms, ids) if did not in existing]
                datoms = [d for d, _ in pairs]
                ids = [did for _, did in pairs]
            # Fencing after dedupe: a replayed/no-op write mutates nothing,
            # so it returns its receipt even under a superseded token.
            if lease_token is not None:
                _lrow = self._lease_row()
                _exp = _parse_ts(_lrow[2]) if _lrow else None
                if (not _lrow or _lrow[3] != lease_token or _exp is None
                        or _exp <= _parse_ts(utc_now())):
                    raise WisdomError(LEASE_LOST,
                                      "stale or expired lease token")
            (last,) = self.conn.execute(
                "SELECT COALESCE(MAX(tx_seq),0) FROM tx"
            ).fetchone()
            tx_seq = last + 1
            envelope = {
                "schema_version": "1",
                "tx_seq": tx_seq,
                "tx_time": tx_time,
                "prev_tx": self.head(),
                "op": op,
                "writer": {"session_id": writer_session_id, "lease_token": lease_token},
                "idempotency_key": idempotency_key,
                "datoms": ids,
            }
            if parent_tx is not None:
                envelope["parent_tx"] = parent_tx
            digest = tx_digest(envelope)
            self.conn.execute(
                "INSERT INTO tx (tx_seq, tx_time, prev_tx, tx_digest, envelope, op,"
                " writer_session_id, lease_token, idempotency_key)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (tx_seq, tx_time, envelope["prev_tx"], digest,
                 canonical_bytes(envelope).decode("utf-8"), op,
                 writer_session_id, lease_token, idempotency_key),
            )
            for ordinal, (d, did) in enumerate(zip(datoms, ids)):
                content = {k: v for k, v in d.items() if k not in ("id", "tx_seq", "tx_time")}
                _wrapper, _wrapped = encrypt_value(
                    self._master_key(), canonical_bytes(content.get("v")),
                    context=str(did).encode("utf-8"))
                _stored = {**content, "v": {"enc": _wrapper}}
                self.conn.execute(
                    "INSERT INTO datom (id, tx_seq, content, e, a, v_json, v_hash,"
                    " valid_from, valid_to, op, trust, provenance)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (did, tx_seq, canonical_bytes(_stored).decode("utf-8"),
                     d["e"], d["a"], canonical_bytes({"enc": _wrapper}).decode("utf-8"),
                     hashlib.sha256(canonical_bytes(content.get("v"))).hexdigest(),
                     d.get("valid_from"), d.get("valid_to"), d["op"], d["trust"],
                     canonical_bytes(d["provenance"]).decode("utf-8")),
                )
                self.conn.execute(
                    "INSERT OR REPLACE INTO datom_keys (datom_id, wrapped)"
                    " VALUES (?,?)", (did, _wrapped))
                self.conn.execute(
                    "INSERT INTO tx_datom (tx_seq, datom_id, ordinal) VALUES (?,?,?)",
                    (tx_seq, did, ordinal),
                )
                if d["op"] == "assert":
                    self.conn.execute(
                        "INSERT INTO fts_doc (datom_id, text) VALUES (?,?)",
                        (did, _search_text(content)),
                    )
                elif d["op"] in ("redact", "retract"):
                    _v = d.get("v")
                    target = _v.get("original_id") if isinstance(_v, dict) else _v
                    if target:
                        # Erasure purges the derived view in the same tx; the
                        # tombstone keeps the log verifiable.
                        self.conn.execute("DELETE FROM fts_doc WHERE CAST(datom_id AS BLOB) = CAST(? AS BLOB)", (target,))
            if destroy_keys:
                self.conn.execute(
                    "DELETE FROM datom_keys WHERE typeof(datom_id) = 'null'")
            for _dk in destroy_keys:
                # Key destruction rides the tombstone transaction: crash
                # before commit rolls both back (WP5b review F4).
                self.conn.execute(
                    "DELETE FROM datom_keys"
                    " WHERE CAST(datom_id AS BLOB) = CAST(? AS BLOB)",
                    (_dk,))
                if hasattr(self, "_key_cache"):
                    self._key_cache.pop(_dk, None)
            self.conn.execute(
                "INSERT OR REPLACE INTO view_head (view, built_from_head) VALUES ('fts', ?)",
                (digest,),
            )
            receipt = {"tx_seq": tx_seq, "tx_digest": digest, "datom_ids": ids}
            if mark_imported:
                # Same transaction as the append: a crash cannot leave a datom
                # present but unmarked (which would silently uncap it).
                for did in ids:
                    self.conn.execute(
                        "INSERT OR IGNORE INTO imported_datoms (datom_id, imported_at)"
                        " VALUES (?,?)", (did, tx_time),
                    )
            if idempotency_key:
                self.conn.execute(
                    "INSERT INTO idempotency (key, op, payload_digest, response_json, tx_seq)"
                    " VALUES (?,?,?,?,?)",
                    (idempotency_key, op, request_digest,
                     canonical_bytes(receipt).decode("utf-8"), tx_seq),
                )
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        return receipt

    def view_digest(self):
        """Stable digest of the derived FTS view's logical content."""
        h = hashlib.sha256()
        for did, text in self.conn.execute(
            "SELECT CAST(datom_id AS BLOB), CAST(text AS BLOB)"
            " FROM fts_doc ORDER BY CAST(datom_id AS BLOB)"
        ):
            h.update(f"{_decode_text(did, 'fts datom_id')}"
                     f"\t{_decode_text(text, 'fts text')}\n".encode("utf-8"))
        return "sha256:" + h.hexdigest()

    def rebuild_views(self, lease_token=None):
        """Rebuild every derived view from the log alone, atomically.

        With a lease_token, fencing is checked at entry and rechecked
        inside the write transaction before commit (12.3)."""
        _tok = None
        if lease_token is not None:
            _tok = _lease_token_value(lease_token)

            def _check_lease():
                _lrow = self._lease_row()
                _exp = _parse_ts(_lrow[2]) if _lrow else None
                if (not _lrow or _lrow[3] != _tok or _exp is None
                        or _exp <= _parse_ts(utc_now())):
                    raise WisdomError(LEASE_LOST, "stale or expired lease token")

            _check_lease()
        self.conn.executescript(_VIEW_SCHEMA)
        self.conn.commit()
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            if lease_token is not None:
                _check_lease()
            _dead = set()
            for _did2, _vtext, _op2, _cbody in self.conn.execute(
                    "SELECT id, CAST(v_json AS BLOB), op,"
                    " CAST(content AS BLOB) FROM datom "
                    "WHERE op IN ('retract','redact')"):
                try:
                    _rcont = self.plain_content(_cbody, _did2, _vtext)
                    self.verify_datom_identity(
                        _did2, _rcont, _vtext, ops=("retract", "redact"))
                    if _rcont.get("op") != _decode_text(_op2, "op"):
                        raise WisdomError(
                            STORAGE,
                            "tombstone column/content op mismatch"
                            " in rebuild")
                    _v = _rcont.get("v")
                except WisdomError:
                    raise
                except Exception as err:
                    raise WisdomError(
                        STORAGE, f"corrupt tombstone in rebuild: {err}") from err
                if _op2 == "retract":
                    if not isinstance(_v, str) or not _v:
                        raise WisdomError(
                            STORAGE,
                            "corrupt tombstone in rebuild: "
                            "retract target malformed")
                    _dead.add(_v)
                else:
                    if not isinstance(_v, dict):
                        raise WisdomError(
                            STORAGE,
                            "corrupt tombstone in rebuild: "
                            "redact shape malformed")
                    _oid = _v.get("original_id")
                    if not isinstance(_oid, str) or not _oid:
                        raise WisdomError(
                            STORAGE,
                            "corrupt tombstone in rebuild: "
                            "original_id malformed")
                    _dead.add(_oid)
            self.conn.execute("DELETE FROM fts_doc")
            rows = self.conn.execute(
                "SELECT id, CAST(content AS BLOB), CAST(v_json AS BLOB) FROM datom WHERE op='assert' ORDER BY id"
            ).fetchall()
            for did, content_text, _rvj in rows:
                _rcont = self.plain_content(content_text, did, _rvj)
                self.verify_datom_identity(did, _rcont, _rvj)
                if _rcont.get("op") != "assert":
                    raise WisdomError(
                        STORAGE,
                        "assert column/content op mismatch in rebuild")
                if did in _dead:
                    continue  # verified above; purged views never
                    # resurrect erased payloads (11.3, R72 F8)
                self.conn.execute(
                    "INSERT INTO fts_doc (datom_id, text) VALUES (?,?)",
                    (did, _search_text(_rcont)),
                )
            self.conn.execute(
                "INSERT OR REPLACE INTO view_head (view, built_from_head) VALUES ('fts', ?)",
                (self.head(),),
            )
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    def verify_chain(self):
        """Return the first bad tx_seq, or None when the chain verifies."""
        prev = GENESIS
        expected_seq = 1
        _rows = iter(self.conn.execute(
            "SELECT tx_seq, CAST(prev_tx AS BLOB), CAST(tx_digest AS BLOB),"
            " CAST(envelope AS BLOB) FROM tx ORDER BY tx_seq"))
        while True:
            try:
                tx_seq, prev_tx, digest, envelope = next(_rows)
            except StopIteration:
                break
            except sqlite3.Error:
                return expected_seq
            if isinstance(prev_tx, (bytes, bytearray)):
                try:
                    prev_tx = bytes(prev_tx).decode("utf-8")
                except UnicodeDecodeError:
                    return tx_seq
            if isinstance(digest, (bytes, bytearray)):
                try:
                    digest = bytes(digest).decode("utf-8")
                except UnicodeDecodeError:
                    return tx_seq
            if tx_seq != expected_seq or prev_tx != prev:
                return tx_seq
            # Hash the stored bytes exactly: a non-canonical edit must not be
            # normalized away by re-encoding.
            if not isinstance(digest, str):
                return tx_seq
            if isinstance(envelope, (bytes, bytearray)):
                _enc = bytes(envelope)
            elif isinstance(envelope, str):
                try:
                    _enc = envelope.encode("utf-8")
                except UnicodeEncodeError:
                    return tx_seq
            else:
                return tx_seq
            if _digest_bytes(_enc) != digest:
                return tx_seq
            prev, expected_seq = digest, expected_seq + 1
        return None


    def set_meta(self, key, value):
        self.conn.execute(
            "INSERT INTO meta (key, value) VALUES (?,?)"
            " ON CONFLICT(key) DO NOTHING", (key, value),
        )
        self.conn.commit()

    def get_meta(self, key, default=None):
        row = self.conn.execute("SELECT CAST(value AS BLOB) FROM meta WHERE key = ?", (key,)).fetchone()
        return _decode_text(row[0], "meta value") if row else default
