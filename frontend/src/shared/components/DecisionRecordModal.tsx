import React from 'react';
import { CHAIN_LABELS } from '../../core/constants/appConstants';
import type { DemoLinkedEvent } from '../../core/models/authority';
import { useLedgerStore } from '../../core/store/useLedgerStore';
import { useUiStore } from '../../core/store/useUiStore';
import { exportDemoRecordAsJson } from '../../core/utils/exportRecord';
import { VerdictTag } from './StatusTag';

export const DecisionRecordModal: React.FC = () => {
  const modalRecord = useUiStore((s) => s.modalRecord);
  const closeRecordModal = useUiStore((s) => s.closeRecordModal);
  const showToast = useUiStore((s) => s.showToast);
  const ledger = useLedgerStore((s) => s.ledger);

  if (!modalRecord || modalRecord.entry.entry_type !== 'decision_record') {
    return null;
  }

  const { chain, entry } = modalRecord;
  const linkedEvents = (ledger[chain] || []).filter(
    (e): e is DemoLinkedEvent =>
      e.entry_type === 'linked_event' && e.links_to === entry.record_id
  );

  const pickEvents = (t: DemoLinkedEvent['event_type']): string => {
    const matched = linkedEvents.filter((x) => x.event_type === t);
    if (matched.length === 0) return 'UNKNOWN (no linked event yet)';
    return matched
      .map((x) => `${x.text} (${x.event_id}, cycle ${x.cycle}, simulated)`)
      .join(' | ');
  };

  const fields: Array<{ n: number; label: string; value: React.ReactNode }> = [
    { n: 1, label: 'Proposed action', value: entry.proposed_action },
    {
      n: 2,
      label: 'Evidence available',
      value: entry.evidence_available.map((x) => `• ${x}`).join(' | '),
    },
    {
      n: 3,
      label: 'Missing evidence',
      value: entry.missing_evidence.length
        ? entry.missing_evidence.map((x) => `• ${x}`).join(' | ')
        : 'None identified',
    },
    { n: 4, label: 'Required standard', value: entry.required_standard },
    { n: 5, label: 'Verdict', value: <VerdictTag verdict={entry.verdict} /> },
    { n: 6, label: 'Rationale', value: entry.rationale },
    {
      n: 7,
      label: 'Decision owner',
      value: (
        <div>
          Operational owner: <b>{entry.decision_owner.operational_owner}</b>
          <br />
          Evaluator: {entry.decision_owner.evaluator}
          <div className="small muted">
            The evaluator and the operational owner are different parties.
          </div>
        </div>
      ),
    },
    { n: 8, label: 'Later outcome', value: entry.later_outcome },
  ];

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      onClick={(e) => {
        if (e.target === e.currentTarget) closeRecordModal();
      }}
    >
      <div className="modal-box wide">
        <div className="modal-header">
          <div>
            <h3 style={{ margin: 0, fontSize: '15px' }}>{entry.record_id}</h3>
            <div className="small muted">
              {CHAIN_LABELS[chain] || chain} · position #{entry.seq} · {entry.metadata.data_label}
            </div>
          </div>
          <button
            type="button"
            className="btn sm"
            onClick={closeRecordModal}
            aria-label="Close modal"
          >
            ✕
          </button>
        </div>

        <div className="modal-body">
          <div className="plabel">LOTEW DECISION RECORD · SEALED, NEVER EDITED</div>
          {fields.map((f) => (
            <div key={f.n} className="row">
              <div style={{ minWidth: '170px' }}>
                <b>
                  {f.n}. {f.label}
                </b>
              </div>
              <div style={{ flex: 1, fontSize: '11px' }}>{f.value}</div>
            </div>
          ))}

          <div className="plabel" style={{ marginTop: '14px' }}>
            METADATA &amp; 4-TIMESTAMP PROVENANCE
          </div>
          <div className="kv">
            <span>Engine / configuration</span>
            <span>
              {entry.metadata.engine_version} · {entry.metadata.configuration_version}
            </span>
          </div>
          <div className="kv">
            <span>Operating context</span>
            <span>LOADED / Context-Aware Classification</span>
          </div>
          <div className="kv">
            <span>1. Occurred (event_time)</span>
            <span>{entry.metadata.evaluation_time}</span>
          </div>
          <div className="kv">
            <span>2. Documented (documented_time)</span>
            <span>Not supplied for live telemetry</span>
          </div>
          <div className="kv">
            <span>3. Ingested (ingestion_time)</span>
            <span>Recorded at API gateway receipt</span>
          </div>
          <div className="kv">
            <span>4. Available to decision-maker</span>
            <span>{entry.metadata.valid_until}</span>
          </div>
          <div className="kv">
            <span>Evidence references</span>
            <span>{entry.metadata.evidence_refs.join(', ') || '—'}</span>
          </div>
          <div className="kv">
            <span>What would change this</span>
            <span>{entry.metadata.what_would_change_this}</span>
          </div>

          <div className="plabel" style={{ marginTop: '14px' }}>
            LINKED EVENTS ADDED LATER (SEPARATE ENTRIES)
          </div>
          <div className="kv">
            <span>Operator decision</span>
            <span>{pickEvents('operator_decision')}</span>
          </div>
          <div className="kv">
            <span>Execution</span>
            <span>{pickEvents('execution')}</span>
          </div>
          <div className="kv">
            <span>Outcome</span>
            <span>{pickEvents('outcome')}</span>
          </div>

          <div className="plabel" style={{ marginTop: '14px' }}>
            INTEGRITY (SHA-256)
          </div>
          <div className="small muted">Previous hash</div>
          <div className="hash-cell" style={{ wordBreak: 'break-all' }}>
            {entry.prev_hash}
          </div>
          <div className="small muted" style={{ marginTop: '6px' }}>
            This record&apos;s hash
          </div>
          <div className="hash-cell" style={{ wordBreak: 'break-all' }}>
            {entry.hash}
          </div>

          <div className="actions" style={{ marginTop: '14px' }}>
            <button
              type="button"
              className="btn primary"
              onClick={() => exportDemoRecordAsJson(chain, entry.record_id, showToast, entry)}
            >
              Export this record (JSON)
            </button>
            <button type="button" className="btn" onClick={closeRecordModal}>
              Close
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
