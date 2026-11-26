"""Task-evaluation framework: metrics, dataset integrity, sandbox, run honesty, and how results do (and do not) reach ER-PCR. Hermetic: no model is called.
Executors here are test doubles; nothing they produce is ever recorded as a model result."""
import datetime as dt
import re

import pytest

from app.core.config import settings
from app.services.routing_engine import pipeline, registry_discovery as RD
from app.services.routing_engine.pipeline import PipelineRequest
from app.services.task_eval import datasets, evidence, metrics, runner, sandbox
from tests.test_registry_pipeline import cap, view

needs_sandbox = pytest.mark.skipif(not sandbox.available(), reason="macOS sandbox not available")


def test_wer_and_cer_against_hand_computed_values():
    assert metrics.error_rate([("the cat sat", "the cat sat.")], "word") == 0
    assert metrics.error_rate([("a b c d", "a x c")], "word") == pytest.approx(0.5)       # one substitution + one deletion over 4
    assert metrics.error_rate([("abcd", "abed")], "char") == pytest.approx(0.25)
    assert metrics.error_rate([("मी घरी जातो।", "मी घरी जातो")], "word") == 0               # danda is punctuation
    assert metrics.error_rate([("किताब", "कताब")], "char") > 0                              # a dropped vowel sign is an error


def test_chrf_bounds_and_wilson():
    assert metrics.chrf([("नमस्कार मित्रा", "नमस्कार मित्रा")]) == pytest.approx(100)
    assert metrics.chrf([("abcdef", "zzzzzz")]) == 0
    low, high = metrics.wilson(36, 36)
    assert 0.90 < low < 0.91 and high == 1.0                                                # a perfect 36/36 is still not certainty
    assert metrics.final_answer("so 12. ANSWER: **13**") == "13" and metrics.final_answer("it is 13") == ""


def test_reasoning_gold_answers_are_correct_by_an_independent_method():
    data = datasets.load("reasoning")
    assert len(data["cases"]) == 36 and datasets.load("reasoning")["sha256"] == data["sha256"]
    for c in data["cases"]:
        p = c["prompt"]
        if c["kind"] == "modular":
            b, e, m = map(int, re.search(r"when (\d+)\^(\d+) is divided by (\d+)", p).groups())
            r = 1
            for _ in range(e):
                r = r * b % m
            assert str(r) == c["answer"]
        elif c["kind"] == "counting":
            n, a, b = map(int, re.search(r"from 1 to (\d+) .* of (\d+) and (\d+)", p).groups())
            both = n // (a * b // __import__("math").gcd(a, b))
            assert str(n // a + n // b - 2 * both) == c["answer"]
        elif c["kind"] == "calendar":
            iso, day, k = re.search(r"(\S+) is a (\w+)\. What day of the week is (\d+) days", p).groups()
            week = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
            assert dt.date.fromisoformat(iso).strftime("%A") == day and week[(week.index(day) + int(k)) % 7] == c["answer"]
        else:
            import itertools
            clues = re.findall(r"(\w+) finished before (\w+)\.", p)
            pos = int(re.search(r"position (\d+)", p).group(1))
            fits = {s[pos - 1] for s in itertools.permutations(["Asha", "Bala", "Chen", "Dev", "Esha"]) if all(s.index(x) < s.index(y) for x, y in clues)}
            assert fits == {c["answer"]}


def test_image_dataset_is_reproducible_and_answers_match_the_pixels():
    data = datasets.load("image_qa")
    assert len(data["cases"]) == 36
    case = data["cases"][2]                                                   # a colour-count question
    png = datasets.render_png(case["shapes"])
    assert png.startswith(b"\x89PNG") and png == datasets.render_png(case["shapes"])
    import struct, zlib
    raw = zlib.decompress(png[png.index(b"IDAT") + 4: png.index(b"IDAT") + 4 + struct.unpack(">I", png[png.index(b"IDAT") - 4:png.index(b"IDAT")])[0]])
    colour = re.search(r"How many (\w+) shapes", case["prompt"]).group(1)
    centres = 0
    for cell in range(16):
        x, y = (cell % 4) * 64 + 32, (cell // 4) * 64 + 32
        offset = y * (256 * 3 + 1) + 1 + x * 3
        centres += tuple(raw[offset:offset + 3]) == datasets.COLOURS[colour]
    assert str(centres) == case["answer"]


def test_incomplete_datasets_say_so():
    assert datasets.load("marathi_asr")["audio_status"] == "not_acquired" and datasets.load("marathi_asr")["cases"] == []
    run = runner.evaluate("translation", "k", "m", runner.Executor("x", "m", lambda c, i: "text"))
    assert run["status"] == "pending" and "reference" in run["reason"] and run["metrics"] == {}


@needs_sandbox
def test_every_coding_reference_passes_and_a_wrong_solution_fails():
    for c in datasets.load("coding")["cases"]:
        assert sandbox.run_tests(c["reference"], c["tests"]), c["id"]
        name = re.search(r"def (\w+)", c["reference"]).group(1)
        assert not sandbox.run_tests(f"def {name}(*a): return None", c["tests"]), c["id"]
    assert not sandbox.run_tests("import sys; sys.exit(0)", "assert False")        # leaving early is not a pass


@needs_sandbox
@pytest.mark.parametrize("attack", [
    "import socket; socket.create_connection(('1.1.1.1', 443), timeout=3)",
    "import os; open(os.path.join(%r, 'aic_escape_probe'), 'w').write('x')",
    "import os; os.listdir(%r)",
    "import os; os.fork()",
])
def test_sandbox_blocks_network_outside_writes_home_reads_and_fork(attack):
    import os
    home = os.path.expanduser("~")
    code = attack % home if "%r" in attack else attack
    assert not sandbox.run_tests(code, "assert True")
    assert not os.path.exists(os.path.join(home, "aic_escape_probe"))


def oracle(data, wrong=0, fail=()):
    answers = {c["id"]: ("0-wrong" if i < wrong else c["answer"]) for i, c in enumerate(data["cases"])}

    def generate(case, image):
        if case["id"] in fail:
            raise runner.ExecutionError("HTTP 500")
        return f"ANSWER: {answers[case['id']]}"
    return runner.Executor("test-double", "m", generate)


def test_runs_are_completed_incomplete_or_pending_and_only_completed_has_metrics():
    data = datasets.load("reasoning")
    done = runner.evaluate("reasoning", "k", "m", oracle(data, wrong=4))
    assert done["status"] == "completed" and done["metrics"]["successes"] == 32 and done["metrics"]["aic_reasoning_accuracy"] == pytest.approx(32 / 36, abs=1e-6)
    partial = runner.evaluate("reasoning", "k", "m", oracle(data, fail={"r05"}))
    assert partial["status"] == "incomplete" and partial["metrics"] == {} and partial["n_scored"] == 35 and not evidence.admissible(partial)
    pending = runner.evaluate("reasoning", "k", "m", None, "OPENAI_API_KEY is not set")
    assert pending["status"] == "pending" and pending["metrics"] == {}


def test_no_paid_request_without_budget_and_allowance(monkeypatch):
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")

    class M:
        provider, model_id = "OpenAI", "m"
    offers = [{"provider": "OpenRouter", "model_id": "openai/m"}]
    ex, why = runner.choose_executor("reasoning", M, offers, 0.0, allowance=lambda: pytest.fail("must not even check"))
    assert ex is None and "not authorised" in why
    ex, why = runner.choose_executor("reasoning", M, offers, 1.0, allowance=lambda: "the OpenRouter key has no spending allowance (limit_remaining 0)")
    assert ex is None and "no spending allowance" in why
    assert runner.choose_executor("tts", M, offers, 9.0, allowance=lambda: None)[0] is None


def test_imported_outputs_must_match_the_dataset():
    ex = runner.imported_executor({"endpoint_model_id": "m", "produced_by": "p", "produced_at": "2026-11-27", "dataset_sha256": "other", "outputs": {"r01": "ANSWER: 1"}})
    assert runner.evaluate("reasoning", "k", "m", ex)["status"] == "pending"
    with pytest.raises(ValueError):
        runner.imported_executor({"outputs": {"r01": "x"}})


# ── how measurements reach ER-PCR ───────────────────────────────────────────
def eval_run(task="reasoning", value=0.9, n=36, status="completed", sha="d1", executor="openrouter"):
    metric = runner.TASKS[task][1]
    return {"task": task, "status": status, "reason": None, "n_cases": n, "n_scored": n, "metrics": {metric: value} if status == "completed" else {}, "dataset_id": task,
            "dataset_version": "v1", "dataset_sha256": sha, "executor": executor, "endpoint_model_id": "e", "started_at": dt.datetime.now(dt.timezone.utc)}


class Store:
    def __init__(self, runs): self.runs = runs
    def capability_rows(self):
        return [cap(k, c, "provider_documented", out=("text",)) for k in ("a:one", "b:two") for c in ("text-generation", "reasoning", "general-assistant")]
    def language_rows(self): return []
    def current_benchmarks(self): return []
    def eval_runs(self): return [{"canonical_key": k, **r} for k, r in self.runs]


def route(monkeypatch, runs, query, bridge=True):
    monkeypatch.setattr(settings, "POOL_SOURCE", "registry")
    monkeypatch.setattr(settings, "REGISTRY_EVIDENCE_BRIDGE_ENABLED", bridge)
    monkeypatch.setattr(settings, "REGISTRY_INTELLIGENCE_ENABLED", False)
    views = [view("a:one", "Alpha", "alpha"), view("b:two", "Beta", "beta")]
    monkeypatch.setattr(RD, "snapshot", lambda loader=None: RD.build_snapshot(Store(runs), views, 1))
    return pipeline.run(PipelineRequest(query=query), saved_weights=None, user_id=None, observed_loader=lambda i: {}, learning_loader=lambda *a: {})


PLAIN = "Prove rigorously, step by step, that there are infinitely many primes"
ACCURATE = PLAIN + ". I need the most accurate model."
BOTH = [("a:one", eval_run(value=0.70)), ("b:two", eval_run(value=0.95))]


def test_default_weights_keep_the_tie_because_quality_was_not_prioritised(monkeypatch):
    res = route(monkeypatch, BOTH, PLAIN)
    basis = res.catalogue_summary["registry"]["ranking_basis"]
    assert basis["tied"] and basis["ranking_objectives"] == ["preference_alignment"] and res.selection.decision_status == "indistinguishable"


def test_when_the_user_asks_for_accuracy_the_measurement_ranks_through_the_existing_quality_objective(monkeypatch):
    res = route(monkeypatch, BOTH, ACCURATE)
    assert res.selection.selected_model_id == "beta" and "quality" in res.candidates[0].score_weights                   # not alphabetical: evidence decides
    ev = res.candidates[0].evidence["quality"]
    assert ev.used_in_ranking and ev.sample_size == 36 and res.catalogue_summary["registry"]["ranking_basis"]["task_evaluation_records_used"] == 2


@pytest.mark.parametrize("runs,bridge", [
    (BOTH, False),                                                                                       # flag off
    ([("a:one", eval_run(value=0.7, n=10)), ("b:two", eval_run(value=1.0, n=10))], True),               # too few cases
    ([("a:one", eval_run(status="pending")), ("b:two", eval_run(status="incomplete"))], True),
    ([("a:one", eval_run("image_qa", 0.7)), ("b:two", eval_run("image_qa", 1.0))], True),               # another capability's measurement
])
def test_inadmissible_measurements_never_rank(monkeypatch, runs, bridge):
    res = route(monkeypatch, runs, ACCURATE, bridge)
    assert not any(c.evidence["quality"].used_in_ranking for c in res.candidates)
    assert res.catalogue_summary["registry"]["ranking_basis"]["task_evaluation_records_used"] == 0


def test_different_dataset_versions_are_not_compared():
    class C:
        def __init__(self, mid, key): self.model_id, self.registry = mid, {"canonical_key": key}
    old, new = eval_run(sha="old"), eval_run(sha="new")
    old["started_at"] -= dt.timedelta(days=9)
    out = evidence.records([C("a", "a"), C("b", "b")], ["text-generation", "reasoning"], "reasoning", {"a": [old], "b": [new]})
    assert list(out) == ["b"]
