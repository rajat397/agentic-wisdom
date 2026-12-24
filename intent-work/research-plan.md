# Research plan — resume ideal-state implementation (2026-12-25)

Intent: pick up ideal-state points one at a time from docs/19,20,18,24,08,11;
first-principles driver; design-agent for feature design; scout for evidence;
TDD + ponytail smallest-complete-change per point.

## Ledger (verified this session)

KNOWN:
- HEAD 5f69cd9; WP0-WP3 shipped (git log); source diff empty except __pycache__.
- Original suite 130 green at HEAD (design-agent ran it).
- WP3 adversarial fixes are NOT in code (scout grep table, Part A2; parent grep).
- docs/24 §1 gap claims are partly stale post-WP2/WP3 (scout contradictions 1-6).

ASSUMED:
- Spec (docs/09) + schemas/ outrank prior-session notes where they conflict.

## Limiting factor

LF-1: WP4/WP5/WP8 consume the WP3 envelope/schema/error surface (docs/24 §WP4
"depends WP3 (envelope)"). Building on the lax boundary falsifies C-208/C-905.
=> Point #1 = WP3b: re-apply the 11 boundary fixes, spec-grounded.

## Items

| ID | Question | Status |
|---|---|---|
| R1 | Implemented-vs-claimed per docs/24 §1 + WP3 fix list | DONE (scout table) |
| R2 | Next-point ordering + top-point design | DONE (design-agent) |
| R3 | forget modes: 3-enum + dry_run flag? | DONE (schemas/forget.json + spec §9.7) |
| R4 | CONFLICT_UNRESOLVED: denied[] code vs raise? | DONE (spec §9.6 denied[]; C-309b) |
| R5 | PARTIAL: where raised, details? | DONE (forget error §9.7/App B; semantics WP5) |
| R6 | WP3b RED tests -> GREEN | DONE (17 tests; suite 147 green) |
| R7 | External: MCP #3564 successor, MIF/UMP adoption, vendor kill signal | DONE (scout Part B; kill signal not triggered on checked vendors) |

## Acceptance for WP3b (point #1)

See tests/test_wp3b.py (written RED-first). Full suite >=130 green, count only grows.
shred semantics defer to WP5/DD-1 (never claim shred for plaintext).
expire != redact implemented (retract meta-datom, spec §11.5).
