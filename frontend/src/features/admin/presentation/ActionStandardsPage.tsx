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

  const rows = ILLUSTRATIVE_STANDARD_ROWS.map((row, idx) => {
    const keys: ProposedActionType[] = [
      'INSPECT_COMPRESSOR',
      'CONTINUE_OPERATION',
      'POST_REPAIR_RESTART',
      'ISOLATE_OR_REPAIR',
    ];
    const rule = backendStandards?.[keys[idx]];
    if (!rule) return row;
    return [
      row[0],
      `${rule.standard_id} v${rule.version}`,
      row[2],
      row[3],
      `Channels [${rule.required_channels.join(', ')}] · TTL ${rule.freshness_ttl_seconds}s`,
      rule.requires_independent_inspection ? 'Mandatory distinct provenance_group' : 'Not required',
      row[6],
      row[7],
    ];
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
        extra={<StatusTag label="PROVISIONAL_ILLUSTRATIVE" tone="amber" />}
      >
        <div className="standards-grid">
          {rows.map((r, idx) => (
            <div key={`std-card-${idx}`} className="standard-card">
              <div className="standard-card-head">
                <div>
                  <b style={{ fontSize: 15 }}>{r[0]}</b>
                  <div className="small muted mono">{r[1]}</div>
                </div>
                <StatusTag label="Active Rule" tone="amber" />
              </div>
              <div className="small">
                <b>Required Evidence:</b> {r[2]}
              </div>
              <div className="small">
                <b>Acceptable Alternatives:</b> {r[3]}
              </div>
              <div className="standard-chips">
                <span className="standard-chip">{r[4]}</span>
                <span className="standard-chip">{r[5]}</span>
              </div>
              <div className="small muted">
                <b>Timing / WAIT:</b> {r[6]}
              </div>
              <div className="small muted">
                <b>Blocks ACT:</b> {r[7]}
              </div>
            </div>
          ))}
        </div>
      </SectionCard>
    </>
  );
};
