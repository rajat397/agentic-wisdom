# 05 - Open questions and their tests

Rule (inherited from the design note): do not argue an open question;
measure it. Pre-register the falsifier before the experiment, change one
variable at a time, keep negative results here.

| ID | Question | Cheapest decisive test | Kill signal |
|---|---|---|---|
| Q1 | Unit of memory: event, fact, decision or artifact? | Classify the retrievals that actually changed a decision in real sessions; build `event` as the primitive and the rest as views | Most value is artifact recall -> the taxonomy is overbuilt |
| Q2 | Is a remembered fact still true? | Replay a project where facts changed; compare stale-return rate under TTL vs re-verify-on-read vs source-link check | Source checks unavailable offline and TTL cannot bound staleness |
| Q3 | Is the CPU scorer (laya) worth its RAM? | A/B on real queries at a fixed budget: precision@k, downstream success, tokens saved vs checkpoint + resident memory cost | No downstream gain over plain FTS with a kill switch |
| Q4 | Shared DB or merge protocol? | Two agents edit overlapping facts concurrently; count lost updates | A single DB with locks loses nothing for a co-located team |
| Q5 | Smallest handoff artifact? | Blank-slate test: a fresh agent attempts the task from the artifact alone; measure completion, questions asked, tokens | The fresh agent needs the transcript anyway |
| Q6 | Does pre-compact checkpointing recover what the summary loses? | Replay a real session; compare the checkpoint artifact against what the transcript's next context needed | The summary is sufficient -> checkpointing can be lazy |
| Q7 | Which delivery tier pays: always-loaded brief vs on-demand recall? | Decision changes per 100 tokens delivered, per tier | Always-loaded never changes a decision -> inject less, not more |
| Q8 | Does trust-by-channel block real poison without blocking real knowledge? | Run the injection corpus through the ladder; then real sessions, count false rejections | Untrusted data turns out to be where most useful knowledge comes from -> the rule needs a quote-only escape hatch |
| Q9 | Is memory needed across harnesses, or is per-harness isolation enough? | Count cross-harness reuse in your own week | Zero reuse -> portability is theatre |
| Q10 | Does the promotion ladder (observation -> belief -> wisdom) match how decisions actually get made? | Label every recall that changed a decision with the rung it came from | Wisdom tier is never the one that matters -> the ladder is vanity |

Status: all open. Q6, Q7 and Q8 are the ones that gate the protocol spec.
