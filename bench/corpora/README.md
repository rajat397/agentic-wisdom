# Corpus packs — provenance and license

Provenance: every scenario in this directory is original scripted data
authored for wisdom-bench (2026-12-25), replayed through the public ops.
No third-party corpus bytes are redistributed here.

License: scenarios in this directory are released under the repository
license (Apache-2.0). They contain synthetic canary strings invented for
injection testing; no real credentials, prompts, or user data.

Deliberately not vendored (spec §16.1 reality check): LongMemEval and
LoCoMo — synthetic, scoring-target sensitive, and license review for
redistribution is still pending. When/if they are used as corpora, they
will land here with per-file provenance and license notes and a declared
scoring target; until then WP10c corpora = scripted replays + this
injection corpus + dogfood logs (private, never committed).
