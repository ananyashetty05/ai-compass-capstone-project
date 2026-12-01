import { useEffect, useState } from 'react';
import {
  ArrowUpRight, BarChart3, BookOpen, Braces, Brain, Bug, ChevronDown, Code2, FileText, Image as ImageIcon, ListChecks, Network, PenLine, Search, Sigma, Sparkles,
} from 'lucide-react';
import type { ReactNode } from 'react';
import { EXAMPLE_CATEGORIES } from '../../utils/routeExamples';

const ICONS: Record<string, ReactNode> = {
  code: <Code2 />, bug: <Bug />, search: <Search />, sigma: <Sigma />, brain: <Brain />, pen: <PenLine />,
  file: <FileText />, chart: <BarChart3 />, sparkles: <Sparkles />, list: <ListChecks />, braces: <Braces />,
  book: <BookOpen />, network: <Network />, image: <ImageIcon />,
};

const FIRST_ROW = 3;
const needsText = (text: string) => /\[paste [^\]]*\]/i.test(text);

interface Props {
  onPick: (text: string) => void;
  disabled?: boolean;
}

/** Categorised, clickable example prompts. Picking one only fills the prompt box. Three show first; the rest open underneath. */
export function ExampleGallery({ onPick, disabled }: Props) {
  const [active, setActive] = useState(EXAMPLE_CATEGORIES[0].id);
  const [open, setOpen] = useState(false);
  const category = EXAMPLE_CATEGORIES.find((c) => c.id === active) ?? EXAMPLE_CATEGORIES[0];
  useEffect(() => setOpen(false), [active]);
  const total = EXAMPLE_CATEGORIES.reduce((n, c) => n + c.examples.length, 0);
  const visible = open ? category.examples : category.examples.slice(0, FIRST_ROW);
  const hidden = category.examples.length - FIRST_ROW;

  return (
    <section className="rq-gallery" aria-labelledby="rq-gallery-title">
      <div className="rq-gallery-head">
        <h3 id="rq-gallery-title">Try an example <small>{total} prompts in {EXAMPLE_CATEGORIES.length} categories</small></h3>
        <span>Fills the prompt box — edit before routing.</span>
      </div>
      <div className="rq-gallery-tabs" role="tablist" aria-label="Example categories">
        {EXAMPLE_CATEGORIES.map((c) => (
          <button
            key={c.id} type="button" role="tab" id={`rq-ex-tab-${c.id}`} aria-selected={c.id === active}
            aria-controls="rq-ex-panel" tabIndex={c.id === active ? 0 : -1} className="rq-gallery-tab"
            onClick={() => setActive(c.id)}
          >
            <span aria-hidden="true">{ICONS[c.icon]}</span>{c.label}<em aria-label={`${c.examples.length} examples`}>{c.examples.length}</em>
          </button>
        ))}
      </div>
      <div className="rq-gallery-panel" id="rq-ex-panel" role="tabpanel" aria-labelledby={`rq-ex-tab-${category.id}`}>
        <p className="rq-gallery-cat"><span aria-hidden="true">{ICONS[category.icon]}</span><strong>{category.label}</strong><small>{category.examples.length} examples</small></p>
        <div className="rq-gallery-grid" key={`${category.id}-${open}`}>
          {visible.map((ex, i) => (
            <button
              key={ex.title} type="button" className="rq-gallery-card" style={{ ['--i' as string]: i % FIRST_ROW }}
              onClick={() => onPick(ex.text)} disabled={disabled}
            >
              <span className="rq-gallery-card-top">
                <span className="rq-gallery-card-no" aria-hidden="true">{String(category.examples.indexOf(ex) + 1).padStart(2, '0')}</span>
                {needsText(ex.text) ? <span className="rq-gallery-tag">Add your text</span> : <span className="rq-gallery-tag" data-ready>Ready to run</span>}
              </span>
              <strong>{ex.title}</strong>
              <span className="rq-gallery-card-text">{ex.text}</span>
              <span className="rq-gallery-card-go" aria-hidden="true">Use this prompt<ArrowUpRight /></span>
            </button>
          ))}
        </div>
        {hidden > 0 ? (
          <button type="button" className="rq-gallery-more" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
            {open ? 'Show fewer' : `Show ${hidden} more ${category.label.toLowerCase()} examples`}
            <ChevronDown aria-hidden="true" data-open={open || undefined} />
          </button>
        ) : null}
      </div>
    </section>
  );
}
