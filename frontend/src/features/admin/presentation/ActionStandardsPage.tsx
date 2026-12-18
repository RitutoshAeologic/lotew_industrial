import React, { useEffect, useState } from 'react';
import { ILLUSTRATIVE_STANDARD_ROWS } from '../../../core/constants/appConstants';
import type { ActionStandardRule, ProposedActionType } from '../../../core/models/authority';
import { useUiStore } from '../../../core/store/useUiStore';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { adminRepository } from '../data/adminRepository';

export const ActionStandardsPage: React.FC = () => {
  const showToast = useUiStore((s) => s.showToast);
  const [backendStandards, setBackendStandards] = useState<
    Record<ProposedActionType, ActionStandardRule> | null
  >(null);

  useEffect(() => {
    void adminRepository
      .getStandards()
      .then((res) => {
        setBackendStandards(res.standards);
      })
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to load action standards.', 'alert');
      });
  }, [showToast]);

  const keys: ProposedActionType[] = [
    'INSPECT_COMPRESSOR',
    'CONTINUE_OPERATION',
    'POST_REPAIR_RESTART',
    'ISOLATE_OR_REPAIR',
  ];

  const cards = ILLUSTRATIVE_STANDARD_ROWS.map((row, idx) => {
    const rule = backendStandards?.[keys[idx]];
    const title = row[0].replace(/\s*\([^)]*\)\s*$/, '').trim();
    return {
      title,
      standardId: rule ? `${rule.standard_id} · v${rule.version}` : row[1],
      ttlLabel: rule ? `TTL ${rule.freshness_ttl_seconds}s` : row[4],
      requiresInspection: rule ? rule.requires_independent_inspection : idx >= 2,
      channels: rule?.required_channels || [],
      requiredEvidence: row[2],
      alternatives: row[3],
      waitCondition: row[6],
      blocksAct: row[7],
    };
  });

  return (
    <>
      <PageHeader
        eyebrow="AUTHORITY CONFIGURATION"
        title="Actions & standards"
        subtitle="Engine-enforced standards per proposed action: required evidence, TTL freshness, and safety blockers."
        action={<StatusTag label="Read-Only · Engine Enforced" tone="blue" />}
      />

      <SectionCard
        title="Versioned action standards"
        extra={<StatusTag label="4 Active Rules" tone="green" />}
      >
        <div className="standards-grid">
          {cards.map((c, idx) => (
            <div key={`std-card-${idx}`} className="standard-card">
              <div className="standard-card-head">
                <div>
                  <b style={{ fontSize: 15, display: 'block' }}>{c.title}</b>
                  <span className="small muted mono">{c.standardId}</span>
                </div>
                <div className="standard-meta-row">
                  <StatusTag label={c.ttlLabel} tone="blue" />
                  <StatusTag
                    label={c.requiresInspection ? 'Inspection Required' : 'No Independent Inspection'}
                    tone={c.requiresInspection ? 'amber' : ''}
                  />
                </div>
              </div>

              {c.channels.length > 0 ? (
                <div className="standard-chips">
                  <span className="standard-detail-label" style={{ marginRight: 4 }}>
                    Channels:
                  </span>
                  {c.channels.map((ch) => (
                    <span key={ch} className="standard-chip">
                      {ch}
                    </span>
                  ))}
                </div>
              ) : null}

              <div className="standard-detail-grid">
                <div className="standard-detail-item">
                  <span className="standard-detail-label">Required Evidence</span>
                  <span>{c.requiredEvidence}</span>
                </div>
                <div className="standard-detail-item">
                  <span className="standard-detail-label">Alternatives</span>
                  <span>{c.alternatives}</span>
                </div>
                <div className="standard-detail-item">
                  <span className="standard-detail-label">WAIT Condition</span>
                  <span>{c.waitCondition}</span>
                </div>
                <div className="standard-detail-item">
                  <span className="standard-detail-label">Blocks ACT</span>
                  <span>{c.blocksAct}</span>
                </div>
              </div>
            </div>
          ))}
        </div>
      </SectionCard>
    </>
  );
};
