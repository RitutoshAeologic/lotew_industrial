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
      { claim_id: 'DEMO-CLM-204', asset_id: 'EX-204', rental_party: 'Demo Contractor Ltd', component: 'Axial piston pump seizure (simulated outcome, $18,500 demo figure)', amount_demo_usd: 18500, status: 'Ready' },
      { claim_id: 'DEMO-CLM-188', asset_id: 'BOB-018', rental_party: 'Demo Site Co.', component: 'Lift arm pin', amount_demo_usd: 3200, status: 'Evidence gap' },
      { claim_id: 'DEMO-CLM-172', asset_id: 'EX-117', rental_party: 'Demo Contractor Ltd', component: 'Mechanical fatigue', amount_demo_usd: 4800, status: 'Ready' },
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
      case_id: 'CASE-DEMO-204',
      asset_id: req.asset_id,
      tenant_id: req.tenant_id,
      operator_id: 'OP-DEMO-01',
      insurer_id: req.insurer_id || 'INS-DEMO-01',
      policy_number: 'POL-DEMO-8812',
      scenario_id: req.scenario_id,
      cutoff_cycle: req.cutoff_cycle,
      cutoff_time_utc: new Date().toISOString(),
      is_simulated: true,
      proposed_action: 'INSPECT_PUMP',
      evidence_available: step.evidence.map((e) => e.text),
      missing_evidence: step.evals?.inspect?.missing || [],
      required_standard: 'STD-INSPECT v0.1-demo',
      verdict: step.evals?.inspect?.verdict || 'WAIT',
      rationale: step.evals?.inspect?.rationale || '',
      decision_owner: { operational_owner: 'Demo Contractor Ltd' },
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
