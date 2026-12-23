"""The five operations as functions over the log (R0 subset)."""

from .channel import trust_for_channel
from .errors import INVALID_REQUEST, TRUST_ESCALATION, WisdomError

_REQUIRED_ENVELOPE = ("protocol_version", "idempotency_key", "project_id",
                      "session_id", "harness")


def _validate_envelope(req):
    for field in _REQUIRED_ENVELOPE:
        if not req.get(field):
            raise WisdomError(INVALID_REQUEST, f"missing {field}")


def _build_datoms(req):
    channel = req.get("channel")
    if not channel:
        raise WisdomError(INVALID_REQUEST, "missing channel: provenance cannot be built")
    derived = trust_for_channel(channel)
    provenance = {
        "channel": channel,
        "harness_id": req["harness"]["id"],
        "session_id": req["session_id"],
        "actor": req.get("actor", "agent:unknown"),
        "source_ref": req.get("source_ref"),
    }
    datoms = []
    for obs in req.get("observations", []):
        if "e" not in obs or "a" not in obs or "v" not in obs:
            raise WisdomError(INVALID_REQUEST, "observation needs e, a, v")
        if obs.get("trust") is not None and obs["trust"] != derived:
            raise WisdomError(
                TRUST_ESCALATION,
                f"channel {channel} carries {derived}, not {obs['trust']}",
            )
        datoms.append({
            "e": obs["e"],
            "a": obs["a"],
            "v": obs["v"],
            "valid_from": obs.get("valid_from"),
            "valid_to": obs.get("valid_to"),
            "op": "assert",
            "trust": derived,
            "provenance": provenance,
        })
    return datoms


def checkpoint(log, req):
    """Validate, derive trust, append one transaction, return the receipt."""
    _validate_envelope(req)
    datoms = _build_datoms(req)
    result = log.append(
        op="checkpoint",
        writer_session_id=req["session_id"],
        datoms=datoms,
        idempotency_key=req["idempotency_key"],
    )
    return {
        "status": "ok",
        "idempotency_key": req["idempotency_key"],
        "tx_seq": result["tx_seq"],
        "log_head": log.head(),
        "accepted": result["datom_ids"],
        "rejected": [],
    }
