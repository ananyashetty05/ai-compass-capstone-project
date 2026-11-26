/**
 * Model-registry evidence for one routing decision. Everything shown comes from `RouteResponse.engine.catalogue_summary.registry`:
 * which pool was compared (or why the registry was not used), and for each registry candidate the exact variant, endpoint and
 * the documented evidence that made it eligible.
 */
import { Database } from 'lucide-react';
import { Reveal } from '../ui/Reveal';
import { humanizeToken } from '../../utils/format';
import type { EngineResult } from '../../types';

const MAX_SHOWN = 12;
const TASK_NAME: Record<string, string> = { asr: 'speech-to-text (WER/CER)', tts: 'text-to-speech (listener ratings)', image_qa: 'image Q&A' };
const safeUrl = (u: string | null | undefined) => (u && u.startsWith('https://') ? u : null);

export function RegistryEvidence({ engine }: { engine: EngineResult }) {
  const registry = engine.catalogue_summary?.registry;
  if (!registry) return null;
  const need = registry.requirement;
  // Candidates without any rankable objective arrive in `unscored_candidates`; they are still eligible and still need their evidence shown.
  const eligible = [...engine.candidates, ...(engine.unscored_candidates ?? [])];
  const rows = eligible.flatMap((c) => (registry.candidates[c.model_id] ? [{ id: c.model_id, record: registry.candidates[c.model_id] }] : []));
  const languages = [
    need.input_languages.length ? `input ${need.input_languages.join(', ')}` : '',
    need.output_languages.length ? `output ${need.output_languages.join(', ')}` : '',
  ].filter(Boolean).join(' · ');
  return (
    <Reveal as="section" className="cx-card" ariaLabelledBy="eng-reg-title">
      <header className="cx-card-head">
        <div><p className="cx-kicker">Model registry</p><h2 id="eng-reg-title">{registry.used ? 'Candidates and their evidence' : 'Registry not used for this request'}</h2></div>
        <Database aria-hidden="true" />
      </header>
      {!registry.used ? <p className="cx-note-inline rq-reg-note">{registry.fallback_reason} The approved product pool was compared.</p> : null}
      {need.capabilities.length ? (
        <p className="cx-chips">
          {need.capabilities.map((c) => <span key={c}>Requires · {humanizeToken(c)}</span>)}
          {languages ? <span>Language · {languages}</span> : null}
        </p>
      ) : null}
      {registry.used && engine.selection.decision_status === 'indistinguishable' ? (
        <p className="cx-note-inline rq-reg-note" role="note"><strong>No single winner:</strong> several variants are tied on the evidence that may rank them. The first is listed first by name only.</p>
      ) : null}
      {registry.used && registry.ranking_basis?.why.length ? <p className="cx-note-inline rq-reg-note">Why the scores are equal: {registry.ranking_basis.why.join(' ')}</p> : null}
      {registry.execution_note ? <p className="cx-note-inline rq-reg-note">{registry.execution_note}</p> : null}
      {registry.used ? (
        <ul>
          {rows.slice(0, MAX_SHOWN).map(({ id, record }) => (
            <li key={id}>
              <strong>{record.model_variant}</strong> · {record.provider} · endpoint <code>{record.endpoint_model_id}</code>
              {record.gate_basis ? <> · eligible as {record.gate_basis}</> : null}
              {record.pivot_language ? <> · translation documented only to or from “{record.pivot_language}”</> : null}
              <ul>
                {record.evaluations?.length ? <li>AI Compass evaluations: {record.evaluations.map((v) => `${TASK_NAME[v.task] ?? v.task} ${v.status}`).join(', ')}</li> : null}
                {Object.entries(record.matched_capabilities).map(([capability, match]) => {
                  const link = safeUrl(match.evidence.find((x) => x.status === 'supported' && x.url)?.url);
                  return (
                    <li key={capability}>
                      {humanizeToken(capability)}: {humanizeToken(match.verification)}
                      {link ? <> · <a href={link} target="_blank" rel="noopener noreferrer">source</a></> : null}
                    </li>
                  );
                })}
              </ul>
            </li>
          ))}
        </ul>
      ) : null}
      {rows.length > MAX_SHOWN ? <p className="cx-note-inline rq-reg-note">{rows.length - MAX_SHOWN} more candidates are not listed here.</p> : null}
    </Reveal>
  );
}
