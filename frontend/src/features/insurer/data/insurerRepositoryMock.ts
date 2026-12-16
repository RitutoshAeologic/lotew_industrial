import { GENESIS_PREV_HASH } from '../../../core/constants/appConstants';
import { REPLAY_SCENARIOS } from '../../../core/data/demoFixtures';
import type {
  ChainVerificationRequest,
  ChainVerificationResponse,
  DecisionRecord8Field,
} from '../../../core/models/authority';
import type {
  ClaimDeterminationRequest,
  ClaimDeterminationResponse,
  DecisionRecordResponse,
  ReplayEvaluationRequest,
} from '../../../core/models/replay';
import type { ClaimItem } from '../../../core/models/workspace';
import { sha256Hex } from '../../../core/utils/sha256';
import type { InsurerRepository } from './insurerRepository';

export const insurerRepositoryMock: InsurerRepository = {
  async getClaims(): Promise<ClaimItem[]> {
    return [
      { claim_id: 'CLM-APU01-2020-04', asset_id: 'APU-TRN-01', rental_party: 'Metro do Porto — Line 3 Fleet', component: 'Air Leak / Pneumatic Pressure Loss (Apr 18, 2020)', amount_demo_usd: 14200, status: 'Under Claim Replay Review · Apr 18 Episode' },
      { claim_id: 'CLM-APU01-2020-07', asset_id: 'APU-TRN-01', rental_party: 'Metro do Porto — Line 3 Fleet', component: 'Air Leak & Jul 16 Maintenance (Jul 15 14:30–19:00; Maint. Jul 16 00:00)', amount_demo_usd: 22800, status: 'Evidence Audit · Jul 15–16 Episode' },
      { claim_id: 'CLM-APU01-2020-06', asset_id: 'APU-TRN-01', rental_party: 'Metro do Porto — Line 3 Fleet', component: 'Air Leak (Jun 5 10:00–Jun 7 14:30) & Maint. Jun 8 16:00 — Return to Service', amount_demo_usd: 9600, status: 'Post-Intervention Baseline v2 Review' },
    ];
  },

  async evaluateReplay(req: ReplayEvaluationRequest): Promise<DecisionRecordResponse> {
    const scKey =
      req.scenario_id === 'SCENARIO_A2'
        ? 'A2'
        : req.scenario_id === 'SCENARIO_B'
          ? 'B'
          : req.scenario_id === 'SCENARIO_C'
            ? 'C'
            : 'A';
    const sc = REPLAY_SCENARIOS[scKey];
    const step = sc.steps.find((s) => s.cycle === req.cutoff_cycle) || sc.steps[sc.defaultIdx];
    const digest = sha256Hex(`${req.scenario_id}-${step.cycle}`);

    return {
      decision_id: `DR-${scKey}-${step.cycle}`,
      case_id: 'CLM-APU01-2020-04',
      asset_id: req.asset_id,
      tenant_id: req.tenant_id,
      operator_id: 'OP-METRO-01',
      insurer_id: req.insurer_id || 'INS-DEMO-01',
      policy_number: 'POL-METRO-8812',
      scenario_id: req.scenario_id,
      cutoff_cycle: req.cutoff_cycle,
      cutoff_time_utc: new Date().toISOString(),
      is_simulated: false,
      proposed_action: 'INSPECT_COMPRESSOR',
      evidence_available: step.evidence.map((e) => e.text),
      missing_evidence: step.evals?.inspect?.missing || [],
      required_standard: 'STD-COMP-INSP-v1 v1-provisional',
      verdict: step.evals?.inspect?.verdict || 'WAIT',
      rationale: step.evals?.inspect?.rationale || '',
      decision_owner: { operational_owner: 'Metro Operations Control' },
      later_outcome: 'UNKNOWN',
      what_would_change_this: step.evals?.inspect?.change || '',
      evaluations_by_action: [],
      reconstructed_trajectory: [],
      canonical_data_sha256: digest,
      block_hash: digest,
      previous_hash: GENESIS_PREV_HASH,
      block_index: 1,
      created_at: new Date().toISOString(),
    };
  },

  async saveDetermination(req: ClaimDeterminationRequest): Promise<ClaimDeterminationResponse> {
    return {
      determination_id: `INS-NOTE-${String(Date.now()).slice(-5)}`,
      claim_id: req.claim_id,
      decision_id: req.decision_id,
      status: 'RECORDED_SEPARATELY',
      determination: req.determination,
      notes: req.notes,
      note_scope: 'INDEPENDENT_INSURER_RECORD_NOT_LOTEW_CORE',
      recorded_at: new Date().toISOString(),
      dossier_download_url: `/api/v1/industrial/claims/${req.claim_id}/dossier`,
    };
  },

  async verifyChain(req: ChainVerificationRequest): Promise<ChainVerificationResponse> {
    return {
      verified: req.records.length > 0,
      head_match: true,
      reason: 'Verified against browser ledger.',
      entries: req.records.map((r) => ({
        record_id: r.record_id,
        block_index: r.block_index,
        content_hash_match: true,
        chain_link_match: true,
        status: 'OK',
      })),
    };
  },

  async getRecords(): Promise<DecisionRecord8Field[]> {
    return [];
  },
};
