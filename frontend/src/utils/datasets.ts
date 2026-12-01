import type { DatasetResult } from '../types';

/** The results the router uses as evidence, for a card. Everything else is on the model's own page. */
export function datasetEvidence(results: DatasetResult[]): { scope: string; benchmark: string; value: number }[] {
  return results.flatMap((r) => r.rows.flatMap((x) => (x.evidence ? [{ scope: x.evidence.scope, benchmark: x.benchmark, value: x.evidence.value }] : [])));
}
