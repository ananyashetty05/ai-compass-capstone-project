/**
 * Model inspect page.
 *
 * Read-only view of one registry record: identity, headline numbers,
 * specs, performance with provenance, routing compatibility, and the
 * lifecycle/provenance block. Nothing here contacts a provider.
 */
import { ArrowLeft, ArrowUpRight, Compass, Gauge, Layers, ShieldCheck } from 'lucide-react';
import { Link, useSearchParams } from 'react-router-dom';
import { providerName } from '../components/dashboard/DistributionCards';
import { RegistryDetailBlock } from '../components/registry/LiveRegistry';
import { GenerationPill, LifecycleBlock, VerificationPill } from '../components/registry/Ecosystem';
import { CATEGORY_LABEL, KIND_LABEL } from '../components/registry/ModelCard';
import { TagList } from '../components/ui/Badge';
import { MetricList } from '../components/metrics/MetricList';
import { DatasetResults } from '../components/registry/DatasetResults';
import { useRefresh } from '../hooks/useRefresh';
import { TutorialButton } from '../components/tutorial/TutorialButton';
import { ButtonLink } from '../components/ui/Button';
import { Grid, Page, PropertyList, SectionHeader, StatusPill, Surface } from '../components/ui/ds';
import { EmptyState, ErrorState, Notice } from '../components/ui/EmptyState';
import { useAsync } from '../hooks/useAsync';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { getDiscoveredModel, getModelDetail, listModels } from '../services/models.service';
import { humanizeToken } from '../utils/format';
import { UNAVAILABLE } from '../types';
import type { ModelInfo } from '../types';

const SOURCE_LABELS: Record<string, string> = {
  provider_config: 'Provider configuration',
  static_catalog: 'Bundled provider-documentation snapshot',
  application_catalog: 'Bundled application catalog snapshot',
  live_discovered: 'Live provider catalog discovery',
  catalog: 'Autonomous catalogue (see provenance per field)',
  routerbench: 'RouterBench import',
  measured: 'Measured in this environment',
};

const isApi = (m: ModelInfo) => m.entry_type === 'inference_model' || m.entry_type === 'model';

function Chips({ items }: { items: string[] }) {
  return items.length > 0 ? <TagList items={items.map(humanizeToken)} /> : <p className="text-muted">{UNAVAILABLE}</p>;
}

function Inspect({ model }: { model: ModelInfo }) {
  const sourceLabel = SOURCE_LABELS[model.source] ?? humanizeToken(model.source);
  const eligibility = model.eligibility?.eligible;

  return (
    <>
      <Surface variant="glass" className="mi-hero" aria-labelledby="mi-title">
        <div className="mi-hero-main">
          <p className="ds-kicker">{providerName(model.provider)}</p>
          <h1 id="mi-title">{model.model_name}</h1>
          <p className="mi-id"><code>{model.model_id}</code></p>
          <div className="mi-pills">
            <StatusPill tone={model.active ? 'success' : 'neutral'}>{model.active ? 'Active' : 'Inactive'}</StatusPill>
            <StatusPill tone="primary">{isApi(model) ? 'API inference model' : humanizeToken(model.entry_type)}</StatusPill>
            {isApi(model) && eligibility !== undefined ? (
              <StatusPill tone={eligibility ? 'success' : 'warning'}>{eligibility ? 'Routing-eligible' : 'Not routing-eligible'}</StatusPill>
            ) : null}
            <StatusPill>{CATEGORY_LABEL[model.primary_category ?? 'unclassified']}{model.category_kind && model.category_kind !== 'unclassified' && model.category_kind !== 'consumer_app' ? ` · ${KIND_LABEL[model.category_kind] ?? humanizeToken(model.category_kind)}` : ''}</StatusPill>
            <GenerationPill catalog={model.catalog} />
            <VerificationPill catalog={model.catalog} />
            {model.lifecycle_status && model.lifecycle_status.toLowerCase() !== (model.active ? 'active' : 'inactive') ? <StatusPill>{humanizeToken(model.lifecycle_status)}</StatusPill> : null}
          </div>
          {model.description ? <p className="mi-desc">{model.description}</p> : null}
          {model.classification_reason ? <p className="mi-desc" style={{ fontSize: '0.8125rem', opacity: 0.8 }}>Classified as {CATEGORY_LABEL[model.primary_category ?? 'unclassified']} ({model.classification_basis ?? 'unverified'}): {model.classification_reason}.</p> : null}
        </div>
        <div className="mi-hero-actions">
          <ButtonLink to="/route" variant="primary" leadingIcon={<Compass />}>Route a query</ButtonLink>
          <TutorialButton subject={{ modelId: model.model_id, provider: model.provider, name: model.model_name, url: model.external_url, description: model.description }} />
          {model.external_url ? (
            <a className="btn" data-variant="secondary" href={model.external_url} target="_blank" rel="noreferrer noopener">Open destination <ArrowUpRight aria-hidden="true" /></a>
          ) : null}
        </div>
      </Surface>

      <Surface className="mi-card" aria-labelledby="mi-metrics">
        <SectionHeader id="mi-metrics" level="h2" kicker="Metrics" title="What is known about this model"
          description="Each figure shows its source and date. A metric with no verified value says why; nothing is estimated to fill it." />
        {model.metrics ? (
          <>
            <p className="mx-summary"><strong>{model.metrics.available} of 6</strong> metrics have a recorded value.</p>
            <MetricList metrics={model.metrics} />
          </>
        ) : <p className="text-muted">The metric record could not be loaded. Reload the page to try again.</p>}
      </Surface>

      <Grid ratio="2-1" className="mi-body">
        <div className="mi-col">
          <Surface className="mi-card" aria-labelledby="mi-compat">
            <SectionHeader id="mi-compat" level="h2" kicker="Routing compatibility" title="What it can be routed for" />
            <div className="mi-tags">
              <div><p className="field-label">Capabilities</p><Chips items={model.capabilities} /></div>
              <div><p className="field-label">Supported tasks</p><Chips items={model.supported_tasks} /></div>
              <div><p className="field-label">Supported domains</p><Chips items={model.supported_domains} /></div>
            </div>
            <RegistryDetailBlock model={model} adminToken="" />
          </Surface>
        </div>

        <div className="mi-col">
          {model.catalog ? (
            <Surface className="mi-card" aria-labelledby="mi-life">
              <SectionHeader id="mi-life" level="h2" kicker="Lifecycle" title="Generation, access and sources" />
              <LifecycleBlock model={model} />
            </Surface>
          ) : null}
          <Surface className="mi-card" aria-labelledby="mi-specs">
            <SectionHeader id="mi-specs" level="h2" kicker="Specifications" title="Registry record" />
            <PropertyList items={[
              { label: 'Provider', value: providerName(model.provider) },
              { label: 'Entry type', value: humanizeToken(model.entry_type) },
              { label: 'Availability', value: model.availability ? humanizeToken(model.availability) : UNAVAILABLE },
              { label: 'Lifecycle', value: model.lifecycle_status ? humanizeToken(model.lifecycle_status) : UNAVAILABLE },
              { label: 'Data source', value: sourceLabel },
            ]} />
          </Surface>
          <Notice tone="info" icon={<Gauge />} title="How the router uses this record">
ER-PCR scores each request from task fit plus quality, reliability and risk (and any other objective you prioritise), using only rankable evidence; objectives without it are reported as gaps. This model has no fixed rank or fallback position: both come from each routing decision. No provider is contacted while this page is open.
          </Notice>
        </div>
      </Grid>
    </>
  );
}

/** One registry model found by the external sources: the same metric record, with every provider offering kept separate. */
function RegistryInspect({ registryKey }: { registryKey: string }) {
  const found = useAsync((signal) => getDiscoveredModel(registryKey, signal), [registryKey]);
  useRefresh(found.reload);
  const m = found.data?.entry ?? null;
  useDocumentTitle(m ? `${m.name} · Model` : 'Model');
  return (
    <Page className="mi-page">
      <nav aria-label="Breadcrumb" className="mi-crumbs">
        <Link to="/models"><ArrowLeft aria-hidden="true" /> Model pool</Link>
        <span aria-hidden="true">/</span>
        <span>{m?.name ?? 'Model'}</span>
      </nav>
      {!m ? (found.error ? <ErrorState title="Model record unavailable" message={found.error.message} hint={found.error.hint} onRetry={found.reload} />
        : <div className="mi-loading" role="status" aria-busy="true"><Layers aria-hidden="true" /> Loading model record…</div>) : (
        <>
          <Surface variant="glass" className="mi-hero" aria-labelledby="mi-title">
            <div className="mi-hero-main">
              <p className="ds-kicker">{m.developer}</p>
              <h1 id="mi-title">{m.name}</h1>
              <div className="mi-pills">
                <StatusPill tone={m.publication === 'published' ? 'success' : 'warning'}>{m.publication === 'published' ? 'Published' : m.publication === 'unmatched' ? m.verification : humanizeToken(m.publication)}</StatusPill>
                {m.publication !== 'unmatched' ? <StatusPill>{m.verification}</StatusPill> : null}
                <StatusPill tone={m.execution_verified ? 'success' : 'neutral'}>{m.execution_verified ? 'Execution verified' : m.executable ? 'Adapter and key set up, run not verified' : m.adapter_supported ? 'Adapter, no server key' : 'No adapter'}</StatusPill>
                <StatusPill tone={m.routing_candidate ? 'primary' : 'neutral'}>{m.routing_candidate ? 'Routing candidate' : 'Not a routing candidate'}</StatusPill>
              </div>
              {m.description ? <p className="mi-desc">{m.description}</p> : null}
              <p className="mi-desc">{m.routing_note}</p>
            </div>
            <div className="mi-hero-actions"><ButtonLink to="/route" variant="primary" leadingIcon={<Compass />}>Route a query</ButtonLink></div>
          </Surface>
          <Surface className="mi-card" aria-labelledby="mi-metrics">
            <SectionHeader id="mi-metrics" level="h2" kicker="Metrics" title="What is known about this model"
              description="Each figure shows its source and date. A metric with no verified value says why; nothing is estimated to fill it." />
            <p className="mx-summary"><strong>{m.metrics.available} of 6</strong> metrics have a recorded value.</p>
            <MetricList metrics={m.metrics} />
          </Surface>
          {m.dataset_results?.length ? (
            <Surface className="mi-card" aria-labelledby="mi-research">
              <SectionHeader id="mi-research" level="h2" kicker="Research benchmarks" title="Published results for this model"
                description="Historical results from research datasets. They are not current prices or live speeds." />
              <DatasetResults results={m.dataset_results} />
            </Surface>
          ) : null}
          <Surface className="mi-card" aria-labelledby="mi-spec">
            <SectionHeader id="mi-spec" level="h2" kicker="Specifications" title="Identity and capabilities" />
            <PropertyList items={[
              { label: 'Source identifiers', value: m.model_ids.map((i) => `${i.id} (${i.provider})`).join(', ') || UNAVAILABLE },
              { label: 'Sources', value: m.sources.map(humanizeToken).join(', ') },
              { label: 'Identity match', value: m.match_basis ?? 'No Artificial Analysis listing is linked' },
              { label: 'Input modalities', value: m.input_modalities.join(', ') || 'Not recorded' },
              { label: 'Output modalities', value: m.output_modalities.join(', ') || 'Not recorded' },
              { label: 'Listed capabilities', value: m.capabilities.map(humanizeToken).join(', ') || 'Not recorded' },
              { label: 'Availability', value: m.deprecated ? 'Deprecated' : humanizeToken(m.availability) },
              { label: 'Released', value: m.released_at ? `${m.released_at.slice(0, 10)}${m.released_at_kind && m.released_at_kind !== 'unknown' ? ` (${m.released_at_kind.replace(/_/g, ' ')})` : ''}` : 'Not recorded' },
              { label: 'Supported parameters', value: m.supported_parameters.join(', ') || 'Not recorded' },
              { label: 'Last observed', value: m.updated_at ?? 'Not recorded' },
            ]} />
            <p className="ds-section-desc">{found.data?.attribution}</p>
          </Surface>
        </>
      )}
    </Page>
  );
}

export function ModelInspect() {
  const [params] = useSearchParams();
  const registryKey = params.get('key');
  return registryKey ? <RegistryInspect registryKey={registryKey} /> : <PoolInspect />;
}

function PoolInspect() {
  const [params] = useSearchParams();
  const provider = params.get('provider') ?? '';
  const modelId = params.get('model') ?? '';
  const models = useAsync((signal) => listModels(signal), []);
  useRefresh(models.reload);
  const listed = (models.data ?? []).find((m) => m.model_id === modelId && (!provider || m.provider === provider)) ?? null;
  // A retired (superseded) model is not in the active list but must stay readable for history and earlier decisions.
  const historical = useAsync((signal) => getModelDetail(provider, modelId, signal), [provider, modelId],
    { enabled: !models.isInitialLoad && !listed && Boolean(provider && modelId) });
  const model = listed ?? historical.data?.entry ?? null;
  useDocumentTitle(model ? `${model.model_name} · Model` : 'Model');

  return (
    <Page className="mi-page">
      <nav aria-label="Breadcrumb" className="mi-crumbs">
        <Link to="/models"><ArrowLeft aria-hidden="true" /> Model pool</Link>
        <span aria-hidden="true">/</span>
        <span>{model?.model_name ?? 'Model'}</span>
      </nav>
      {models.isInitialLoad || (!listed && historical.isInitialLoad) ? (
        <div className="mi-loading" role="status" aria-busy="true"><Layers aria-hidden="true" /> Loading model record…</div>
      ) : models.error ? (
        <ErrorState title="Model record unavailable" message={models.error.message} hint={models.error.hint} onRetry={models.reload} />
      ) : model ? (
        <Inspect model={model} />
      ) : (
        <EmptyState
          icon={<ShieldCheck />} title="Model not found"
          description="This model is not in the registry. It may have been removed or renamed."
          action={<ButtonLink to="/models" variant="secondary">Back to model pool</ButtonLink>}
        />
      )}
    </Page>
  );
}
