/**
 * Model tutorials. Responses are reused within the session; the cache key includes the user, their familiarity level and the query,
 * so a tutorial written for one level is never shown at another. Fallbacks are never cached, so a retry really retries.
 */
import { post } from './http';
import type { Tutorial, TutorialSubject, Familiarity } from '../types';

const cache = new Map<string, Tutorial>();
const MAX_ENTRIES = 40;

export function tutorialKey(userId: string, level: Familiarity, chosen: boolean, subject: TutorialSubject): string {
  return JSON.stringify([userId, level, chosen, subject.modelId, subject.provider ?? '', subject.query ?? '', subject.taskTypeHint ?? '']);
}

export function cachedTutorial(key: string): Tutorial | null {
  return cache.get(key) ?? null;
}

export async function fetchTutorial(key: string, subject: TutorialSubject, signal?: AbortSignal): Promise<Tutorial> {
  const hit = cache.get(key);
  if (hit) return hit;
  const result = await post<Tutorial>('/tutorial', {
    model_id: subject.modelId, provider: subject.provider || null, query: subject.query || null, task_type_hint: subject.taskTypeHint || null,
  }, signal);
  if (!result || !Array.isArray(result.sections) || result.sections.length === 0) throw new Error('The tutorial response was empty.');
  if (result.completeness !== 'fallback') {
    if (cache.size >= MAX_ENTRIES) cache.delete(cache.keys().next().value as string);
    cache.set(key, result);
  }
  return result;
}

/** Used when the tutorial service cannot be reached. Only what the current screen already knows about the model, plus clearly general advice. */
export function offlineTutorial(subject: TutorialSubject, level: Familiarity): Tutorial {
  const steps = [
    `Open ${subject.name}'s official page${subject.url ? ' using the link in this tutorial' : ''}.`,
    'Check what it accepts, what it costs and how your data is handled.',
    'Try a small, low-risk task before relying on it.',
  ];
  const general = ['Say the task, give the context it cannot know, list constraints and describe the output you want.',
    'Check important results against a trusted source.', 'Never share passwords, access keys or private personal data.'];
  const sections: Tutorial['sections'] = [];
  if (subject.description) sections.push({ id: 'known', title: 'What AI Compass shows about this model', kind: 'text', basis: 'model', body: subject.description });
  if (level !== 'proficient') sections.push({ id: 'start', title: 'How to start', kind: 'steps', basis: 'general', items: steps.map((text) => ({ text })) });
  sections.push({ id: 'general', title: 'General guidance (not specific to this model)', kind: 'bullets', basis: 'general',
    items: general.slice(0, level === 'proficient' ? 2 : 3).map((text) => ({ text })) });
  return {
    model: { model_id: subject.modelId, name: subject.name, provider: subject.provider ?? null, developer: null, family: null, kind: 'model', access: null,
      url: subject.url && subject.url.startsWith('https://') ? subject.url : null, url_label: 'Official page', endpoint_id: null, retired: false, deprecated: false,
      input_types: [], input_types_basis: null },
    familiarity: level, familiarity_chosen: true, task: null, completeness: 'fallback',
    completeness_note: 'The tutorial service could not be reached. This is a short general guide; it does not describe this model’s features.',
    sections, sources: [], generated_by: 'offline fallback',
  };
}
