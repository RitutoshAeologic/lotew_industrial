import React, { useEffect, useState } from 'react';
import type { OperatorHistoryItem } from '../../../core/models/workspace';
import { useOperatorStore } from '../../../core/store/useOperatorStore';
import { useUiStore } from '../../../core/store/useUiStore';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { operatorRepository } from '../data/operatorRepository';

export const ActivityHistoryPage: React.FC = () => {
  const opState = useOperatorStore((s) => s.opState);
  const liveSet = useOperatorStore((s) => s.liveSet);
  const showToast = useUiStore((s) => s.showToast);

  const [apiHistory, setApiHistory] = useState<OperatorHistoryItem[]>([]);

  useEffect(() => {
    void operatorRepository
      .getHistoryTimeline()
      .then(setApiHistory)
      .catch((err) => {
        showToast(
          err instanceof Error ? err.message : 'Unable to fetch activity timeline.',
          'alert'
        );
      });
  }, [showToast]);

  const items: Array<{ title: string; detail: string; time?: string }> = [];
  if (opState.outcome) {
    items.push({ title: 'Outcome recorded', detail: opState.outcome });
  }
  if (opState.exec) {
    items.push({ title: 'Execution confirmed', detail: opState.exec });
  }
  if (opState.decision !== 'Awaiting') {
    const label =
      opState.decision === 'ServiceRequested'
        ? `Service request ${opState.wo} raised. Execution not confirmed at this time.`
        : 'Alert dismissed.';
    items.push({ title: 'Operator decision recorded', detail: `${label} (${opState.decidedAt})` });
  }
  if (liveSet.cycle === 1812) {
    items.push({
      title: 'New evaluations issued after new evidence',
      detail:
        'Independent inspection report added. Three new records issued at cycle 1812. Earlier records kept.',
    });
  }

  apiHistory.forEach((h) => {
    items.push({ title: h.title, detail: h.detail, time: h.timestamp });
  });

  if (apiHistory.length === 0) {
    items.push({
      title: 'Lotew evaluation issued',
      detail: 'Three evaluations at cycle 1811: Inspection, Replacement, Operation Continue.',
    });
    items.push({
      title: 'Level 2 in-cab alarm delivered',
      detail: 'PS1 145.0 bar (-6.5%), FS1 -8.8% (observed)',
    });
    items.push({
      title: 'Handover measurements recorded',
      detail: 'EX-204 · cycle 1665 (recorded measurements, not a certification)',
    });
  }

  return (
    <>
      <PageHeader
        eyebrow="ACTIVITY HISTORY"
        title="Operator activity"
        subtitle="A timeline of alarms, evaluations, decisions and confirmed events synced from Supabase."
      />

      <SectionCard title="Recent activity timeline">
        <div className="timeline">
          {items.map((item, idx) => (
            <div key={idx} className="event">
              <b>{item.title}</b>
              <p>{item.detail}</p>
              {item.time ? (
                <small className="muted" style={{ display: 'block', marginTop: '2px' }}>
                  {item.time}
                </small>
              ) : null}
            </div>
          ))}
        </div>
      </SectionCard>
    </>
  );
};
