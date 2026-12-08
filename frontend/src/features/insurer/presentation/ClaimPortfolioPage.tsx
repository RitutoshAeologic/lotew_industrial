import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import type { DecisionRecord8Field } from '../../../core/models/authority';
import type { ClaimItem } from '../../../core/models/workspace';
import { useLedgerStore } from '../../../core/store/useLedgerStore';
import { useUiStore } from '../../../core/store/useUiStore';
import { Callout } from '../../../shared/components/Callout';
import { DataTable } from '../../../shared/components/DataTable';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatCard } from '../../../shared/components/StatCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { insurerRepository } from '../data/insurerRepository';

export const ClaimPortfolioPage: React.FC = () => {
  const navigate = useNavigate();
  const showToast = useUiStore((s) => s.showToast);
  const ledger = useLedgerStore((s) => s.ledger);
  const [claims, setClaims] = useState<ClaimItem[]>([]);
  const [liveRecords, setLiveRecords] = useState<DecisionRecord8Field[]>([]);

  useEffect(() => {
    void Promise.all([insurerRepository.getClaims(), insurerRepository.getRecords()])
      .then(([cs, recs]) => {
        setClaims(cs);
        setLiveRecords(recs);
      })
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to load insurer portfolio.', 'alert');
      });
  }, [showToast]);

  const chainEvaluations = ['A', 'A2', 'B', 'C'].reduce(
    (sum, c) => sum + (ledger[c] || []).filter((e) => e.entry_type === 'decision_record').length,
    0
  );

  return (
    <>
      <PageHeader
        eyebrow="TRANSIT EQUIPMENT INSURER · EPISODE PORTFOLIO"
        title="Incident & Claim portfolio"
        subtitle="Read-only access to MetroPT-3 evidence, episode replay and decision records. Underwriting decisions remain independent."
      />

      <div className="stats">
        <StatCard label="Claims listed" value={claims.length} subtext="Synced from claims table" />
        <StatCard
          label="Lotew evaluations"
          value={chainEvaluations + liveRecords.length}
          subtext={`${liveRecords.length} live + ${chainEvaluations} scenario records`}
        />
        <StatCard label="Hash chains" value={5} subtext="Verifiable on Verify screen" />
        <StatCard label="Role boundary" value="Read-Only" subtext="Cannot edit Lotew records" />
      </div>

      <SectionCard title="Assigned claims">
        <DataTable
          headers={[
            'Claim ID',
            'Asset',
            'Contractor',
            'Component / dispute',
            'Amount (USD)',
            'Status / Replay',
          ]}
          rows={claims.map((c, idx) => [
            <span key={`${c.claim_id}-id`} className="hash-cell">
              {c.claim_id}
            </span>,
            <b key={`${c.claim_id}-a`}>{c.asset_id}</b>,
            c.rental_party,
            c.component,
            `$${c.amount_demo_usd.toLocaleString()}`,
            idx === 0 ? (
              <button
                key={c.claim_id}
                type="button"
                className="btn primary sm"
                onClick={() => navigate('/insurer/replay')}
              >
                Open retrospective replay →
              </button>
            ) : (
              <StatusTag
                key={c.claim_id}
                label={c.status}
                tone={c.status.toLowerCase().includes('ready') ? 'green' : 'amber'}
              />
            ),
          ])}
        />
      </SectionCard>

      <Callout>
        Lotew evaluates whether the evidence available at a given time justified the operational
        action under review. It does not decide claims. Your own determination is recorded
        separately and never changes a Lotew record.
      </Callout>
    </>
  );
};
