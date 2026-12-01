import { familiaritySummary } from '../utils/familiarity';
import { MetricCell } from '../components/metrics/Metrics';
import { priceSummary } from '../utils/metrics';
import { ArrowRight, Clock3, Database, GitCommitHorizontal, Sparkles } from 'lucide-react';
import { useRef } from 'react';
import { Link } from 'react-router-dom';
import { DashboardStory } from '../components/dashboard/DashboardStory';
import { RouteFlow } from '../components/dashboard/HeroOrbit';
import { CapabilityOverview, ProviderDistribution, providerName } from '../components/dashboard/DistributionCards';
import { KpiIcons, KpiRow } from '../components/dashboard/KpiRow';
import type { Kpi } from '../components/dashboard/KpiRow';
import { ReadinessBar } from '../components/dashboard/ReadinessBar';
import { HistoryInsights } from '../components/dashboard/HistoryInsights';
import { WelcomeInsights } from '../components/dashboard/WelcomeInsights';
import { summariseModels, timeAgo, topBlockReason } from '../components/dashboard/insights';
import { ButtonLink } from '../components/ui/Button';
import { Status } from '../components/ui/Badge';
import { EmptyState, ErrorState } from '../components/ui/EmptyState';
import { Reveal } from '../components/ui/Reveal';
import { useAsync } from '../hooks/useAsync';
import { useAuth } from '../context/authContext';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { useRouteResult } from '../context/routeResultContext';
import { useSystemStatus } from '../context/systemStatusContext';
import { getRegistryActivity, getRegistryStatus, listModels } from '../services/models.service';
import { fetchRoutingHistory } from '../services/history.service';
import { summariseHealth } from '../services/health.service';
import { humanizeToken } from '../utils/format';
import type { ModelInfo, RoutingHistoryEntry } from '../types';

function historyTime(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? 'Time unavailable'
    : new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(date);
}

function todayLabel(): string {
  return new Intl.DateTimeFormat(undefined, { weekday: 'long', day: 'numeric', month: 'long' }).format(new Date());
}

function greeting(): string {
  const h = new Date().getHours();
  return h < 5 ? 'Late night' : h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : h < 22 ? 'Good evening' : 'Late night';
}

const HEALTH_LABEL = { online: 'Operational', degraded: 'Partially available', offline: 'Unreachable', unknown: 'Checking status' } as const;

function ModelHighlight({ model }: { model: ModelInfo }) {
  return (
    <article className="dashboard-model-card">
      <div className="dashboard-model-card-heading">
        <div>
          <span className="dashboard-model-provider">{providerName(model.provider)}</span>
          <h3>{model.model_name}</h3>
        </div>
        <Status name={model.active ? 'active' : 'inactive'}>{model.active ? 'Active' : 'Inactive'}</Status>
      </div>
      <div className="dashboard-model-capabilities">
        {model.capabilities.slice(0, 3).map((capability) => (
          <span key={capability}>{humanizeToken(capability)}</span>
        ))}
        {model.capabilities.length === 0 ? <span>Capabilities not listed</span> : null}
      </div>
      <p className="dashboard-model-kind">
        {model.entry_type === 'inference_model' || model.entry_type === 'model' ? 'API inference model' : humanizeToken(model.entry_type)}
        {model.availability ? ` · ${humanizeToken(model.availability)}` : ''}
      </p>
      <dl className="dash-metrics">
        <div><dt>Price per 1K</dt><dd title={priceSummary(model.metrics).title}>{priceSummary(model.metrics).text}</dd></div>
        <div><dt>Task success</dt><dd><MetricCell metrics={model.metrics} k="task_success" /></dd></div>
        <div><dt>Access</dt><dd><MetricCell metrics={model.metrics} k="access" /></dd></div>
      </dl>
    </article>
  );
}

export function Dashboard() {
  useDocumentTitle('Dashboard');
  // Cursor-reactive glow + orbit parallax: writes CSS variables only (no re-render).
  const heroRef = useRef<HTMLElement>(null);
  const onHeroMove = (e: React.PointerEvent<HTMLElement>) => {
    const el = heroRef.current;
    if (!el || e.pointerType === 'touch') return;
    const r = el.getBoundingClientRect();
    const x = (e.clientX - r.left) / r.width;
    const y = (e.clientY - r.top) / r.height;
    el.style.setProperty('--mx', `${(x * 100).toFixed(1)}%`);
    el.style.setProperty('--my', `${(y * 100).toFixed(1)}%`);
    el.style.setProperty('--px', ((x - 0.5) * 2).toFixed(3));
    el.style.setProperty('--py', ((y - 0.5) * 2).toFixed(3));
  };
  const onHeroLeave = () => {
    const el = heroRef.current;
    if (!el) return;
    el.style.setProperty('--px', '0'); el.style.setProperty('--py', '0');
  };
  const { user } = useAuth();
  const firstName = user?.name?.trim().split(/\s+/)[0] ?? '';
  const { result } = useRouteResult();
  const { state: healthState, health, isChecking } = useSystemStatus();
  const models = useAsync((signal) => listModels(signal), []);
  const registry = useAsync((signal) => getRegistryStatus(signal), []);
  const activity = useAsync((signal) => getRegistryActivity(signal), []);
  const history = useAsync(() => fetchRoutingHistory(), []);

  const summary = models.data ? summariseModels(models.data, 'pool') : null;
  const highlights = (summary?.inference ?? []).slice().sort((a, b) => a.model_name.localeCompare(b.model_name)).slice(0, 4);
  const healthSummary = health ? summariseHealth(health) : null;
  const topBlock = summary ? topBlockReason(summary.inference) : null;

  const historyEntries: RoutingHistoryEntry[] = history.data?.availability === 'available' ? history.data.entries : [];
  const visibleHistory = result ? historyEntries.filter((entry) => entry.id !== result.routing_id) : historyEntries;

  const lastRefresh = (registry.data?.providers ?? [])
    .map((p) => p.last_success_at)
    .filter((v): v is string => Boolean(v))
    .sort()
    .at(-1);

  const kpis: Kpi[] = [
    {
      id: 'models', label: 'Registered models', icon: KpiIcons.models, loading: models.isInitialLoad,
      value: summary ? summary.inference.length : null,
      detail: summary
        ? `${summary.active} active${summary.inactive > 0 ? ` · ${summary.inactive} inactive` : ''}${summary.nonInference > 0 ? ` · ${summary.nonInference} tools & destinations` : ''}`
        : models.error?.message ?? 'Model list unavailable',
    },
    {
      id: 'eligible', label: 'Comparison-ready', icon: KpiIcons.routing, loading: models.isInitialLoad,
      value: summary?.eligible ?? null, of: summary && summary.eligible !== null ? summary.inference.length : null,
      detail: summary?.eligible !== null && summary ? (topBlock ? `${topBlock.count} blocked: ${topBlock.label}` : summary.executable > 0 ? `${summary.executable} can be run with current credentials` : 'Compared from published metadata — no credential needed') : 'This registry does not report eligibility per model',
    },
    {
      id: 'providers', label: 'Providers ready', icon: KpiIcons.providers, loading: isChecking && !health,
      value: healthSummary ? healthSummary.available : null, of: healthSummary?.total ?? null,
      detail: healthSummary ? `${healthSummary.configured} with a server credential` : 'Health check unavailable',
      tone: healthSummary && healthSummary.available === 0 ? 'warn' : undefined,
    },
    {
      id: 'registry', label: 'Last registry refresh', icon: KpiIcons.registry, loading: registry.isInitialLoad,
      value: null, text: lastRefresh ? timeAgo(lastRefresh) : registry.error ? null : 'Never',
      detail: lastRefresh
        ? `${registry.data?.providers.length ?? 0} provider${registry.data?.providers.length === 1 ? '' : 's'} tracked`
        : registry.error ? 'Registry status unavailable' : 'No live refresh recorded — built-in catalog in use',
    },
  ];

  return (
    <div className="dashboard-redesign">
      <DashboardStory />
      <div className="dash-top">
        <section className="dash-welcome" aria-labelledby="dash-welcome-title" ref={heroRef} onPointerMove={onHeroMove} onPointerLeave={onHeroLeave}>
          <div className="dash-welcome-copy">
            <p className="dashboard-eyebrow"><span /> {todayLabel()} · {greeting()}</p>
            <h1 id="dash-welcome-title">Welcome back{firstName ? `, ${firstName}` : ''}.</h1>
            <p className="dashboard-hero-description">
              Route each task to the model that fits it best, with the reasoning shown. Here is the current state of your routing workspace.
            </p>
            <div className="cx-hero-actions">
              <ButtonLink to="/route" variant="primary" trailingIcon={<ArrowRight />}>Route a Query</ButtonLink>
              <span className="cx-status-pill" data-state={healthState}>
                <span className="dashboard-status-dot" data-state={healthState} /> Routing service · <strong>{HEALTH_LABEL[healthState]}</strong>
              </span>
            </div>
          </div>
          <WelcomeInsights
            group={user?.user_group}
            preferences={user?.routing_preferences}
            familiarity={user ? familiaritySummary(user) : undefined}
            customized={Boolean(user?.preferences_customized)}
            entries={historyEntries}
            historyKnown={history.data?.availability === 'available'}
            sessionQuery={result ? { query: result.query, model: result.final_model_name } : null}
            models={summary ? summary.inference.length : null}
            comparisonReady={summary?.eligible ?? null}
            providersReady={healthSummary ? healthSummary.available : null}
            providersTotal={healthSummary?.total ?? null}
          />
          <RouteFlow />
        </section>
      </div>

      <KpiRow kpis={kpis} />

      {summary ? <ReadinessBar summary={summary} /> : null}

      <HistoryInsights entries={historyEntries} />

      <div className="cx-grid cx-grid--2 dash-pair">
        <Reveal as="section" className="cx-card" delay={1} ariaLabelledBy="recent-routing-title">
          <header className="cx-card-head">
            <div><p className="cx-kicker">Your workspace</p><h2 id="recent-routing-title">Recent routing activity</h2></div>
            <Link to="/route" className="cx-link">Route a query <ArrowRight aria-hidden="true" /></Link>
          </header>

          {history.isInitialLoad ? (
            <div className="dashboard-activity-state" role="status">Loading routing activity…</div>
          ) : history.data?.availability === 'error' ? (
            <ErrorState title="Activity unavailable" message={history.data.reason} compact />
          ) : null}

          {result ? (
            <Link to="/explanation" className="dashboard-activity-row dashboard-activity-current">
              <span className="dashboard-activity-icon"><Sparkles aria-hidden="true" /></span>
              <span className="dashboard-activity-main">
                <strong>{result.query}</strong>
                <span>{humanizeToken(result.query_analysis.task_type)} · {result.final_model_name}</span>
              </span>
              <span className="dashboard-activity-time">This session</span>
              <ArrowRight className="dashboard-activity-arrow" aria-hidden="true" />
            </Link>
          ) : null}

          {visibleHistory.slice(0, 5).map((entry) => (
            <article key={entry.id} className="dashboard-activity-row">
              <span className="dashboard-activity-icon"><Clock3 aria-hidden="true" /></span>
              <span className="dashboard-activity-main">
                <strong>{entry.query_summary}</strong>
                <span>Category unavailable · {entry.final_model_name}</span>
              </span>
              <time className="dashboard-activity-time" dateTime={entry.timestamp}>{historyTime(entry.timestamp)}</time>
            </article>
          ))}

          {!history.isInitialLoad && history.data?.availability === 'available' && visibleHistory.length === 0 && !result ? (
            <EmptyState icon={<Clock3 />} title="No routing activity yet" description="Your completed routing requests will appear here." align="start" />
          ) : null}

          {!history.isInitialLoad && history.data?.availability === 'unsupported' && !result ? (
            <EmptyState
              icon={<Clock3 />}
              title="No routing run in this session"
              description="This backend does not store routing history, so only the latest run of this session is shown. Route a query to see it here."
              align="start"
              action={<ButtonLink to="/route" variant="secondary" size="sm">Route a query</ButtonLink>}
            />
          ) : null}
        </Reveal>
        <Reveal as="section" className="cx-card" delay={1} ariaLabelledBy="reg-activity-title">
          <header className="cx-card-head">
            <div><p className="cx-kicker">Registry</p><h2 id="reg-activity-title">Recent registry changes</h2></div>
            <GitCommitHorizontal aria-hidden="true" />
          </header>
          {activity.isInitialLoad ? (
            <div className="dashboard-activity-state" role="status">Loading registry activity…</div>
          ) : activity.error ? (
            <EmptyState iconName="info" title="Registry activity unavailable" description="Lifecycle events are recorded only when live registry persistence is available." align="start" />
          ) : (activity.data ?? []).length === 0 ? (
            <EmptyState title="No registry changes recorded" description="Model lifecycle changes and failed refreshes will be listed here." align="start" />
          ) : (
            <ul className="cx-rows">
              {(activity.data ?? []).slice(0, 6).map((item, i) => (
                <li key={`${item.occurred_at}-${i}`}>
                  <span className="cx-row-main">
                    <strong>{item.model_id ?? providerName(item.provider)}</strong>
                    <span>{item.kind === 'refresh_failure' ? 'Refresh failed' : humanizeToken(item.event_type)}{item.new_status ? ` → ${humanizeToken(item.new_status)}` : ''}{item.reason ? ` · ${item.reason}` : ''}</span>
                  </span>
                  <time className="cx-row-time" dateTime={item.occurred_at}>{timeAgo(item.occurred_at) ?? ''}</time>
                </li>
              ))}
            </ul>
          )}
        </Reveal>
      </div>

      {summary ? (
        <div className="cx-grid cx-grid--2 dash-eco">
          <ProviderDistribution summary={summary} />
          <CapabilityOverview summary={summary} />
        </div>
      ) : models.error ? (
        <ErrorState title="Model ecosystem unavailable" message={models.error.message} hint={models.error.hint} compact onRetry={models.reload} />
      ) : (
        <div className="cx-grid cx-grid--3" aria-busy="true">{[0, 1, 2].map((i) => <div key={i} className="cx-card cx-card--loading" />)}</div>
      )}

      <div className="cx-grid">
        <Reveal as="section" className="cx-card dash-highlights" ariaLabelledBy="model-highlights-title">
        <header className="cx-card-head">
          <div><p className="cx-kicker">Registry</p><h2 id="model-highlights-title">Model pool highlights</h2></div>
          <Link to="/models" className="cx-link">View model pool <ArrowRight aria-hidden="true" /></Link>
        </header>
        {models.isInitialLoad ? (
          <div className="dashboard-activity-state" role="status">Loading registered models…</div>
        ) : models.error ? (
          <ErrorState title="Model highlights unavailable" message={models.error.message} hint={models.error.hint} compact onRetry={models.reload} />
        ) : highlights.length === 0 ? (
          <EmptyState
            icon={<Database />}
            title="No models registered"
            description="The registry returned no entries to highlight."
            align="start"
            action={<ButtonLink to="/models" variant="secondary" size="sm">Open model pool</ButtonLink>}
          />
        ) : (
          <div className="dashboard-model-grid">{highlights.map((model) => <ModelHighlight key={model.model_id} model={model} />)}</div>
        )}
        <p className="cx-note">Listed alphabetically; this is not a ranking. Which model is chosen, and what it falls back to, depends on each query.</p>
      </Reveal>
      </div>
    </div>
  );
}
