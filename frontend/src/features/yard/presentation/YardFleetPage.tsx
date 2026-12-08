import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import type { AssetItem, ClaimItem } from '../../../core/models/workspace';
import { useLedgerStore } from '../../../core/store/useLedgerStore';
import { useUiStore } from '../../../core/store/useUiStore';
import { Callout } from '../../../shared/components/Callout';
import { DataTable } from '../../../shared/components/DataTable';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatCard } from '../../../shared/components/StatCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { yardRepository } from '../data/yardRepository';

export const YardFleetPage: React.FC = () => {
  const navigate = useNavigate();
  const showToast = useUiStore((s) => s.showToast);
  const registryVersion = useUiStore((s) => s.registryVersion);
  const chainA = useLedgerStore((s) => s.ledger.A || []);
  const recordsCount = chainA.filter((e) => e.entry_type === 'decision_record').length;

  const [assets, setAssets] = useState<AssetItem[]>([]);
  const [claims, setClaims] = useState<ClaimItem[]>([]);

  useEffect(() => {
    void Promise.all([yardRepository.getYardAssets(), yardRepository.getClaims()])
      .then(([as, cs]) => {
        setAssets(as);
        setClaims(cs);
      })
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to load yard fleet.', 'alert');
      });
  }, [registryVersion, showToast]);

  const readyCount = assets.filter((a) =>
    ['Active', 'OPERATIONAL', 'Ready', 'On rent'].includes(a.status)
  ).length;
  const attentionCount = assets.filter(
    (a) =>
      a.status.toLowerCase().includes('due') ||
      a.status.toLowerCase().includes('claim') ||
      a.status.toLowerCase().includes('review')
  ).length;

  const toneFor = (status: string) =>
    status.toLowerCase().includes('due') || status.toLowerCase().includes('claim')
      ? 'amber'
      : status.toLowerCase().includes('operation') || status.toLowerCase().includes('rent')
        ? 'blue'
        : 'green';

  return (
    <>
      <PageHeader
        eyebrow="METRO DO PORTO · ASSET OWNER"
        title="Fleet overview"
        subtitle="Monitor rail compressor units, commissioning baselines and Two-Stage BL-v2 verification."
        action={
          <button
            type="button"
            className="btn primary"
            onClick={() => navigate('/yard/baseline')}
          >
            View handover measurements
          </button>
        }
      />

      <div className="stats">
        <StatCard label="Fleet assets" value={assets.length} subtext="Synced from registry" />
        <StatCard label="Active / operational" value={readyCount} subtext="Ready or deployed" />
        <StatCard label="Open claims" value={claims.length} subtext={`${attentionCount} assets flagged`} />
        <StatCard label="Decision records visible" value={recordsCount} subtext="Chain A" />
      </div>

      <SectionCard title="Fleet condition">
        <DataTable
          headers={['Asset', 'Tenant', 'Type', 'Components', 'Status']}
          rows={assets.map((a) => [
            <b key={`${a.asset_id}-id`}>{a.asset_id}</b>,
            a.tenant,
            a.type,
            a.components.join(', '),
            <StatusTag key={`${a.asset_id}-s`} label={a.status} tone={toneFor(a.status)} />,
          ])}
        />
      </SectionCard>

      <SectionCard title="Your workspace">
        <div className="row">
          <div>
            <b>Recorded handover measurements</b>
            <span className="muted">
              What was observed, under which conditions, and which handover decision it supported
            </span>
          </div>
          <a className="link-action" onClick={() => navigate('/yard/baseline')}>
            Review →
          </a>
        </div>
        <div className="row">
          <div>
            <b>Decision records</b>
            <span className="muted">Lotew evaluations for your assets</span>
          </div>
          <a className="link-action" onClick={() => navigate('/yard/records')}>
            Open records →
          </a>
        </div>
        <Callout>
          Historical evidence and issued records are never overwritten. Later facts are added as
          linked entries.
        </Callout>
      </SectionCard>
    </>
  );
};
