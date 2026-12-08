import React, { useEffect, useState } from 'react';
import { VISIBLE_CHAINS_BY_ROLE } from '../../../core/constants/appConstants';
import type { DecisionRecord8Field } from '../../../core/models/authority';
import type { OperatorDecisionLogItem } from '../../../core/models/workspace';
import { useOperatorStore } from '../../../core/store/useOperatorStore';
import { useUiStore } from '../../../core/store/useUiStore';
import { Callout } from '../../../shared/components/Callout';
import { DataTable } from '../../../shared/components/DataTable';
import { PageHeader } from '../../../shared/components/PageHeader';
import { RecordsTable } from '../../../shared/components/RecordsTable';
import { SectionCard } from '../../../shared/components/SectionCard';
import { insurerRepository } from '../../insurer/data/insurerRepository';
import { operatorRepository } from '../data/operatorRepository';

export const OperationalDecisionsPage: React.FC = () => {
  const localDecisions = useOperatorStore((s) => s.operatorDecisions);
  const showToast = useUiStore((s) => s.showToast);

  const [apiDecisions, setApiDecisions] = useState<OperatorDecisionLogItem[]>([]);
  const [liveRecords, setLiveRecords] = useState<DecisionRecord8Field[]>([]);

  useEffect(() => {
    void Promise.all([operatorRepository.getDecisionsLog(), insurerRepository.getRecords()])
      .then(([decs, recs]) => {
        setApiDecisions(decs);
        setLiveRecords(recs);
      })
      .catch((err) => {
        showToast(
          err instanceof Error ? err.message : 'Unable to sync operator decisions.',
          'alert'
        );
      });
  }, [showToast]);

  const combinedDecisions: OperatorDecisionLogItem[] = [
    ...localDecisions,
    ...apiDecisions.filter(
      (apiItem) =>
        !localDecisions.some(
          (loc) => loc.asset === apiItem.asset && loc.decision.includes(apiItem.decision)
        )
    ),
  ];

  return (
    <>
      <PageHeader
        eyebrow="OPERATIONAL LOG"
        title="Operational decisions"
        subtitle="Who decided what, what Lotew's evaluation said at the time, and what is confirmed afterwards."
      />

      <SectionCard title="Operator decision log">
        <DataTable
          headers={[
            'Time',
            'Asset',
            'Observed condition',
            'Lotew verdict (action)',
            'Operator decision',
            'Decision owner',
            'Execution',
            'Outcome',
          ]}
          rows={combinedDecisions.map((r) => [
            r.time,
            r.asset,
            r.observed,
            r.verdict,
            r.decision,
            r.owner,
            r.exec,
            r.outcome,
          ])}
        />
      </SectionCard>

      <SectionCard title="Your Lotew decision records · live workspace & ledger">
        <RecordsTable chains={VISIBLE_CHAINS_BY_ROLE.operator} liveRecords={liveRecords} />
        <div style={{ marginTop: '10px' }}>
          <Callout>
            Records never change. Your decision, its execution and its outcome appear as linked
            events under the record they relate to.
          </Callout>
        </div>
      </SectionCard>
    </>
  );
};
