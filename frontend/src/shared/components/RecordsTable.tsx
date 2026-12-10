import React from 'react';
import type {
  DecisionRecord8Field,
  DemoDecisionRecord,
  DemoLedgerEntry,
} from '../../core/models/authority';
import { useLedgerStore } from '../../core/store/useLedgerStore';
import { useUiStore } from '../../core/store/useUiStore';
import {
  exportDemoRecordAsJson,
  mapBackendRecordToDemoEntry,
} from '../../core/utils/exportRecord';
import { DataTable } from './DataTable';
import { VerdictTag } from './StatusTag';

interface RecordsTableProps {
  chains: string[];
  liveRecords?: DecisionRecord8Field[];
}

export const RecordsTable: React.FC<RecordsTableProps> = ({ chains, liveRecords = [] }) => {
  const ledger = useLedgerStore((s) => s.ledger);
  const openRecordModal = useUiStore((s) => s.openRecordModal);
  const showToast = useUiStore((s) => s.showToast);

  const rows: React.ReactNode[][] = [];
  const seenIds = new Set<string>();

  chains.forEach((chainId) => {
    const entries: DemoLedgerEntry[] = ledger[chainId] || [];
    entries.forEach((entry) => {
      if (entry.entry_type !== 'decision_record') return;
      const rec: DemoDecisionRecord = entry;
      seenIds.add(rec.record_id);
      rows.push([
        <span key={`${rec.record_id}-id`} className="hash-cell">
          {rec.record_id}
        </span>,
        rec.proposed_action,
        <VerdictTag key={`${rec.record_id}-verdict`} verdict={rec.verdict} />,
        rec.required_standard.split(' (')[0],
        rec.decision_owner.operational_owner,
        rec.later_outcome,
        rec.metadata.evaluation_time.split(' (')[0],
        chainId,
        <div key={`${rec.record_id}-acts`} className="actions">
          <button
            type="button"
            className="btn sm"
            onClick={() => openRecordModal(chainId, rec)}
          >
            Open
          </button>
          <button
            type="button"
            className="btn primary sm"
            onClick={() => exportDemoRecordAsJson(chainId, rec.record_id, showToast, rec)}
          >
            Export JSON
          </button>
        </div>,
      ]);
    });
  });

  liveRecords.forEach((backendRec) => {
    if (seenIds.has(backendRec.record_id)) return;
    seenIds.add(backendRec.record_id);
    const mapped = mapBackendRecordToDemoEntry(backendRec);
    rows.push([
      <span key={`${mapped.record_id}-live-id`} className="hash-cell">
        {mapped.record_id}
      </span>,
      mapped.proposed_action,
      <VerdictTag key={`${mapped.record_id}-live-verdict`} verdict={mapped.verdict} />,
      mapped.required_standard,
      mapped.decision_owner.operational_owner,
      mapped.later_outcome,
      mapped.metadata.evaluation_time.slice(0, 19).replace('T', ' '),
      'LIVE_API',
      <div key={`${mapped.record_id}-live-acts`} className="actions">
        <button
          type="button"
          className="btn sm"
          onClick={() => openRecordModal('LIVE_API', mapped, backendRec)}
        >
          Open
        </button>
        <button
          type="button"
          className="btn primary sm"
          onClick={() =>
            exportDemoRecordAsJson('LIVE_API', mapped.record_id, showToast, mapped, backendRec)
          }
        >
          Export JSON
        </button>
      </div>,
    ]);
  });

  return (
    <DataTable
      headers={[
        'Record ID',
        'Proposed action',
        'Lotew verdict',
        'Standard',
        'Decision owner',
        'Later outcome',
        'Evaluated at',
        'Chain',
        'Actions',
      ]}
      rows={rows}
    />
  );
};
