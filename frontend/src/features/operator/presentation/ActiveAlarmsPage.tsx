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
import { LiveEvaluationPanel } from './LiveEvaluationPanel';

export const ActiveAlarmsPage: React.FC = () => {
  const opState = useOperatorStore((s) => s.opState);
  const showToast = useUiStore((s) => s.showToast);
  const [persistedLogs, setPersistedLogs] = useState<OperatorDecisionLogItem[]>([]);

  useEffect(() => {
    if (opState.decision === 'Awaiting') {
      showToast('Level 2 hydraulic alarm on EX-204 (PS1 145.0 bar) awaits operator review.', {
        tone: 'alert',
        title: 'Active Level 2 Alert · EX-204',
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
    [
      'Live · cycle 1811',
      'EX-204',
      'PS1 below 146 bar (observed)',
      <StatusTag key="lvl2" label="Level 2" tone="redtag" />,
      <StatusTag
        key="1"
        label={statusLabel}
        tone={opState.decision === 'Awaiting' ? 'amber' : 'green'}
      />,
    ],
    ...persistedLogs.map((log, i) => [
      log.time.slice(0, 19).replace('T', ' '),
      log.asset,
      log.observed,
      <StatusTag key={`sev-${i}`} label="Logged" tone="blue" />,
      <StatusTag key={`dec-${i}`} label={log.decision} tone="green" />,
    ]),
    [
      'Earlier · baseline',
      'EX-117',
      'TS1 38 °C (observed)',
      <StatusTag key="lvl1" label="Level 1" tone="blue" />,
      <StatusTag key="2" label="Acknowledged" tone="green" />,
    ],
  ];

  return (
    <>
      <PageHeader
        eyebrow="ALERT MANAGEMENT"
        title="Active in-cab alerts"
        subtitle="Observed conditions, Lotew's evaluation, your decision and confirmed execution are shown separately."
      />

      <AlertPanel />
      <LiveEvaluationPanel />

      <SectionCard title="Alarm & decision history log">
        <DataTable
          headers={['Time', 'Asset', 'Alert description', 'Severity', 'Operator decision']}
          rows={alarmRows}
        />
      </SectionCard>
    </>
  );
};
