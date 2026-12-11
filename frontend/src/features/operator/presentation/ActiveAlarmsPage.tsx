import React, { useEffect, useState } from 'react';
import type { OperatorDecisionLogItem } from '../../../core/models/workspace';
import { useOperatorStore } from '../../../core/store/useOperatorStore';
import { useUiStore } from '../../../core/store/useUiStore';
import { DataTable } from '../../../shared/components/DataTable';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { operatorRepository } from '../data/operatorRepository';
import { AlertPanel } from './AlertPanel';
import { LiveEvaluationPanel, SealedEvaluationHistoryCard } from './LiveEvaluationPanel';

export const ActiveAlarmsPage: React.FC = () => {
  const opState = useOperatorStore((s) => s.opState);
  const showToast = useUiStore((s) => s.showToast);
  const [persistedLogs, setPersistedLogs] = useState<OperatorDecisionLogItem[]>([]);

  useEffect(() => {
    if (opState.decision === 'Awaiting') {
      showToast('Compressor deviation on APU-TRN-01 (TP2 7.10 bar, DV_pressure 1.70 bar) awaits review.', {
        tone: 'alert',
        title: 'Active Deviation · APU-TRN-01',
      });
    }
    void operatorRepository
      .getDecisionsLog()
      .then(setPersistedLogs)
      .catch(() => {
        // Offline/mock fallback already covered locally
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const statusLabel = {
    Awaiting: 'Awaiting decision',
    ServiceRequested: 'Service request raised',
    Dismissed: 'Alert dismissed',
  }[opState.decision];

  const alarmRows: React.ReactNode[][] = [
    ...((opState.decision === 'Awaiting' || persistedLogs.length === 0)
      ? [
          [
            'Active Episode · Window #4',
            'APU-TRN-01',
            'LOADED TP2 7.10 bar (<7.5) & DV_pressure 1.70 bar',
            <StatusTag key="lvl2" label="Level 2" tone="redtag" />,
            <StatusTag
              key="1"
              label={statusLabel}
              tone={opState.decision === 'Awaiting' ? 'amber' : 'green'}
            />,
          ],
        ]
      : []),
    ...persistedLogs.map((log, i) => [
      log.time.slice(0, 19).replace('T', ' '),
      log.asset,
      log.observed,
      <StatusTag key={`sev-${i}`} label="Logged" tone="blue" />,
      <StatusTag key={`dec-${i}`} label={log.decision} tone="green" />,
    ]),
  ];

  return (
    <>
      <PageHeader
        eyebrow="ALERT MANAGEMENT"
        title="Active in-cab alerts"
        subtitle="Observed conditions, Lotew's evaluation, your decision and confirmed execution are shown separately."
      />

      <div style={{ marginBottom: 16 }}>
        <AlertPanel />
      </div>

      <div style={{ marginBottom: 16 }}>
        <LiveEvaluationPanel showHistory={false} />
      </div>

      <div style={{ marginBottom: 16 }}>
        <SealedEvaluationHistoryCard />
      </div>

      <SectionCard title="Alarm & decision history log">
        <DataTable
          headers={['Time', 'Asset', 'Alert description', 'Severity', 'Operator decision']}
          rows={alarmRows}
        />
      </SectionCard>
    </>
  );
};
