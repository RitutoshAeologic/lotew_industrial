import type { ActionKey, BackendScenarioId, DisplayVerdict } from './authority';

export interface EvaluationSnapshot {
  verdict: DisplayVerdict;
  rationale: string;
  missing: string[];
  change: string;
  validUntil: number | null;
  refs: string[];
}

export interface ScenarioEvidenceItem {
  id: string;
  kind: 'obs' | 'state' | 'sim-outcome' | 'sim-action';
  text: string;
}

export interface ScenarioStep {
  cycle: number;
  title: string;
  outcome?: boolean;
  evidence: ScenarioEvidenceItem[];
  evals: Partial<Record<ActionKey, EvaluationSnapshot>> | null;
}

export interface ScenarioDecisionInfo {
  cycle: number;
  links: ActionKey;
  text: string;
  owner: string;
  execution: { cycle: number; text: string } | null;
  outcome: { cycle: number; text: string } | null;
}

export interface ReplayScenarioDefinition {
  id: 'A' | 'A2' | 'B' | 'C';
  chain: string;
  label: string;
  asset: string;
  banner: string;
  steps: ScenarioStep[];
  defaultIdx: number;
  decision: ScenarioDecisionInfo | null;
}

export interface TrajectoryEvent {
  timestamp_utc: string;
  cycle_id: number;
  event_type: string;
  title: string;
  detail: string;
  status: string;
  evidence_sha256?: string | null;
  provenance_group: string;
  is_simulated: boolean;
}

export interface ActionVerdictSummary {
  proposed_action: string;
  required_standard: string;
  verdict: string;
  rationale: string;
  missing_evidence: string[];
  what_would_change_this: string;
  does_not_authorize_operation: boolean;
}

export interface ReplayEvaluationRequest {
  tenant_id: string;
  asset_id: string;
  cutoff_cycle: number;
  scenario_id: BackendScenarioId;
  user_role?: string;
  insurer_id?: string;
}

export interface DecisionRecordResponse {
  decision_id: string;
  case_id: string;
  asset_id: string;
  tenant_id: string;
  profile_id?: string;
  operating_context?: string | null;
  expires_at?: string | null;
  supersedes_decision_id?: string | null;
  superseded_by_expiry?: boolean;
  operator_id: string;
  insurer_id: string;
  policy_number: string;
  scenario_id: string;
  cutoff_cycle: number;
  cutoff_time_utc: string;
  is_simulated: boolean;
  proposed_action: string;
  evidence_available: string[];
  missing_evidence: string[];
  required_standard: string;
  verdict: string;
  rationale: string;
  decision_owner: Record<string, string>;
  later_outcome: string;
  what_would_change_this: string;
  evaluations_by_action: ActionVerdictSummary[];
  reconstructed_trajectory: TrajectoryEvent[];
  canonical_data_sha256: string;
  block_hash: string;
  previous_hash: string;
  block_index: number;
  created_at: string;
}

export interface ClaimDeterminationRequest {
  claim_id: string;
  decision_id: string;
  determination: string;
  notes: string;
  reviewer_user_id: string;
}

export interface ClaimDeterminationResponse {
  determination_id: string;
  claim_id: string;
  decision_id: string;
  status: string;
  determination: string;
  notes: string;
  note_scope: string;
  recorded_at: string;
  dossier_download_url: string;
}

export interface AlertActionRequest {
  asset_id: string;
  cycle_id: number;
  action: 'DISMISS_ALERT' | 'RAISE_SERVICE_REQUEST';
  operator_notes?: string;
  operator_user_id: string;
}

export interface AlertActionResponse {
  status: string;
  action: string;
  execution_confirmed: boolean;
  outcome_status: string;
  message: string;
  timestamp: string;
}
