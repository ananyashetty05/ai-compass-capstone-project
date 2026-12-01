/** Wording for the backend's evidence records. Presentation only: no utility, tier or score is computed here. */
import type { EngineMetricEvidence } from '../types';
import { formatUsd, humanizeToken } from './format';

export const METRIC_ORDER = ['preference_alignment', 'quality', 'cost', 'latency', 'reliability', 'risk'] as const;

export const METRIC_NAME: Record<string, string> = {
  preference_alignment: 'Task fit', quality: 'Quality', cost: 'Cost', latency: 'Latency', reliability: 'Reliability', risk: 'Risk / privacy',
};

export type EvidenceTone = 'verified' | 'estimate' | 'caution' | 'none';

const STATE: Record<string, { label: string; tone: EvidenceTone; empty: string }> = {
  measured: { label: 'Measured', tone: 'verified', empty: 'Not usable' },
  documented: { label: 'Documented', tone: 'verified', empty: 'Not usable' },
  estimated: { label: 'Estimated', tone: 'estimate', empty: 'Not usable' },
  stale: { label: 'Out of date', tone: 'caution', empty: 'Not used' },
  unverified: { label: 'Unverified', tone: 'caution', empty: 'Not used' },
  conflicting: { label: 'Sources disagree', tone: 'caution', empty: 'Not used' },
  invalid: { label: 'Invalid value', tone: 'caution', empty: 'Not used' },
  unknown: { label: 'Unknown', tone: 'none', empty: 'No verified data' },
};

export function evidenceState(e: EngineMetricEvidence): { label: string; tone: EvidenceTone; empty: string } {
  return STATE[e.status ?? 'unknown'] ?? STATE.unknown;
}

/** The recorded value in its own unit. Null when nothing was recorded. */
export function rawValueText(e: EngineMetricEvidence): string | null {
  const v = e.raw_value;
  if (typeof v !== 'number' || !Number.isFinite(v)) return null;
  if (e.dimension === 'preference_alignment') return 'Match between documented capabilities and your request';
  if (e.unit === '0-1 access class') {
    const named = /documented access class: ([a-z ]+)/.exec(e.note)?.[1];
    return named ? `Access class: ${humanizeToken(named.trim())}` : 'Documented access class';
  }
  if (e.unit.startsWith('USD')) return `≈ ${formatUsd(v, 6)} per request`;
  if (e.unit.startsWith('seconds')) return `≈ ${v.toFixed(1)} s`;
  return `Recorded value ${Number(v.toFixed(4))} (${e.unit})`;
}
