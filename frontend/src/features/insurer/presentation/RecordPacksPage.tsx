import React, { useEffect, useState } from 'react';
import { CHAIN_LABELS, VISIBLE_CHAINS_BY_ROLE } from '../../../core/constants/appConstants';
import type { DecisionRecord8Field } from '../../../core/models/authority';
import { useLedgerStore } from '../../../core/store/useLedgerStore';
import { useUiStore } from '../../../core/store/useUiStore';
import { Callout } from '../../../shared/components/Callout';
import { PageHeader } from '../../../shared/components/PageHeader';
import { RecordsTable } from '../../../shared/components/RecordsTable';
import { SectionCard } from '../../../shared/components/SectionCard';
import { insurerRepository } from '../data/insurerRepository';

export const RecordPacksPage: React.FC = () => {
  const recChain = useLedgerStore((s) => s.selectedRecordChain);
  const setRecChain = useLedgerStore((s) => s.setSelectedRecordChain);
  const showToast = useUiStore((s) => s.showToast);

  const [liveRecords, setLiveRecords] = useState<DecisionRecord8Field[]>([]);
  const availableChains = [...VISIBLE_CHAINS_BY_ROLE.insurer, 'LIVE_API'];

  useEffect(() => {
    void insurerRepository
      .getRecords()
      .then(setLiveRecords)
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to fetch backend records.', 'alert');
      });
  }, [showToast]);

  const showLiveOnly = recChain === 'LIVE_API';

  return (
    <>
      <PageHeader
        eyebrow="DECISION RECORD PACKS"
        title="Decision records & export"
        subtitle="Open a record to see its eight fields, or export exactly the record you choose."
      />

      <SectionCard title="Available records">
        <div style={{ marginBottom: '10px' }}>
          <label htmlFor="recordChainSelect" className="small muted" style={{ marginRight: '8px' }}>
            Chain:
          </label>
          <select
            id="recordChainSelect"
            value={recChain}
            onChange={(e) => setRecChain(e.target.value)}
            style={{
              padding: '6px 10px',
              borderRadius: '6px',
              border: '1px solid var(--border)',
              fontSize: '12px',
            }}
          >
            {availableChains.map((c) => (
              <option key={c} value={c}>
                {c === 'LIVE_API'
                  ? `LIVE_API · Live Backend Sealed Records (${liveRecords.length})`
                  : CHAIN_LABELS[c]}
              </option>
            ))}
          </select>
        </div>

        <RecordsTable
          chains={showLiveOnly ? [] : [recChain]}
          liveRecords={showLiveOnly || recChain === 'LIVE' ? liveRecords : []}
        />

        <div style={{ marginTop: '10px' }}>
          <Callout>
            Each export contains the single record you chose, its position in the chain, its hash
            and the previous hash. It can be checked on the Verify integrity screen.
          </Callout>
        </div>
      </SectionCard>
    </>
  );
};
