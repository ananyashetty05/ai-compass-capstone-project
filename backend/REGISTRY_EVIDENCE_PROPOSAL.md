# Registry and ER-PCR: current integration, and one proposed extension

## In place (no ER-PCR equation, weight, robustness rule or selection rule changed)
* `POOL_SOURCE=registry` (default): candidates are model variants with **verified** evidence for every required capability, and, for speech and translation, a documented
  language for that capability and direction. Otherwise the approved ecosystem is compared and the reason is returned.
* Registry candidates use the existing hard-constraint filter and the existing non-ecosystem scoring path (`task_fit`). The two pools are never mixed in one ranking,
  because their fit values are not comparable.
* One eligibility change in `filtering.py`: for an ordinary request a developer-route registry candidate passes the audience gate only if the capability is itself the task
  (speech, translation, embeddings; the rule already applied to generation) or the provider documents it as a general-purpose assistant. Coding, reasoning, vision or video
  verification alone does not qualify.
* Translation models documented only to or from one language cannot satisfy other language pairs.
* Benchmarks are attached to candidates with metric identity and `used_in_ranking: false`.

## Why candidates tie (Neon development branch, 2026-11-27)
All six registry scenarios give every eligible candidate the same score, for three separate reasons:
1. With no stated priority, only task fit ranks (the specification's primary set).
2. `task_fit` is a tag overlap. Candidates that pass the same requirement hold the same relevant tags. It is 0 for every candidate when the detected intent's tags do not
   name the capability (text-to-speech phrased "convert ... to speech"; proofs classed under another intent), and 1 otherwise.
3. No admissible task-specific measurement exists: all 29 applicable evaluations are `pending` (see `evaluation/README.md`).

## How measurements enter the existing specification (implemented, flag off; no equation or weight changed)
A completed, full-coverage run with at least 30 cases becomes an `EvidenceRecord` for `quality` (T3 measured; T2 if outputs were imported), attached only to registry
candidates for a request that requires the measured skill, all on one dataset version. Tests show that with default weights the tie **remains**, and that when the user
asks for the most accurate model the measurement ranks through the existing `quality` objective.

Limits of this path, to settle before enabling it:
* ER-PCR does not use confidence intervals. With 36 cases, a difference of a few cases will order candidates although it may be noise (36/36 has a 95% lower bound near 0.90).
  The 30-case floor is an evidence-admission choice, not a significance test.
* Candidates without a measurement get no quality credit; the rival-bound rule then reports `insufficient_evidence`.
* Error rates (WER/CER), chrF and listener scores are not converted to quality.

## Proposed extensions (NOT adopted)
| # | Change | Prerequisite |
|---|---|---|
| A | Make measured task quality rank by default for registry requests | Changes which objectives are primary. Evaluate offline first. |
| B | Treat overlapping confidence intervals as a tie | New selection rule using uncertainty |
| C | Map WER/CER, chrF or MOS to a 0-1 quality utility | A justified, fixed mapping per metric and language |
| D | Make `task_fit` recognise capability requirements | Changes fit values, therefore outcomes |
| E | Convert per-character or per-minute prices to request cost | Unit-aware cost model |

Evaluate each on a fixed query set, before and after: selection changes, eligibility changes, cells moving from missing to observed, robustness outcomes.
