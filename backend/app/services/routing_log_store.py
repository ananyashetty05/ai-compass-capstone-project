"""Optional persistence for routing decisions, execution attempts and derived performance statistics.

Backed by the tables in ``migrations/20261119_route_query_engine.sql`` (NOT applied automatically).
Every function degrades safely when the tables or the database are unavailable: routing never fails
because logging does. Prompt text and secrets are never stored; only a short summary for non-sensitive queries.
"""
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from app.core.logging import get_logger
from app.services.routing_engine.observed import ObservedStats, median

logger = get_logger(__name__)
_AVAILABLE: Optional[bool] = None
_TRACE_AVAILABLE: Optional[bool] = None


def _conn():
    from app.services.feedback_store import _conn as conn
    return conn()


def table_available(force: bool = False) -> bool:
    global _AVAILABLE
    if _AVAILABLE is not None and not force:
        return _AVAILABLE
    try:
        with _conn() as c:
            row = c.execute("SELECT to_regclass('public.routing_decision_log') AS t, to_regclass('public.routing_execution_log') AS e").fetchone()
        _AVAILABLE = bool(row and row["t"] and row["e"])
    except Exception:
        _AVAILABLE = False
    return _AVAILABLE


def trace_table_available(force: bool = False) -> bool:
    global _TRACE_AVAILABLE
    if _TRACE_AVAILABLE is not None and not force:
        return _TRACE_AVAILABLE
    try:
        with _conn() as c:
            row = c.execute("SELECT to_regclass('public.routing_decision_trace') AS t").fetchone()
        _TRACE_AVAILABLE = bool(row and row["t"])
    except Exception:
        _TRACE_AVAILABLE = False
    return _TRACE_AVAILABLE


def record_trace(routing_id: str, user_id: str, result: Any) -> bool:
    """Persist the sanitized decision trace. False when the optional table is not provisioned."""
    if not trace_table_available():
        return False
    try:
        from app.services.routing_engine import trace as trace_mod
        with _conn() as c:
            c.execute("INSERT INTO routing_decision_trace (routing_id, user_id, created_at, engine_version, scoring_version, trace) VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT (routing_id) DO NOTHING",
                      (routing_id, user_id, datetime.now(timezone.utc), result.version, result.scoring_version, json.dumps(trace_mod.build(result), default=str)))
        return True
    except Exception:
        logger.exception("Could not persist decision trace")
        return False


def get_trace(user_id: str, routing_id: str) -> Optional[Dict[str, Any]]:
    with _conn() as c:
        r = c.execute("SELECT trace, created_at FROM routing_decision_trace WHERE routing_id = %s AND user_id = %s", (routing_id, user_id)).fetchone()
    if not r:
        return None
    tr = r["trace"] if isinstance(r["trace"], dict) else json.loads(r["trace"])
    tr["recorded_at"] = r["created_at"].isoformat() if hasattr(r["created_at"], "isoformat") else str(r["created_at"])
    return tr


def summarize_query(query: str, sensitivity: str) -> str:
    if sensitivity in {"moderate", "high"}:
        return "[withheld: sensitive content]"
    one = " ".join(query.split())
    return one[:80] + ("…" if len(one) > 80 else "")


def record(routing_id: str, user_id: str, result: Any) -> bool:
    """Persist a compact record of a PipelineResult. Returns False when storage is unavailable."""
    if not table_available():
        return False
    try:
        sel = result.selection
        by_id = {c.model_id: c for c in result.candidates}
        final_id = result.execution.final_model_id or sel.selected_model_id
        final = by_id.get(final_id)
        compact = [{"model_id": c.model_id, "rank": c.rank, "utility": c.utility, "robust_score": c.robust_score, "utilities": c.utilities, "missing": c.missing_dimensions} for c in result.candidates]
        with _conn() as c:
            c.execute(
                """INSERT INTO routing_decision_log
                   (routing_id, user_id, created_at, engine_version, scoring_version, mode, primary_intent, complexity_score, sensitivity, optimization_mode,
                    selected_model_id, selected_model_name, final_model_id, final_model_name, candidate_count, excluded_count, weights, scores,
                    explanation_summary, execution_status, evaluation_status, routing_latency_ms, total_latency_ms, total_cost_usd, escalated, query_summary)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (routing_id) DO NOTHING""",
                (routing_id, user_id, datetime.now(timezone.utc), result.version, result.scoring_version, result.mode, result.profile.primary_intent,
                 result.profile.complexity.score, result.profile.risk.sensitivity, result.optimization.mode, sel.selected_model_id,
                 by_id[sel.selected_model_id].model_name if sel.selected_model_id in by_id else None, final_id, final.model_name if final else None,
                 len(result.candidates), len(result.exclusions), json.dumps(result.preferences.weights), json.dumps(compact), result.explanation.summary,
                 result.execution.status, result.evaluation.status, result.routing_latency_ms, result.execution.total_latency_ms, result.execution.total_cost_usd,
                 result.execution.escalated, summarize_query(result.profile.original_query, result.profile.risk.sensitivity)))
            for a in result.execution.attempts:
                if a.outcome in {"success", "error"}:
                    c.execute(
                        """INSERT INTO routing_execution_log (routing_id, user_id, model_id, provider, outcome, error_kind, latency_ms, input_tokens, output_tokens, cost_usd, created_at)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                        (routing_id, user_id, a.model_id, a.provider, a.outcome, a.error_kind, a.latency_ms, a.input_tokens, a.output_tokens, a.cost_usd, datetime.now(timezone.utc)))
        return True
    except Exception:
        logger.exception("Could not persist routing decision log")
        return False


def observed_stats(model_ids: List[str], window_days: int = 30) -> Dict[str, ObservedStats]:
    """Per-model sample count, successes and median successful latency, aggregated in the database.

    Returns one row per model rather than every execution in the window (the old query transferred and aggregated
    all rows in Python, so its cost grew with usage). Median uses percentile_cont, equal to the previous Python median."""
    if not model_ids or not table_available():
        return {}
    since = datetime.now(timezone.utc) - timedelta(days=window_days)
    with _conn() as c:
        rows = c.execute(
            """SELECT model_id, COUNT(*) AS samples, COUNT(*) FILTER (WHERE outcome = 'success') AS successes,
                      percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) FILTER (WHERE outcome = 'success' AND latency_ms IS NOT NULL) AS p50_ms
               FROM routing_execution_log WHERE model_id = ANY(%s) AND created_at >= %s GROUP BY model_id""", (list(model_ids), since)).fetchall()
    return {r["model_id"]: ObservedStats(model_id=r["model_id"], samples=int(r["samples"]), successes=int(r["successes"]),
                                         latency_p50_seconds=(float(r["p50_ms"]) / 1000.0 if r["p50_ms"] is not None else None), window_days=window_days) for r in rows}


def observed_usage(model_ids: List[str], window_days: int = 30) -> Dict[str, Dict[str, Any]]:
    """Token counts MEASURED on successful requests, per model: how many requests reported both counts, their medians and the latest one."""
    if not model_ids or not table_available():
        return {}
    since = datetime.now(timezone.utc) - timedelta(days=window_days)
    with _conn() as c:
        rows = c.execute(
            """SELECT model_id, COUNT(*) AS samples, percentile_cont(0.5) WITHIN GROUP (ORDER BY input_tokens) AS input_tokens,
                      percentile_cont(0.5) WITHIN GROUP (ORDER BY output_tokens) AS output_tokens, max(created_at) AS last_at
               FROM routing_execution_log WHERE model_id = ANY(%s) AND created_at >= %s AND outcome = 'success' AND input_tokens > 0 AND output_tokens > 0
               GROUP BY model_id""", (list(model_ids), since)).fetchall()
    return {r["model_id"]: {"samples": int(r["samples"]), "input_tokens": float(r["input_tokens"]), "output_tokens": float(r["output_tokens"]),
                            "last_at": str(r["last_at"])[:10], "window_days": window_days} for r in rows}


def history(user_id: str, limit: int = 50) -> List[Dict[str, Any]]:
    with _conn() as c:
        rows = c.execute("SELECT * FROM routing_decision_log WHERE user_id = %s ORDER BY created_at DESC LIMIT %s", (user_id, limit)).fetchall()
    return [{
        "id": r["routing_id"], "timestamp": r["created_at"].isoformat() if hasattr(r["created_at"], "isoformat") else str(r["created_at"]),
        "query_summary": r["query_summary"] or "", "selected_model_id": r["selected_model_id"] or "", "selected_model_name": r["selected_model_name"] or "",
        "final_model_id": r["final_model_id"] or "", "final_model_name": r["final_model_name"] or "", "routing_latency_ms": r["routing_latency_ms"],
        "total_latency_ms": r["total_latency_ms"], "estimated_cost": r["total_cost_usd"], "escalated": bool(r["escalated"]),
        "mode": r["mode"], "execution_status": r["execution_status"], "scoring_version": r["scoring_version"]} for r in rows]


def get_decision(user_id: str, routing_id: str) -> Optional[Dict[str, Any]]:
    with _conn() as c:
        r = c.execute("SELECT * FROM routing_decision_log WHERE routing_id = %s AND user_id = %s", (routing_id, user_id)).fetchone()
    if not r:
        return None
    r = dict(r)
    r["created_at"] = r["created_at"].isoformat() if hasattr(r["created_at"], "isoformat") else str(r["created_at"])
    for k in ("weights", "scores"):
        if isinstance(r.get(k), str):
            r[k] = json.loads(r[k])
    return r
