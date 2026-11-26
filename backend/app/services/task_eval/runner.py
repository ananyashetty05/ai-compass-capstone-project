"""Runs one model variant on one versioned dataset.

status: completed  every case produced an output and was scored
        incomplete some cases had no output (execution errors, budget, missing imports): NO metrics are stored
        pending    nothing could run (missing credential, allowance, audio, references, raters): NO metrics are stored
Wrong answers are results; execution errors are not, and are never counted as wrong answers.
"""
from __future__ import annotations

import base64
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

import httpx

from app.core.config import settings
from app.services.task_eval import datasets, metrics, sandbox

# task -> (capability measured, metric key, dataset id)
TASKS: Dict[str, tuple] = {
    "reasoning": ("reasoning", "aic_reasoning_accuracy", "reasoning"),
    "coding": ("coding", "aic_coding_pass_rate", "coding"),
    "image_qa": ("image_understanding", "aic_image_qa_accuracy", "image_qa"),
    "translation": ("translation", "aic_translation_chrf", "translation_en_mr"),
    "asr": ("speech-to-text", "aic_asr_wer", "marathi_asr"),
    "tts": ("text-to-speech", "aic_tts_mos", "hindi_tts"),
}
LANGUAGE = {"translation": "mr", "asr": "mr", "tts": "hi"}
DIRECT_KEYS = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY", "google": "GEMINI_API_KEY", "groq": "GROQ_API_KEY"}
# What a task needs before ANY model can be scored, whatever the credentials.
NEEDS_HUMANS = {
    "tts": "needs audio synthesised by this model and blind ratings from at least 3 native Hindi listeners (naturalness, pronunciation, transcription for intelligibility)",
}


class ExecutionError(Exception):
    """The model could not be run for a case (transport, auth, quota, budget, no output). Safe text only."""


@dataclass
class Executor:
    name: str
    endpoint_model_id: str
    generate: Callable[[Dict[str, Any], Optional[bytes]], str]
    kind: str = "automated"                       # automated | imported
    cost_usd: float = 0.0
    produced_by: Optional[str] = None


def openrouter_allowance(client: Optional[httpx.Client] = None) -> Optional[str]:
    """None when paid requests are possible, else why not. Costs nothing."""
    if not settings.OPENROUTER_API_KEY:
        return "OPENROUTER_API_KEY is not set"
    http = client or httpx.Client(timeout=20.0)
    try:
        r = http.get("https://openrouter.ai/api/v1/key", headers={"Authorization": f"Bearer {settings.OPENROUTER_API_KEY}"})
        if r.status_code != 200:
            return f"the OpenRouter key check failed (HTTP {r.status_code})"
        left = r.json().get("data", {}).get("limit_remaining")
        return None if left is None or left > 0 else "the OpenRouter key has no spending allowance (limit_remaining 0)"
    except (httpx.HTTPError, ValueError):
        return "OpenRouter could not be reached"
    finally:
        if client is None:
            http.close()


def openrouter_executor(model_id: str, budget_usd: float, client: Optional[httpx.Client] = None) -> Executor:
    http = client or httpx.Client(timeout=120.0)
    ex = Executor("openrouter", model_id, lambda c, i: "")

    def generate(case: Dict[str, Any], image: Optional[bytes]) -> str:
        if ex.cost_usd >= budget_usd:                     # checked before each request; one request can overshoot by at most its own (token-capped) cost
            raise ExecutionError(f"budget of ${budget_usd:g} reached")
        content: Any = case["prompt"]
        if image is not None:
            content = [{"type": "text", "text": case["prompt"]}, {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(image).decode()}}]
        try:
            r = http.post("https://openrouter.ai/api/v1/chat/completions", headers={"Authorization": f"Bearer {settings.OPENROUTER_API_KEY}"},
                          json={"model": model_id, "messages": [{"role": "user", "content": content}], "max_tokens": 2048, "temperature": 0, "usage": {"include": True}})
            if r.status_code != 200:
                raise ExecutionError(f"HTTP {r.status_code}")
            body = r.json()
            ex.cost_usd += float((body.get("usage") or {}).get("cost") or 0.0)
            text = body["choices"][0]["message"]["content"]
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
            raise ExecutionError(type(exc).__name__) from None
        if not text:
            raise ExecutionError("empty response")
        return text
    ex.generate = generate
    return ex


def direct_executor(model) -> Executor:
    from app.services.model_adapters.factory import get_adapter

    def generate(case, image):
        if image is not None:
            raise ExecutionError("the direct adapter does not send images")
        try:
            return get_adapter(model).generate(case["prompt"], max_tokens=2048)
        except Exception as exc:
            raise ExecutionError(type(exc).__name__) from None
    return Executor(f"direct:{model.provider.lower()}", model.model_id, generate)


def imported_executor(payload: Dict[str, Any]) -> Executor:
    """Real outputs produced outside AI Compass: {endpoint_model_id, produced_by, produced_at, dataset_sha256, outputs:{case_id: text}}."""
    for k in ("endpoint_model_id", "produced_by", "produced_at", "dataset_sha256", "outputs"):
        if not payload.get(k):
            raise ValueError(f"imported outputs need '{k}'")

    def generate(case, image):
        out = payload["outputs"].get(case["id"])
        if not out:
            raise ExecutionError("no imported output")
        return out
    ex = Executor("imported_outputs", payload["endpoint_model_id"], generate, kind="imported", produced_by=payload["produced_by"])
    ex.dataset_sha256 = payload["dataset_sha256"]                      # type: ignore[attr-defined]
    return ex


def choose_executor(task: str, candidate, offerings: List[dict], budget_usd: float, allowance: Callable[[], Optional[str]] = openrouter_allowance):
    """-> (Executor | None, reason why nothing can run)."""
    if task in NEEDS_HUMANS:
        return None, NEEDS_HUMANS[task]
    if task == "asr":
        return None, "no licensed Marathi test audio has been acquired, and no speech-to-text executor is configured"
    if task == "coding" and not sandbox.available():
        return None, "no code sandbox is available on this machine; model-written code is never run unsandboxed"
    reasons = []
    key = DIRECT_KEYS.get(candidate.provider.lower())
    if key and getattr(settings, key, "") and task != "image_qa":
        return direct_executor(candidate), None
    reasons.append(f"{key} is not set" if key else f"no direct executor exists for {candidate.provider}")
    route = next((o["model_id"] for o in offerings if o["provider"].lower() == "openrouter" and ":" not in o["model_id"]), None)
    if not route:
        reasons.append("the variant has no OpenRouter route")
    elif budget_usd <= 0:
        reasons.append("paid evaluation was not authorised (--budget-usd is 0)")
    else:
        blocked = allowance()
        if blocked is None:
            return openrouter_executor(route, budget_usd), None
        reasons.append(blocked)
    return None, "; ".join(reasons)


def _score(task: str, case: Dict[str, Any], output: str) -> bool:
    if task == "coding":
        return sandbox.run_tests(sandbox.extract_code(output), case["tests"])
    return metrics.final_answer(output) == metrics.normalise(case["answer"])


def evaluate(task: str, canonical_key: str, endpoint_model_id: str, executor: Optional[Executor], pending_reason: Optional[str] = None,
             dataset: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    capability, metric, dataset_id = TASKS[task]
    data = dataset or datasets.load(dataset_id)
    now = datetime.now(timezone.utc)
    run = {"run_id": uuid.uuid4().hex, "canonical_key": canonical_key, "task": task, "capability_key": capability, "language_tag": LANGUAGE.get(task),
           "dataset_id": data["id"], "dataset_version": data["version"], "dataset_sha256": data["sha256"], "executor": executor.name if executor else "none",
           "endpoint_model_id": executor.endpoint_model_id if executor else endpoint_model_id, "status": "pending", "reason": pending_reason, "n_cases": len(data.get("cases") or []),
           "n_scored": 0, "metrics": {}, "cases": [], "cost_usd": None, "started_at": now, "finished_at": now}
    if task == "translation" and data.get("references_status") != "verified":
        run["reason"] = "; ".join(x for x in (pending_reason, "no verified reference translations (and semantic preservation needs 3 human raters)") if x)
        return run
    if executor is None:
        run["reason"] = pending_reason or "no executor"
        return run
    if executor.kind == "imported" and getattr(executor, "dataset_sha256", None) != data["sha256"]:
        run["reason"] = "the imported outputs were produced for a different dataset version"
        return run
    if not data.get("cases"):
        run["reason"] = "the dataset has no cases"
        return run
    scored, errors, passed, pairs = [], [], 0, []
    for case in data["cases"]:
        image = datasets.render_png(case["shapes"]) if task == "image_qa" else None
        try:
            output = executor.generate(case, image)
        except ExecutionError as exc:
            errors.append(str(exc))
            scored.append({"id": case["id"], "error": str(exc)})
            if len(errors) >= 3 and len(errors) == len(scored):          # nothing works: stop spending requests
                break
            continue
        if task == "translation":
            pairs.append((case["reference"], output))
            scored.append({"id": case["id"], "output": output[:4000]})
        else:
            ok = _score(task, case, output)
            passed += ok
            scored.append({"id": case["id"], "passed": ok, "output": output[:4000]})
    run.update(cases=scored, n_scored=len(scored) - len(errors), finished_at=datetime.now(timezone.utc), cost_usd=round(executor.cost_usd, 6) if executor.name == "openrouter" else None)
    if run["n_scored"] != run["n_cases"]:
        run.update(status="incomplete", reason=f"{run['n_cases'] - run['n_scored']} of {run['n_cases']} cases have no result: " + "; ".join(sorted(set(errors)))[:300])
        return run
    if task == "translation":
        run["metrics"] = {metric: round(metrics.chrf(pairs), 4)}
    else:
        low, high = metrics.wilson(passed, run["n_cases"])
        run["metrics"] = {metric: round(passed / run["n_cases"], 6), "successes": passed, "ci95_low": round(low, 6), "ci95_high": round(high, 6)}
    run.update(status="completed", reason=None)
    return run
