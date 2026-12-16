import React from 'react';
import {
  ACTION_ISSUE_ORDER,
  ACTION_KEY_TO_BACKEND,
  ACTION_META,
  CYCLE_CONSTANTS,
  DEMO_IDENTITIES,
  ENABLE_SANDBOX_CONTROLS,
} from '../../../core/constants/appConstants';
import {
  DEMO_TELEMETRY_BY_ASSET,
  LIVE_EVIDENCE_TEXT,
  STATIC_LIVE_EVALS,
  buildLiveEvalSet,
  makeEvalRecordContent,
} from '../../../core/data/demoFixtures';
import type { CausalObservationInput, DemoDecisionRecord } from '../../../core/models/authority';
import { useAuthStore } from '../../../core/store/useAuthStore';
import { useLedgerStore } from '../../../core/store/useLedgerStore';
import { useOperatorStore } from '../../../core/store/useOperatorStore';
import { useUiStore } from '../../../core/store/useUiStore';
import { ActionEvaluationCard } from '../../../shared/components/ActionEvaluationCard';
import { DataTable } from '../../../shared/components/DataTable';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatusTag, VerdictTag } from '../../../shared/components/StatusTag';
import { operatorRepository } from '../data/operatorRepository';

export const SealedEvaluationHistoryCard: React.FC = () => {
  const liveSet = useOperatorStore((s) => s.liveSet);
  const liveHistory = useOperatorStore((s) => s.liveHistory);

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
    <SectionCard title="Sealed evaluation history">
      <DataTable headers={['Record ID', 'Action', 'Verdict', 'Status']} rows={histRows} />
    </SectionCard>
  );
};

interface LiveEvaluationPanelProps {
  showHistory?: boolean;
}

export const LiveEvaluationPanel: React.FC<LiveEvaluationPanelProps> = ({ showHistory = true }) => {
  const authUser = useAuthStore((s) => s.user);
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
  const telemetryByAsset = useOperatorStore((s) => s.telemetryByAsset);

  const appendEntry = useLedgerStore((s) => s.appendEntry);
  const showToast = useUiStore((s) => s.showToast);

  const isPrimary = liveSelectedAsset === DEMO_IDENTITIES.DEFAULT_ASSET_ID;
  const fallbackStatic = STATIC_LIVE_EVALS[liveSelectedAsset] ?? liveSet;
  const activeSet = isPrimary ? liveSet : fallbackStatic;
  const prefix = isPrimary ? 'DR-LIVE' : `DR-LIVE-${liveSelectedAsset.replace(/[^A-Za-z0-9]/g, '')}`;
  const currentFeed = telemetryByAsset[liveSelectedAsset] || DEMO_TELEMETRY_BY_ASSET[liveSelectedAsset];

  const activeTenantId = authUser?.tenant_id || DEMO_IDENTITIES.DEFAULT_TENANT_ID;
  const canSubmitIndependentQa = authUser?.role === 'admin'; // || authUser?.role === 'inspector' (commented out until client requests it)

  React.useEffect(() => {
    if (!currentFeed || !currentFeed.channels?.length) return;
    const obsTs = currentFeed.timestamp || new Date().toISOString();
    const obs: CausalObservationInput = {
      tenant_id: activeTenantId,
      asset_id: liveSelectedAsset,
      profile_id: currentFeed.profile_id || 'metropt3_air_compressor',
      operating_context: currentFeed.operating_context,
      cycle_id: currentFeed.cycle || 1,
      event_time: obsTs,
      ingestion_time: obsTs,
      available_time: obsTs,
      independent_inspection_present: false,
      is_simulated: false,
      channels: currentFeed.channels.map((c) => ({
        channel: c.channel,
        value: c.value,
        unit: c.unit,
        provenance_group: currentFeed.provenance_group || 'APU_PLC_GATEWAY',
      })),
    };
    for (const actKey of ACTION_ISSUE_ORDER) {
      void operatorRepository
        .evaluateAction({
          tenant_id: activeTenantId,
          asset_id: liveSelectedAsset,
          profile_id: currentFeed.profile_id || 'metropt3_air_compressor',
          proposed_action: ACTION_KEY_TO_BACKEND[actKey],
          cutoff_cycle: currentFeed.cycle || 1,
          cutoff_time: obsTs,
          observations: [obs],
          simulate_engine_failure: engineFailure,
        })
        .then((res) => setApiEvaluation(actKey, res, null))
        .catch(() => {});
    }
  }, [liveSelectedAsset, activeTenantId, currentFeed, engineFailure, setApiEvaluation]);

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
    const baseMs = new Date('2020-04-18T00:20:00Z').getTime();
    const obs2: CausalObservationInput[] = [4, 5].map((cy, idx) => {
      const ts = new Date(baseMs + idx * 300_000).toISOString();
      return {
        tenant_id: activeTenantId,
        asset_id: liveSelectedAsset,
        profile_id: currentFeed?.profile_id || 'metropt3_air_compressor',
        operating_context: currentFeed?.operating_context || 'LOADED',
        cycle_id: cy,
        event_time: ts,
        ingestion_time: ts,
        available_time: ts,
        independent_inspection_present: cy === 5,
        inspection_provenance_group: cy === 5 ? 'INDEPENDENT_QA_SIGN_OFF' : null,
        is_simulated: false,
        channels: (currentFeed?.channels?.length
          ? currentFeed.channels.map((c) => ({
              channel: c.channel,
              value: c.value,
              unit: c.unit,
              provenance_group: currentFeed.provenance_group || 'APU_PLC_GATEWAY',
            }))
          : [
              { channel: 'TP2', value: 7.1, unit: 'bar', provenance_group: 'APU_PLC_GATEWAY' },
              { channel: 'TP3', value: 8.1, unit: 'bar', provenance_group: 'APU_PLC_GATEWAY' },
              { channel: 'DV_pressure', value: 1.7, unit: 'bar', provenance_group: 'APU_PLC_GATEWAY' },
              { channel: 'Oil_temperature', value: 69.4, unit: 'degC', provenance_group: 'APU_PLC_GATEWAY' },
              { channel: 'Motor_current', value: 6.3, unit: 'A', provenance_group: 'APU_PLC_GATEWAY' },
            ]),
      };
    });

    const newHistoryItems: typeof liveHistory = [];
    for (const actKey of ACTION_ISSUE_ORDER) {
      try {
        const res = await operatorRepository.evaluateAction({
          tenant_id: activeTenantId,
          asset_id: liveSelectedAsset,
          profile_id: currentFeed?.profile_id || 'metropt3_air_compressor',
          proposed_action: ACTION_KEY_TO_BACKEND[actKey],
          cutoff_cycle: CYCLE_CONSTANTS.REASSESSMENT,
          cutoff_time: new Date(baseMs + 310_000).toISOString(),
          observations: obs2,
          baseline: {
            baseline_id: 'BL-APU01-v1',
            asset_id: liveSelectedAsset,
            tenant_id: activeTenantId,
            baseline_origin: 'Feb 2020 Commissioning',
            operating_regime: 'LOADED & UNLOADED',
            baseline_version: 'BL-v1',
            validity_status: 'VERIFIED',
            drift_status: 'STABLE',
            stable_cycles_observed: 24,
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
      'Independent QA inspection added. Re-evaluated all 4 MetroPT-3 compressor actions at window #5.',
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
      extra={<StatusTag label="PROVISIONAL_ILLUSTRATIVE" tone="amber" />}
    >
      <p className="small muted" style={{ marginTop: 0 }}>
        Same evidence yields different verdicts across Inspect Compressor, Continue Operation, Perform Repair, and Return to Service.
      </p>

      {canSubmitIndependentQa || ENABLE_SANDBOX_CONTROLS ? (
        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginBottom: '12px' }}>
          {canSubmitIndependentQa ? (
            <button type="button" className="btn" onClick={() => void handleAddInspectionReport()}>
              ＋ Add independent QA inspection
            </button>
          ) : null}
          {ENABLE_SANDBOX_CONTROLS ? (
            <button type="button" className="btn danger" onClick={handleToggleFailure}>
              {engineFailure ? 'Restore evaluation engine' : 'Simulate engine failure'}
            </button>
          ) : null}
        </div>
      ) : null}

      {apiError ? (
        <div className="callout warn small" style={{ marginBottom: '10px' }}>
          Backend API note: {apiError}
        </div>
      ) : null}

      <ActionEvaluationCard
        evals={activeSet.evals}
        apiRecords={Object.keys(apiEvaluations).length > 0 ? apiEvaluations : undefined}
        cycle={activeSet.cycle}
        idPrefix={prefix}
        engineFailure={engineFailure}
        columns={2}
      />

      {showHistory ? (
        <div style={{ marginTop: '14px' }}>
          <SectionCard title="Sealed evaluation history">
            <DataTable headers={['Record ID', 'Action', 'Verdict', 'Status']} rows={histRows} />
          </SectionCard>
        </div>
      ) : null}
    </SectionCard>
  );
};
