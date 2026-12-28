"""Per-value encryption at rest (WP5b).

Threat model (local-first slice): offline inspection of the SQLite file and
key-destruction erasure (`shred` deletes the wrapped per-value key, making
the ciphertext undecryptable while hashes still verify). Construction:
random 32-byte DEK per datom value, wrapped under a project master key file
(`.wisdom/keys/master.key`, 0600). Value encryption is an HMAC-SHA256
counter-mode stream with encrypt-then-MAC (enc/mac subkeys derived from the
DEK), stdlib-only per the project's zero-dependency invariant. This is a
documented slice-grade construction, not a vetted AEAD -- the "v1" wrapper
tag leaves the door open to swapping in a vetted primitive behind this
module without a format break.
"""

import base64
import hashlib
import hmac
import os
from pathlib import Path


def _stream(key, nonce, nbytes):
    out = b""
    counter = 0
    while len(out) < nbytes:
        out += hmac.new(key, nonce + counter.to_bytes(8, "big"),
                        hashlib.sha256).digest()
        counter += 1
    return out[:nbytes]


def _xor(a, b):
    return bytes(x ^ y for x, y in zip(a, b))


def _subkeys(dek):
    return (hmac.new(dek, b"wisdom-enc-v1", hashlib.sha256).digest(),
            hmac.new(dek, b"wisdom-mac-v1", hashlib.sha256).digest())


def _b64(raw):
    return base64.b64encode(raw).decode("ascii")


def encrypt_value(master, plaintext, context=b""):
    """Return (wrapper, wrapped_key_b64) for one plaintext value.
    `context` binds the ciphertext to its owner (datom id): the MAC
    covers it, so transplanted wrappers fail integrity checks."""
    dek = os.urandom(32)
    nonce = os.urandom(16)
    enc_key, mac_key = _subkeys(dek)
    ct = _xor(plaintext, _stream(enc_key, nonce, len(plaintext)))
    tag = hmac.new(mac_key, context + nonce + ct, hashlib.sha256).digest()[:16]
    wrap_nonce = os.urandom(16)
    wrapped = _xor(dek, _stream(master, wrap_nonce, 32))
    wrapper = {"n": _b64(nonce), "c": _b64(ct), "t": _b64(tag)}
    return wrapper, _b64(wrap_nonce + wrapped)


def decrypt_value(master, wrapped_b64, wrapper, context=b""):
    """Inverse of encrypt_value; raises ValueError on integrity failure."""
    raw = base64.b64decode(wrapped_b64)
    if len(raw) != 48:
        # Truncated wrappings derive short/empty DEKs whose MAC keys are
        # master-independent — reject before any derivation (R86 F6).
        raise ValueError("integrity check failed: wrapped key length")
    wrap_nonce, wrapped = raw[:16], raw[16:]
    dek = _xor(wrapped, _stream(master, wrap_nonce, len(wrapped)))
    nonce = base64.b64decode(wrapper["n"])
    ct = base64.b64decode(wrapper["c"])
    tag = base64.b64decode(wrapper["t"])
    if len(nonce) != 16 or len(tag) != 16:
        raise ValueError("integrity check failed: wrapper field length")
    enc_key, mac_key = _subkeys(dek)
    expect = hmac.new(mac_key, context + nonce + ct, hashlib.sha256).digest()[:16]
    if not hmac.compare_digest(tag, expect):
        raise ValueError("integrity check failed")
    return _xor(ct, _stream(enc_key, nonce, len(ct)))


def _read_master(key_path):
    try:
        _is_link2 = key_path.is_symlink()
    except OSError as err:
        raise ValueError(f"master key stat failed: {err}") from err
    if _is_link2:
        raise ValueError("refusing symlinked master key")
    # A concurrent creator may be mid-write: retry brief reads before
    # declaring corruption (O_EXCL winner writes promptly, then fsyncs).
    import time
    import stat as _stat
    try:
        if not _stat.S_ISREG(key_path.lstat().st_mode):
            raise ValueError("non-regular master key file")
    except FileNotFoundError:
        pass
    except OSError as err:
        raise ValueError(f"master key stat failed: {err}") from err
    for _ in range(40):
        try:
            text = key_path.read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            time.sleep(0.05)
            continue
        except (OSError, MemoryError) as err:
            raise ValueError(f"master key unreadable: {err}") from err
        if len(text) < 64:
            time.sleep(0.05)
            continue
        raw = bytes.fromhex(text)
        if len(raw) != 32:
            raise ValueError("corrupt master key (expected 32 bytes)")
        try:
            if key_path.stat().st_mode & 0o077:
                os.chmod(key_path, 0o600)
        except OSError:
            pass
        return raw
    raise ValueError("corrupt master key (expected 32 bytes)")


def load_or_create_master(project_dir):
    """Project master key bytes; created atomically 0600 on first use."""
    _wdir_k = Path(project_dir) / ".wisdom"
    try:
        import stat as _stat_k

        if not _stat_k.S_ISDIR(_wdir_k.lstat().st_mode):
            raise ValueError("refusing non-directory .wisdom")
    except FileNotFoundError:
        pass
    except OSError as err:
        raise ValueError(f"master key stat failed: {err}") from err
    key_dir = _wdir_k / "keys"
    key_path = key_dir / "master.key"
    # Refuse symlinked master (known-key plant / chmod through link, R86 F6)
    try:
        _is_link = key_dir.is_symlink() or key_path.is_symlink()
    except OSError as err:
        raise ValueError(f"master key stat failed: {err}") from err
    if _is_link:
        raise ValueError("refusing symlinked master key path")
    if key_path.exists():
        return _read_master(key_path)
    try:
        key_dir.mkdir(parents=True, exist_ok=True)
    except OSError as err:
        raise ValueError(f"corrupt master key path: {err}") from err
    master = os.urandom(32)
    try:
        fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return _read_master(key_path)  # lost the creation race; winner's key rules
    except OSError as err:
        raise ValueError(f"master key create failed: {err}") from err
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(master.hex())
            fh.flush()
            os.fsync(fh.fileno())
    except OSError as err:
        try:
            key_path.unlink()
        except OSError:
            pass
        raise ValueError(f"master key write failed: {err}") from err
    return master
