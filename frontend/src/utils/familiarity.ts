/** The one definition of familiarity levels used by onboarding, Profile and every surface that shows the preference. */
import type { Familiarity, UserProfile } from '../types';

export interface FamiliarityMeta { id: Familiarity; label: string; description: string }

export const FAMILIARITY_LEVELS: FamiliarityMeta[] = [
  { id: 'beginner', label: 'Beginner', description: 'New to AI or AI models. Prefer accessible models and responses with clear explanations and guidance.' },
  { id: 'intermediate', label: 'Intermediate', description: 'Comfortable using AI. Prefer a balance of capability, efficiency and useful explanations.' },
  { id: 'proficient', label: 'Proficient', description: 'Experienced with AI models. Prefer efficient, direct and technically relevant responses without unnecessary introductory guidance.' },
];

export const DEFAULT_FAMILIARITY: Familiarity = 'intermediate';

/** A profile from an older server, or a stored value that is not one of the three, falls back to the default. */
export function familiarityOf(user: UserProfile | null | undefined): Familiarity {
  const value = user?.familiarity;
  return FAMILIARITY_LEVELS.some((level) => level.id === value) ? (value as Familiarity) : DEFAULT_FAMILIARITY;
}

export function familiarityLabel(value: Familiarity): string {
  return FAMILIARITY_LEVELS.find((level) => level.id === value)?.label ?? 'Intermediate';
}

/** "Beginner" once chosen; "Intermediate (default)" until then. */
export function familiaritySummary(user: UserProfile | null | undefined): string {
  return `${familiarityLabel(familiarityOf(user))}${user?.familiarity_set ? '' : ' (default)'}`;
}

/** What the level does to routing, stated exactly. */
export const FAMILIARITY_ROUTING_NOTE =
  'It sets how much guidance you see. In routing it only orders models whose scores are exactly equal: Beginner lists ready-to-use apps first, Proficient lists those with documented API access first. It never changes a score or removes a model.';
