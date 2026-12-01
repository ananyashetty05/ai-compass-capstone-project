"""
AI Compass - Pydantic Schemas: Routing
"""
from typing import List, Optional, Dict, Any
from datetime import datetime
from pydantic import BaseModel, Field


class ModelScore(BaseModel):
    model_id: str
    quality_score: Optional[float] = None
    # null = no rankable evidence. An unknown is never sent as 0 (which would read as a measured bad score) or filled with any other default.
    cost_score: Optional[float] = None
    latency_score: Optional[float] = None
    reliability_score: Optional[float] = None
    risk_score: Optional[float] = Field(default=None, description="Data-handling suitability: higher = safer. null = not evaluated")
    preference_alignment: Optional[float] = None
    overall_score: float
    score_breakdown: Dict[str, Optional[float]] = {}


class RoutingDecision(BaseModel):
    selected_model_id: str
    fallback_model_id: Optional[str] = None
    candidate_models: List[str] = []
    filtered_out_models: List[Dict[str, str]] = []
    model_scores: List[ModelScore] = []
    routing_reason: List[str] = []
    applied_weights: Dict[str, float] = {}
    applied_constraints: Dict[str, Any] = {}
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    routing_latency_ms: float = 0.0
    learning_active: bool = False
