/**
 * The Tutorial action. One component for every place a model is presented as the recommendation, so it behaves the same everywhere.
 *  - `hero`: the feature banner on the Best Match card.
 *  - `solid`: the same colour and icon at button size, for the other places.
 */
import { useState } from 'react';
import { ArrowRight, BookOpen } from 'lucide-react';
import { useAuth } from '../../context/authContext';
import { TutorialDrawer } from './TutorialDrawer';
import { familiarityLabel, familiarityOf } from '../../utils/familiarity';
import { cn } from '../../utils/cn';
import type { Familiarity, TutorialSubject } from '../../types';

/** Describes the depth on offer without promising content a model's record might not support. */
const HERO_LINE: Record<Familiarity, (name: string) => string> = {
  beginner: (name) => `New to ${name}? A step-by-step walkthrough, from first steps to better results.`,
  intermediate: (name) => `Practical techniques and detailed guidance for getting more from ${name}.`,
  proficient: (name) => `A quick technical reference for ${name}: access, key techniques and limits.`,
};

export function TutorialButton({ subject, className, variant = 'solid' }: { subject: TutorialSubject; className?: string; variant?: 'hero' | 'solid' }) {
  const [open, setOpen] = useState(false);
  const { user } = useAuth();
  const level = familiarityOf(user);
  return (
    <>
      <button type="button" className={cn('tut-trigger', `tut-trigger--${variant}`, className)} onClick={() => setOpen(true)} aria-haspopup="dialog"
        aria-label={`Tutorial: how to use ${subject.name}`}>
        <span className="tut-trigger-icon" aria-hidden="true"><BookOpen /></span>
        {variant === 'hero' ? (
          <>
            <span className="tut-trigger-text" aria-hidden="true">
              <span className="tut-trigger-title">Tutorial<span className="tut-trigger-level">{familiarityLabel(level)}</span></span>
              <span className="tut-trigger-sub">{HERO_LINE[level](subject.name)}</span>
            </span>
            <span className="tut-trigger-go" aria-hidden="true">Open<ArrowRight /></span>
          </>
        ) : <span>Tutorial</span>}
      </button>
      {open ? <TutorialDrawer subject={subject} onClose={() => setOpen(false)} /> : null}
    </>
  );
}
