import React from 'react';
import {
  ACTION_ISSUE_ORDER,
  ACTION_KEY_TO_BACKEND,
  ACTION_META,
  CYCLE_CONSTANTS,
  DEMO_IDENTITIES,
} from '../../../core/constants/appConstants';
import {
  LIVE_EVIDENCE_TEXT,
  STATIC_LIVE_EVALS,
  buildLiveEvalSet,
  makeEvalRecordContent,
} from '../../../core/data/demoFixtures';
import type { CausalObservationInput, DemoDecisionRecord } from '../../../core/models/authority';
import { useLedgerStore } from '../../../core/store/useLedgerStore';
import { useOperatorStore } from '../../../core/store/useOperatorStore';
import { useUiStore } from '../../../core/store/useUiStore';
import { ActionEvaluationCard } from '../../../shared/components/ActionEvaluationCard';
import { DataTable } from '../../../shared/components/DataTable';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatusTag, VerdictTag } from '../../../shared/components/StatusTag';
import { operatorRepository } from '../data/operatorRepository';

export const LiveEvaluationPanel: React.FC = () => {
  const liveSelectedAsset = useOperatorStore((s) => s.liveSelectedAsset);
  const engineFailure = useOperatorStore((s) => s.engineFailure);
  const toggleEngineFailure = useOperatorStore((s) => s.toggleEngineFailure);
  const liveSet = useOperatorStore((s) => s.liveSet);
  const setLiveSet = useOperatorStore((s) => s.setLiveSet);
  const apiEvaluations = useOperatorStore((s) => s.apiEvaluations);
  const apiError = useOperatorStore((s) => s.apiError);
  const setApiEvaluation = useOperatorStore((s) => s.setApiEvaluation);
  const liveHistory = useOperatorStore((s) => s.liveHistory);
  const appendHistoryItems = useOperatorStore((s) => s.appendHistoryItems);

  const appendEntry = useLedgerStore((s) => s.appendEntry);
  const showToast = useUiStore((s) => s.showToast);

  const isPrimary = liveSelectedAsset === 'EX-204';
  const fallbackStatic =
    liveSelectedAsset === 'EX-117' || liveSelectedAsset === 'LD-032'
      ? STATIC_LIVE_EVALS[liveSelectedAsset]
      : liveSet;
  const activeSet = isPrimary ? liveSet : fallbackStatic;
  const prefix = isPrimary ? 'DR-LIVE' : `DR-LIVE-${liveSelectedAsset.replace(/[^A-Za-z0-9]/g, '')}`;

  const handleToggleFailure = () => {
    const next = !engineFailure;
    toggleEngineFailure();
    showToast(
      next
        ? 'Simulated engine failure ON: evaluations display EVALUATION UNAVAILABLE (never ACT).'
        : 'Evaluation engine restored.',
      next ? 'alert' : 'success'
    );
  };

  const handleAddInspectionReport = async () => {
    const nextEval = buildLiveEvalSet(true);

    // Build 4 degraded causal observations (1809..1812) so REPLACE_PUMP satisfies 4-cycle rule -> ACT
    const baseMs = new Date('2024-01-01T11:24:00Z').getTime();
    const obs4: CausalObservationInput[] = [1809, 1810, 1811, 1812].map((cy, idx) => {
      const ts = new Date(baseMs + idx * 60_000).toISOString();
      return {
        tenant_id: DEMO_IDENTITIES.DEFAULT_TENANT_ID,
        asset_id: 'EX-204',
        cycle_id: cy,
        event_time: ts,
        ingestion_time: ts,
        available_time: ts,
        independent_inspection_present: cy === 1812,
        inspection_provenance_group: cy === 1812 ? 'INDEPENDENT_INSPECTION_01' : null,
        is_simulated: true,
        channels: [
          { channel: 'PS1', value: 145.0, unit: 'bar', provenance_group: 'PLC_GATEWAY_01' },
          { channel: 'FS1', value: 17.5, unit: 'L/min', provenance_group: 'PLC_GATEWAY_01' },
          { channel: 'TS1', value: 37.5, unit: 'degC', provenance_group: 'PLC_GATEWAY_01' },
        ],
      };
    });

    const newHistoryItems: typeof liveHistory = [];
    for (const actKey of ACTION_ISSUE_ORDER) {
      try {
        const res = await operatorRepository.evaluateAction({
          tenant_id: DEMO_IDENTITIES.DEFAULT_TENANT_ID,
          asset_id: 'EX-204',
          proposed_action: ACTION_KEY_TO_BACKEND[actKey],
          cutoff_cycle: CYCLE_CONSTANTS.REASSESSMENT,
          cutoff_time: new Date(baseMs + 4 * 60_000).toISOString(),
          observations: obs4,
          baseline: {
            baseline_id: 'BL-EX204-v1',
            asset_id: 'EX-204',
            tenant_id: DEMO_IDENTITIES.DEFAULT_TENANT_ID,
            baseline_origin: 'Handover measurement log',
            operating_regime: 'Standard cyclic bench test',
            baseline_version: 'BL-v1',
            validity_status: 'VERIFIED',
            drift_status: 'WITHIN_ENVELOPE',
            stable_cycles_observed: 10,
            independently_verified: true,
          },
          simulate_engine_failure: engineFailure,
        });
        setApiEvaluation(actKey, res, null);
      } catch (err) {
        setApiEvaluation(
          actKey,
          null,
          err instanceof Error ? err.message : 'Evaluation engine unavailable'
        );
      }

      const snap = nextEval.evals[actKey];
      const texts = snap.refs.map((r) => `${r}: ${LIVE_EVIDENCE_TEXT[r]}`);
      const sealed = appendEntry(
        'LIVE',
        makeEvalRecordContent('LIVE', nextEval.cycle, actKey, snap, texts)
      ) as DemoDecisionRecord;
      newHistoryItems.push({
        id: sealed.record_id,
        cycle: nextEval.cycle,
        act: actKey,
        verdict: snap.verdict,
      });
    }

    setLiveSet(nextEval);
    appendHistoryItems(newHistoryItems);
    showToast(
      'New evidence added. Three NEW evaluations issued at cycle 1812. The earlier ones are kept as superseded.',
      'success'
    );
  };

  const histRows = liveHistory
    .slice()
    .reverse()
    .map((h) => [
      <span key={`${h.id}-id`} className="hash-cell">
        {h.id}
      </span>,
      ACTION_META[h.act].name,
      <VerdictTag key={`${h.id}-v`} verdict={h.verdict} />,
      h.cycle === liveSet.cycle ? (
        <StatusTag key={`${h.id}-s`} label="Current" tone="green" />
      ) : (
        <StatusTag key={`${h.id}-s`} label="Superseded (kept)" />
      ),
    ]);

  return (
    <SectionCard
      title="Lotew evaluation · one result per proposed action"
      extra={<StatusTag label="SIMULATED" tone="amber" />}
    >
      <p className="small muted" style={{ marginTop: 0 }}>
        Same evidence, evaluated separately for each action.{' '}
        {isPrimary
          ? `Evaluated at cycle ${activeSet.cycle} (demo clock).`
          : 'Illustrative, not sealed in the ledger.'}{' '}
        If the evidence changes, a new evaluation is issued. Earlier results are kept.
      </p>

      <ActionEvaluationCard
        evals={activeSet.evals}
        apiRecords={isPrimary ? apiEvaluations : undefined}
        cycle={activeSet.cycle}
        idPrefix={prefix}
        sealed={isPrimary}
        engineFailure={engineFailure || (isPrimary && Boolean(apiError))}
      />

      {isPrimary ? (
        <>
          <h3 style={{ fontSize: '12px', margin: '14px 0 6px' }}>
            Evaluation history (never overwritten)
          </h3>
          <DataTable headers={['ID', 'Action', 'Verdict', 'Status']} rows={histRows} />
        </>
      ) : null}

      <div className="actions" style={{ marginTop: '10px' }}>
        <button
          type="button"
          className="btn"
          disabled={!isPrimary || liveSet.cycle === CYCLE_CONSTANTS.REASSESSMENT}
          onClick={() => void handleAddInspectionReport()}
        >
          Add simulated independent inspection report
        </button>
        <button
          type="button"
          className={`btn ${engineFailure ? 'red' : ''}`}
          onClick={handleToggleFailure}
        >
          {engineFailure ? 'Restore engine' : 'Simulate engine failure'}
        </button>
      </div>
    </SectionCard>
  );
};
