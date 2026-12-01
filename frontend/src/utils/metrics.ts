/** Wording helpers for the backend's metric records. Presentation only: no value is computed here. */
import type { ModelMetric, ModelMetrics } from '../types';

export const METRIC_KEYS = ['task_success', 'operational_success', 'price_input', 'price_output', 'price_cached', 'price_cache_write', 'request_cost', 'access',
  'context_window', 'capabilities', 'instruction_following', 'safety'] as const;

/** How the recommendation engine may use a value, as the backend decided. */
export const USE_LABEL: Record<string, string> = {
  rankable: 'Can rank', eligibility: 'Checks eligibility', display_only: 'Shown only', stale: 'Out of date', unavailable: 'No data', not_applicable: 'Not applicable',
};
export const PRICING_CLASS: Record<string, string> = { free: 'Free offering', paid: 'Paid', unknown: 'Price unknown' };

export const STATUS_LABEL: Record<string, string> = {
  documented: 'Documented', reference: 'Reference', measured: 'Measured', estimated: 'Estimated', derived: 'Calculated', unverified: 'Unverified',
  stale: 'Out of date', unavailable: 'No data', not_applicable: 'Not applicable',
};

export const hasValue = (m: ModelMetric) => m.status !== 'unavailable' && m.status !== 'not_applicable';

export const shortText = (m: ModelMetric) => (m.status === 'unavailable' ? 'No verified data' : m.status === 'not_applicable' ? 'Not applicable' : m.display);

/** For sorting: the recorded number, or null so that unknown never sorts as best. */
export const sortValueOf = (metrics: ModelMetrics | null | undefined, key: string): number | null => {
  const m = metrics?.metrics[key];
  return m && hasValue(m) && typeof m.value === 'number' ? m.value : null;
};

/** "$0.002 in · $0.01 out" per 1K, or the reason there is no token price. */
export function priceSummary(metrics: ModelMetrics | null | undefined): { text: string; title: string } {
  const i = metrics?.metrics.price_input;
  const o = metrics?.metrics.price_output;
  if (!i || !o) return { text: 'Not loaded', title: '' };
  // A product is billed by plan, not per token: show the plan prices its official page states.
  const plans = metrics?.facts?.find((f) => f.field === 'plans');
  if (!hasValue(i) && plans) return { text: plans.text, title: `${plans.text} · read from the official page on ${plans.retrieved}` };
  if (!hasValue(i) && (metrics?.kind === 'product' || metrics?.kind === 'platform')) {
    return { text: 'Prices not verified', title: metrics.blank?.plans ?? 'No plan price was read from an official page for this product.' };
  }
  if (!hasValue(i)) return { text: shortText(i), title: i.note ?? '' };
  const bare = (t: string) => t.replace(' / 1K', '');
  return { text: `${bare(i.display)} in · ${bare(o.display)} out`, title: `Per 1K tokens · ${i.offering ?? ''}${i.verified_at ? ` · verified ${i.verified_at}` : ''}` };
}

/** A model's capabilities: the classified tags where it has them, otherwise the capabilities saved on the record (approved products have only these). */
export const capabilitiesOf = (model: { capability_tags?: string[]; capabilities: string[] }): string[] =>
  model.capability_tags?.length ? model.capability_tags : model.capabilities;

export const FACT_LABEL: Record<string, string> = {
  plans: 'Plans and prices', plans_top: 'Top plans', free: 'Free use', limits: 'Limits', data_use: 'Your data', availability: 'Availability',
};

const CAPABILITY_NAMES: Record<string, string> = { qa: 'Q&A' };
export const capabilityLabel = (tag: string) => CAPABILITY_NAMES[tag.toLowerCase()] ?? tag.replace(/[-_]/g, ' ').replace(/^./, (c) => c.toUpperCase());

/** A source's readable name: the benchmark without its attribution tail (kept for Epoch AI, whose licence asks for it), or a bare web address's host. */
export function sourceName(text: string | null, url: string | null): string {
  const raw = text ?? url ?? '';
  if (/^https?:\/\//i.test(raw)) { try { return new URL(raw).hostname.replace(/^www\./, ''); } catch { return raw; } }
  if (raw.includes('(Epoch AI')) return `${raw.split(' (Epoch AI')[0]} · Epoch AI (CC BY 4.0)`;
  return raw || 'Provider listing';
}

/** Splits a stated price list into one row per plan. A remark about every plan (region, tax) is returned separately. */
export function planRows(text: string): { rows: string[]; remarks: string } {
  const india = /^India prices: /.test(text);
  const tax = / \(before tax\)$/.test(text);
  return { rows: text.replace(/^India prices: /, '').replace(/ \(before tax\)$/, '').split('; '), remarks: [india ? 'India prices' : null, tax ? 'before tax' : null].filter(Boolean).join(', ') };
}

/** "Pro $20/month" -> plan and price. A line that does not read as one plan with one price (two plans, or a sentence) stays whole. */
export function planColumns(row: string): { plan: string; price: string | null } {
  const found = /^(.{1,40}?) ((?:from )?[$₹].*)$/.exec(row);
  return found && !/ and /.test(found[2]) ? { plan: found[1], price: found[2] } : { plan: row, price: null };
}

export interface OverviewTile { key: string; label: string; lines: { name?: string; text: string }[]; sub: string; use: string; empty: boolean }

const compact = (n: number) => (n >= 1_000_000 ? `${+(n / 1_000_000).toFixed(2)}M` : n >= 1_000 ? `${+(n / 1_000).toFixed(1)}K` : String(n));
const titled = (s: string) => s.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase());

/** The six dimensions at a glance. Only re-words what the record holds; several results for one task are counted, never averaged or picked from. */
export function overviewOf(metrics: ModelMetrics): OverviewTile[] {
  const m = (k: string) => metrics.metrics[k];
  const none = (key: string, label: string, use = 'unavailable'): OverviewTile => ({ key, label, lines: [{ text: use === 'not_applicable' ? 'Not applicable' : 'No data' }], sub: '', use, empty: true });
  return metrics.dimensions.map((d): OverviewTile => {
    const { key, label } = d;
    if (key === 'task_success') {
      const results = m('task_success').results ?? [];
      if (!results.length) return none(key, label);
      const scopes = [...new Set(results.map((r) => r.scope))];
      const lines = scopes.slice(0, 3).map((scope) => { const mine = results.filter((r) => r.scope === scope); return { name: titled(scope), text: mine.length === 1 ? mine[0].display : `${mine.length} results` }; });
      return { key, label, lines, sub: scopes.length > 3 ? `+${scopes.length - 3} more task types` : '', use: m('task_success').use, empty: false };
    }
    if (key === 'cost') {
      const input = m('price_input'), output = m('price_output'), access = m('access');
      if (hasValue(input) && hasValue(output)) {
        const bare = (t: string) => t.replace(' / 1K', '');
        return { key, label, lines: [{ name: 'Input', text: bare(input.display) }, { name: 'Output', text: bare(output.display) }], sub: 'per 1K tokens', use: input.use, empty: false };
      }
      if (!hasValue(access)) return none(key, label, access.use);
      const plans = metrics.facts?.find((f) => f.field === 'plans');
      return { key, label, lines: [{ text: access.display.split(/(?::|\.) /)[0] }], sub: plans ? `${planRows(plans.text).rows.length} plan prices listed below` : 'Plan prices not verified', use: access.use, empty: false };
    }
    if (key === 'context_window') {
      const c = m('context_window');
      if (!hasValue(c)) return none(key, label, c.use);
      return { key, label, lines: [{ text: c.value === null ? 'Varies' : compact(c.value) }], sub: c.value === null ? 'by plan or model (details below)' : 'tokens', use: c.use, empty: false };
    }
    if (key === 'capabilities') {
      const c = m('capabilities');
      if (!hasValue(c)) return none(key, label, c.use);
      const states = c.states ?? [];
      const count = (s: string) => states.filter((x) => x.state === s).length;
      return { key, label, lines: [{ text: `${count('supported')} supported` }], sub: [count('unsupported') ? `${count('unsupported')} unsupported` : '', count('unknown') ? `${count('unknown')} unknown` : ''].filter(Boolean).join(' · '), use: c.use, empty: false };
    }
    const found = d.keys.map((k) => m(k)).filter((x) => x && hasValue(x));
    if (!found.length) return none(key, key === 'behaviour' ? 'Instructions and safety' : label);
    return { key, label: key === 'behaviour' ? 'Instructions and safety' : label, lines: found.map((x) => ({ text: x.display })), sub: '', use: found[0].use, empty: false };
  });
}

/** The position the backend says this decision supports: "=1" when tied. A decision saved before positions existed falls back to its stored rank. */
export function positionText(positions: Record<string, { position: number; tied: boolean }> | undefined, modelId: string, storedRank: number): string {
  const p = positions?.[modelId];
  return p ? `${p.tied ? '=' : '#'}${p.position}` : `#${storedRank}`;
}
