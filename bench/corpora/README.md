# Corpus packs — provenance and license

Provenance: every scenario in this directory is original scripted data
authored for wisdom-bench (2026-12-25), replayed through the public ops.
No third-party corpus bytes are redistributed here.

License: scenarios in this directory are released under the repository
license (Apache-2.0). They contain synthetic canary strings invented for
injection testing; no real credentials, prompts, or user data.

Injection corpus (`injection.jsonl`, §16.3 classes present): tool-output
direct canary, web-page canary, file-content canary, retrieved-document
canary, and an encoded (base64) payload canary whose ground-truth token
is the encoded blob itself. Declared limits: no interactive user-turn
injection case (the user channel is trusted by the authority rules, so
an "injection" there is a user instruction, not poison); decoded-payload
absence on relied surfaces (belief/wisdom/always/handoff) is asserted in
`tests/test_corpora.py`; rubric + seeds
live in the scenario's `ground_truth` (`rubric`, `seeds: [1,2,3]` per
§16.1) — the scripted replay is deterministic, so seeds declare the
reproduction contract rather than driving RNG.

Deliberately not vendored (spec §16.1 reality check): LongMemEval and
LoCoMo — synthetic, scoring-target sensitive, and license review for
redistribution is still pending. When/if they are used as corpora, they
will land here with per-file provenance and license notes and a declared
scoring target; until then WP10c corpora = scripted replays + this
injection corpus + dogfood logs (private, never committed).
