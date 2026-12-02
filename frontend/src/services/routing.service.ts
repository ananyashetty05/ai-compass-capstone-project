/**
 * AI Compass — Routing API.
 *
 * The backend resolves the user profile from the bearer token, so no
 * user group or preference is ever sent per request.
 */
import { post } from './http';
import type { AnalyzeQueryResponse, RouteRequest, RouteResponse } from '../types';

export function routeAndGenerate(payload: RouteRequest, signal?: AbortSignal): Promise<RouteResponse> {
  return post<RouteResponse>('/route-and-generate', payload, signal);
}

/** Runs only the backend's query-understanding stage; nothing is ranked or logged. */
export function analyzeQuery(query: string, taskTypeHint: string | null, signal?: AbortSignal): Promise<AnalyzeQueryResponse> {
  return post<AnalyzeQueryResponse>('/analyze-query', { query, ...(taskTypeHint ? { task_type_hint: taskTypeHint } : {}) }, signal);
}
