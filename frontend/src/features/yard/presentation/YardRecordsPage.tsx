import React, { useEffect, useState } from 'react';
import { VISIBLE_CHAINS_BY_ROLE } from '../../../core/constants/appConstants';
import type { DecisionRecord8Field } from '../../../core/models/authority';
import { useUiStore } from '../../../core/store/useUiStore';
import { PageHeader } from '../../../shared/components/PageHeader';
import { RecordsTable } from '../../../shared/components/RecordsTable';
import { SectionCard } from '../../../shared/components/SectionCard';
import { insurerRepository } from '../../insurer/data/insurerRepository';

export const YardRecordsPage: React.FC = () => {
  const showToast = useUiStore((s) => s.showToast);
  const [liveRecords, setLiveRecords] = useState<DecisionRecord8Field[]>([]);

  useEffect(() => {
    void insurerRepository
      .getRecords()
      .then(setLiveRecords)
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to fetch live records.', 'alert');
      });
  }, [showToast]);

  return (
    <>
      <PageHeader
        eyebrow="DECISION RECORDS"
        title="Decision records"
        subtitle="Lotew evaluations associated with your assets. Open a record to see its eight fields and linked events."
      />

      <SectionCard title="Asset decision history & live sealed records">
        <RecordsTable chains={liveRecords.length > 0 ? [] : VISIBLE_CHAINS_BY_ROLE.yard} liveRecords={liveRecords} />
      </SectionCard>
    </>
  );
};
