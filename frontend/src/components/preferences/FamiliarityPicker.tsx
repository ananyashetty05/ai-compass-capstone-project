/**
 * Familiarity: three options, used by both sign-up and Profile so the two can never drift apart.
 * It is a preference beside the routing weights, not a weight.
 */
import { useId } from 'react';
import { Check } from 'lucide-react';
import { FAMILIARITY_LEVELS, FAMILIARITY_ROUTING_NOTE } from '../../utils/familiarity';
import { cn } from '../../utils/cn';
import type { Familiarity } from '../../types';

export function FamiliarityPicker({ value, onChange, disabled, hint }: {
  value: Familiarity | null; onChange: (value: Familiarity) => void; disabled?: boolean; hint?: string;
}) {
  const name = useId();
  const noteId = useId();
  return (
    <fieldset className="fam" disabled={disabled} aria-describedby={noteId}>
      <legend className="fam-title">Familiarity</legend>
      <p className="fam-sub">How experienced are you with AI?{hint ? ` ${hint}` : ''}</p>
      <div className="fam-options">
        {FAMILIARITY_LEVELS.map((level) => {
          const selected = value === level.id;
          const descriptionId = `${name}-${level.id}`;
          return (
            <label key={level.id} className={cn('fam-option', selected && 'is-selected')}>
              <input type="radio" name={name} value={level.id} checked={selected} onChange={() => onChange(level.id)}
                aria-label={level.label} aria-describedby={descriptionId} />
              <span className="fam-option-head">
                <span className="fam-option-name">{level.label}</span>
                <span className="fam-option-check" aria-hidden="true"><Check /></span>
              </span>
              <span className="fam-option-desc" id={descriptionId}>{level.description}</span>
            </label>
          );
        })}
      </div>
      <p className="fam-note" id={noteId}>{FAMILIARITY_ROUTING_NOTE}</p>
    </fieldset>
  );
}
