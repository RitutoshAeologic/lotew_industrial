import { GENESIS_PREV_HASH } from '../../../core/constants/appConstants';
import { DEMO_TELEMETRY_BY_ASSET, buildLiveEvalSet } from '../../../core/data/demoFixtures';
import type {
  ActionEvaluationRequest,
  DecisionRecord8Field,
  LaterOutcomeEvent,
} from '../../../core/models/authority';
import type { AlertActionRequest, AlertActionResponse } from '../../../core/models/replay';
import type {
  AssetTelemetryResponse,
  OperatorDecisionLogItem,
  OperatorHistoryItem,
} from '../../../core/models/workspace';
import { NetworkException } from '../../../core/network/networkException';
import { useOperatorStore } from '../../../core/store/useOperatorStore';
import { sha256Hex } from '../../../core/utils/sha256';
import type { OperatorRepository } from './operatorRepository';

export const operatorRepositoryMock: OperatorRepository = {
  async getTelemetry(assetId: string): Promise<AssetTelemetryResponse> {
    return DEMO_TELEMETRY_BY_ASSET[assetId] || DEMO_TELEMETRY_BY_ASSET['APU-TRN-01'];
  },

  async getExpiryStatus(assetId: string): Promise<import('../../../core/models/workspace').ExpiryStatusResponse> {
    return {
      asset_id: assetId,
      checked_at: new Date().toISOString(),
      ttl_seconds: 900,
      last_telemetry_at: new Date().toISOString(),
      active_decision_id: `DR-${assetId}-APR18-INSP`,
      active_verdict: 'ACT',
      expires_at: new Date(Date.now() + 900_000).toISOString(),
      remaining_seconds: 895,
      is_expired: false,
      superseded_by_decision_id: null,
      sweeper_enabled: false,
    };
  },

  async ingestCycle(): Promise<void> {
    return;
  },

  async evaluateAction(req: ActionEvaluationRequest): Promise<DecisionRecord8Field> {
    if (req.simulate_engine_failure) {
      throw new NetworkException('Simulated engine failure', 503, true);
    }
    const hasInspection = req.observations.some((o) => o.independent_inspection_present);
    const liveEval = buildLiveEvalSet(hasInspection);
    const actKey =
      req.proposed_action === 'INSPECT_COMPRESSOR' || req.proposed_action === 'INSPECT_PUMP'
        ? 'inspect'
        : req.proposed_action === 'POST_REPAIR_RESTART'
          ? 'restart'
          : req.proposed_action === 'ISOLATE_OR_REPAIR' || req.proposed_action === 'REPLACE_PUMP'
            ? 'isolate'
            : 'continue';
    const snap = liveEval.evals[actKey];
    const verdict =
      snap.verdict === 'GET MORE EVIDENCE'
        ? 'GET_MORE_EVIDENCE'
        : snap.verdict === 'UNAVAILABLE'
          ? 'ENGINE_ERROR'
          : snap.verdict;
    const digest = sha256Hex(`${req.asset_id}-${req.proposed_action}-${req.cutoff_cycle}`);

    return {
      evaluation_id: `EVAL-MOCK-${req.cutoff_cycle}`,
      record_id: `DR-LIVE-${req.cutoff_cycle}-${req.proposed_action.slice(0, 4)}`,
      tenant_id: req.tenant_id,
      asset_id: req.asset_id,
      cutoff_cycle: req.cutoff_cycle,
      evaluated_at: new Date().toISOString(),
      engine_version: 'mock-engine-2.0',
      proposed_action: req.proposed_action,
      evidence_available: [],
      missing_evidence: snap.missing,
      required_standard: `${req.proposed_action} v0.1-demo`,
      verdict,
      rationale: snap.rationale,
      decision_owner: {
        lotew_evaluator: 'Lotew evaluator (simulated)',
        operational_owner: 'Demo Contractor Ltd',
      },
      later_outcome: 'UNKNOWN',
      what_would_change_this: snap.change,
      does_not_authorize_operation: verdict !== 'ACT',
      independent_sources_count: hasInspection ? 2 : 1,
      excluded_fault_channels: [],
      linked_events: [],
      canonical_data_sha256: digest,
      previous_hash: GENESIS_PREV_HASH,
      block_hash: digest,
      block_index: 1,
    };
  },

  async logAlertAction(req: AlertActionRequest): Promise<AlertActionResponse> {
    return {
      status: 'RECORDED',
      action: req.action,
      execution_confirmed: false,
      outcome_status: 'UNKNOWN',
      message: 'Recorded in simulated operator log.',
      timestamp: new Date().toISOString(),
    };
  },

  async appendOutcome(
    recordId: string,
    event: Omit<LaterOutcomeEvent, 'event_id' | 'recorded_at'>
  ): Promise<DecisionRecord8Field> {
    const digest = sha256Hex(recordId);
    return {
      evaluation_id: `EVAL-${recordId}`,
      record_id: recordId,
      tenant_id: 'metro_porto',
      asset_id: 'APU-TRN-01',
      cutoff_cycle: 4,
      evaluated_at: new Date().toISOString(),
      engine_version: 'mock-engine-2.1',
      proposed_action: 'INSPECT_COMPRESSOR',
      evidence_available: [],
      missing_evidence: [],
      required_standard: 'STD-COMP-INSP-v1 (Provisional)',
      verdict: 'ACT',
      rationale: 'Mock record outcome appended.',
      decision_owner: { operational_owner: 'Demo Contractor Ltd' },
      later_outcome: `${event.event_type}: ${event.detail}`,
      what_would_change_this: 'n/a',
      does_not_authorize_operation: false,
      independent_sources_count: 1,
      excluded_fault_channels: [],
      linked_events: [
        {
          event_id: `EVT-${Date.now()}`,
          event_type: event.event_type,
          detail: event.detail,
          recorded_by: event.recorded_by,
          recorded_at: new Date().toISOString(),
        },
      ],
      canonical_data_sha256: digest,
      previous_hash: GENESIS_PREV_HASH,
      block_hash: digest,
      block_index: 1,
    };
  },

  async getDecisionsLog(): Promise<OperatorDecisionLogItem[]> {
    return useOperatorStore.getState().operatorDecisions;
  },

  async getHistoryTimeline(): Promise<OperatorHistoryItem[]> {
    return [];
  },
};
