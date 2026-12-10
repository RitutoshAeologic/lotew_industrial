import { useLedgerStore } from '../store/useLedgerStore';
import type {
  DecisionRecord8Field,
  DemoDecisionRecord,
  DisplayVerdict,
  ExportedDemoRecordPackage,
} from '../models/authority';
import { deepClone } from './formatters';

function toDisplayVerdict(v: string): DisplayVerdict {
  if (v === 'GET_MORE_EVIDENCE') return 'GET MORE EVIDENCE';
  if (v === 'ENGINE_ERROR') return 'UNAVAILABLE';
  if (v === 'ACT' || v === 'WAIT') return v;
  return 'GET MORE EVIDENCE';
}

export function mapBackendRecordToDemoEntry(rec: DecisionRecord8Field): DemoDecisionRecord {
  return {
    entry_type: 'decision_record',
    chain_id: 'LIVE_API',
    seq: rec.block_index,
    prev_hash: rec.previous_hash,
    hash: rec.block_hash,
    record_id: rec.record_id,
    proposed_action: rec.proposed_action,
    evidence_available: rec.evidence_available,
    missing_evidence: rec.missing_evidence,
    required_standard: rec.required_standard,
    verdict: toDisplayVerdict(rec.verdict),
    rationale: rec.rationale,
    decision_owner: {
      operational_owner: rec.decision_owner.operational_owner || 'Fleet Operations',
      evaluator: rec.decision_owner.lotew_evaluator || rec.decision_owner.evaluator || 'Lotew Core Engine',
    },
    later_outcome: rec.later_outcome,
    metadata: {
      engine_version: rec.engine_version,
      configuration_version: 'LIVE_API_FROZEN',
      evaluation_time: rec.evaluated_at,
      valid_until: rec.expires_at ? `expires ${rec.expires_at}` : '900s provisional TTL',
      evidence_refs: rec.excluded_fault_channels.length
        ? [`Excluded faults: ${rec.excluded_fault_channels.join(', ')}`]
        : [`Asset ${rec.asset_id} · Cycle ${rec.cutoff_cycle}`],
      what_would_change_this: rec.what_would_change_this,
      scenario: 'LIVE_API',
      data_label: 'LIVE BACKEND LEDGER',
    },
  };
}

function triggerJsonDownload(filename: string, payload: unknown): void {
  const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export function exportDemoRecordAsJson(
  chain: string,
  recordId: string,
  showToast: (msg: string) => void,
  fallbackLiveEntry?: DemoDecisionRecord,
  rawBackendRecord?: DecisionRecord8Field
): void {
  const state = useLedgerStore.getState();
  const entry =
    (state.ledger[chain] || []).find(
      (e) => e.entry_type === 'decision_record' && e.record_id === recordId
    ) || fallbackLiveEntry;
  if (!entry) {
    showToast(`Record ${recordId} could not be located for export.`);
    return;
  }

  const cloned = deepClone(entry);
  const { hash: _omitted, ...unsigned } = cloned;
  void _omitted;

  const out: ExportedDemoRecordPackage = {
    format: 'lotew-record/1.0',
    note: 'Single sealed Lotew Decision Record export.',
    chain_id: chain,
    position: entry.seq,
    entry: unsigned as ExportedDemoRecordPackage['entry'],
    hash: entry.hash,
    hash_algorithm: 'SHA-256 (64 hex characters)',
    canonical_encoding: 'sorted-key compact JSON, UTF-8 (JCS-style)',
    trusted_head_at_export:
      state.trusted[chain]?.head || rawBackendRecord?.block_hash || entry.hash,
    ...(rawBackendRecord ? { backend_record: deepClone(rawBackendRecord) } : {}),
  };

  triggerJsonDownload(`lotew-decision-record-${recordId}.json`, out);
  showToast(`Exported exactly one record: ${recordId}`);
}
