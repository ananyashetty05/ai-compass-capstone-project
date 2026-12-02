/**
 * Live query analysis: asks the backend's query-understanding stage what it makes of the text while the user types.
 *
 * Nothing is classified in the browser. The result is only ever shown for the exact text (and task type) it was computed for:
 * while the input changes, `analysis` is null and `pending` is true, so a stale reading can never sit next to a newer query.
 */
import { useEffect, useRef, useState } from 'react';
import { analyzeQuery } from '../services/routing.service';
import type { EngineProfile } from '../types';

const MIN_CHARS = 3;
const DELAY_MS = 450;

export interface QueryAnalysisState {
  analysis: EngineProfile | null;
  pending: boolean;
  error: string | null;
}

export function useQueryAnalysis(query: string, taskTypeHint: string | null, enabled = true): QueryAnalysisState {
  const text = query.trim();
  const key = `${taskTypeHint ?? ''}\u0000${text}`;
  const [done, setDone] = useState<{ key: string; profile: EngineProfile | null; error: string | null } | null>(null);
  const seq = useRef(0);

  useEffect(() => {
    if (!enabled || text.length < MIN_CHARS) return undefined;
    const controller = new AbortController();
    const mine = ++seq.current;
    const timer = window.setTimeout(() => {
      analyzeQuery(text, taskTypeHint, controller.signal)
        .then((res) => { if (mine === seq.current) setDone({ key, profile: res.profile, error: null }); })
        .catch((err: unknown) => {
          if (controller.signal.aborted || mine !== seq.current) return;
          const message = err instanceof Error ? err.message : 'The query could not be analysed.';
          setDone({ key, profile: null, error: message });
        });
    }, DELAY_MS);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [key, text, taskTypeHint, enabled]);

  if (!enabled || text.length < MIN_CHARS) return { analysis: null, pending: false, error: null };
  if (!done || done.key !== key) return { analysis: null, pending: true, error: null };
  return { analysis: done.profile, pending: false, error: done.error };
}
