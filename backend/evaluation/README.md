# Task evaluations

Datasets live in `datasets/`. A run's identity includes the dataset's SHA-256, so results from different dataset versions are never compared.

| Task | Dataset | Score | Status of the dataset |
|---|---|---|---|
| Reasoning | 36 computed cases | exact-answer accuracy, Wilson 95% interval | ready (synthetic, narrow) |
| Image understanding | 36 rendered shape-counting images | exact-answer accuracy | ready (visual counting only; no charts, text or photos) |
| Coding | 10 functions with assertions | test pass rate | ready; below the 30-case ranking minimum |
| Translation en→mr | 10 source sentences | chrF2 + human semantic-preservation rubric | **needs verified references and raters** |
| Marathi ASR | none bundled | WER, CER (`metrics.error_rate`) | **needs licensed audio with human transcripts** |
| Hindi TTS | 10 sentences | listener MOS: naturalness, pronunciation; transcription WER for intelligibility | **needs synthesised audio and 3+ blind native raters** |

Not yet implemented: importing human ratings and scoring audio files. The metric functions and rating protocol exist; the importers should be written against the first real material.

## Running (writes only to `REGISTRY_DEV_DATABASE_URL`)

    python scripts/run_evaluations.py --dry-run
    python scripts/run_evaluations.py                       # spends nothing; records what is pending and why
    python scripts/run_evaluations.py --task reasoning --model openai:gpt-6.2-sol --budget-usd 0.50
    python scripts/run_evaluations.py --task reasoning --model KEY --import outputs.json

`--budget-usd` authorises paid OpenRouter requests per run; spending is checked before each request. Direct provider adapters are used when that provider's key is set
(provider charges apply and are **not** limited by `--budget-usd`). Model-written code runs only inside the macOS sandbox; elsewhere coding evaluation is refused.

`outputs.json`: `{"endpoint_model_id": ..., "produced_by": ..., "produced_at": ..., "dataset_sha256": ..., "outputs": {"r01": "...", ...}}`

## How a result reaches ER-PCR

Only a completed run covering all cases, with at least 30, for a skill the request requires, can become a `quality` evidence record, and only when
`REGISTRY_EVIDENCE_BRIDGE_ENABLED=true`. ER-PCR ranks on quality only when the user prioritises it.
