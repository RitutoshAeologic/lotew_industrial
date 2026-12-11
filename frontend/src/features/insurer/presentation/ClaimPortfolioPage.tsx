import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import type { DecisionRecord8Field } from '../../../core/models/authority';
import type { ClaimItem } from '../../../core/models/workspace';
import { useUiStore } from '../../../core/store/useUiStore';
import { DataTable } from '../../../shared/components/DataTable';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatCard } from '../../../shared/components/StatCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { insurerRepository } from '../data/insurerRepository';

export const ClaimPortfolioPage: React.FC = () => {
  const navigate = useNavigate();
  const showToast = useUiStore((s) => s.showToast);
  const [claims, setClaims] = useState<ClaimItem[]>([]);
  const [liveRecords, setLiveRecords] = useState<DecisionRecord8Field[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    void Promise.all([insurerRepository.getClaims(), insurerRepository.getRecords()])
      .then(([cs, recs]) => {
        setClaims(cs);
        setLiveRecords(recs);
      })
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to load insurer portfolio.', 'alert');
      })
      .finally(() => setLoading(false));
  }, [showToast]);

  return (
    <>
      <PageHeader
        eyebrow="TRANSIT EQUIPMENT INSURER · EPISODE PORTFOLIO"
        title="Incident & Claim portfolio"
        subtitle="Read-only access to MetroPT-3 evidence, episode replay and decision records. Underwriting decisions remain independent."
      />

      <div className="stats">
        <StatCard label="Claims listed" value={claims.length} subtext="Synced from claims table" loading={loading} />
        <StatCard
          label="Lotew evaluations"
          value={liveRecords.length}
          subtext="Sealed backend records"
          loading={loading}
        />
        <StatCard label="Hash chains" value={1} subtext="Live SHA-256 ledger" loading={loading} />
        <StatCard label="Role boundary" value="Read-Only" subtext="Cannot edit Lotew records" />
      </div>

      <SectionCard title="Assigned claims">
        <DataTable
          loading={loading}
          skeletonRows={3}
          headers={[
            'Claim ID',
            'Asset',
            'Incident Window',
            'Assigned Insurer',
            'Component / dispute',
            'Amount (USD)',
            'Status',
            'Replay',
          ]}
          rows={claims.map((c) => [
            <span key={`${c.claim_id}-id`} className="hash-cell">
              {c.claim_id}
            </span>,
            <b key={`${c.claim_id}-a`}>{c.asset_id}</b>,
            <span key={`${c.claim_id}-w`} className="small mono">
              {c.incident_start_time ? c.incident_start_time.slice(0, 10) : 'Curated'} →{' '}
              {c.incident_end_time ? c.incident_end_time.slice(0, 10) : 'Episode'}
            </span>,
            <span key={`${c.claim_id}-ins`} className="small">
              {c.assigned_insurer_name || c.assigned_insurer_id || 'Unassigned'}
            </span>,
            c.component,
            `$${c.amount_demo_usd.toLocaleString()}`,
            <StatusTag
              key={`${c.claim_id}-st`}
              label={c.status}
              tone={c.status.toLowerCase().includes('ready') ? 'green' : 'amber'}
            />,
            <button
              key={`${c.claim_id}-btn`}
              type="button"
              className="btn primary sm"
              onClick={() => navigate(`/insurer/replay?claim_id=${encodeURIComponent(c.claim_id)}`)}
            >
              Open Replay →
            </button>,
          ])}
        />
      </SectionCard>
    </>
  );
};
