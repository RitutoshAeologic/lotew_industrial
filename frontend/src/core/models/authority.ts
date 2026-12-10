export type RoleId = 'admin' | 'yard' | 'operator' | 'inspector' | 'insurer';

export interface AuthUser {
  user_id: string;
  email: string;
  full_name: string;
  role: RoleId;
  tenant_id: string;
  user_scope: 'PLATFORM_INTERNAL' | 'TENANT_SCOPED';
  insurer_org_id?: string | null;
  status: string;
}

export interface InsurerOrg {
  insurer_org_id: string;
  name: string;
  industry: string;
  status: string;
}

export interface InvitePreview {
  valid: boolean;
  email: string;
  full_name: string;
  role: RoleId;
  tenant_id: string;
  user_scope: string;
  insurer_org_id?: string | null;
  insurer_org_name?: string | null;
  expires_at: string;
}

export interface InviteCreateResponse {
  invite_id: string;
  email: string;
  full_name: string;
  role: RoleId;
  tenant_id: string;
  user_scope: string;
  insurer_org_id?: string | null;
  insurer_org_name?: string | null;
  invite_url: string;
  invite_token: string;
  email_subject: string;
  email_preview_html: string;
  delivery_status: string;
  delivery_error?: string | null;
  expires_at: string;
}

export interface NavItem {
  key: string;
  path: string;
  icon: string;
  label: string;
}

export interface RoleMeta {
  id: RoleId;
  label: string;
  tenant: string;
  desc: string;
  basePath: string;
  nav: NavItem[];
}

export type ActionKey = 'inspect' | 'continue' | 'restart' | 'isolate';

export type ProposedActionType =
  | 'INSPECT_COMPRESSOR'
  | 'CONTINUE_OPERATION'
  | 'POST_REPAIR_RESTART'
  | 'ISOLATE_OR_REPAIR'
  | 'INSPECT_PUMP'
  | 'REPLACE_PUMP';

export type AuthorityVerdict = 'ACT' | 'WAIT' | 'GET_MORE_EVIDENCE' | 'ENGINE_ERROR';

export type DisplayVerdict = 'ACT' | 'WAIT' | 'GET MORE EVIDENCE' | 'UNAVAILABLE';

export type ScenarioId = 'A' | 'A2' | 'B' | 'C';

export type BackendScenarioId = 'SCENARIO_A' | 'SCENARIO_A2' | 'SCENARIO_B' | 'SCENARIO_C';

export type BaselineValidityStatus = 'UNVERIFIED_STABILITY' | 'VERIFIED' | 'REVIEW_REQUIRED';

export interface BaselineRecord {
  baseline_id: string;
  asset_id: string;
  tenant_id: string;
  profile_id?: string;
  baseline_origin: string;
  operating_regime: string;
  baseline_version: string;
  validity_status: BaselineValidityStatus;
  drift_status: string;
  stable_cycles_observed: number;
  clean_active_windows?: number;
  required_active_windows?: number;
  independently_verified: boolean;
  signoff_actor?: string | null;
  signoff_at?: string | null;
  maturation_stage?: string;
  recorded_at?: string;
}

export interface ChannelReading {
  channel: string;
  value: number | null;
  unit: string;
  provenance_group: string;
  is_fault?: boolean;
  fault_code?: string | null;
  corroboration_status?: string;
}

export interface CausalObservationInput {
  observation_id?: string;
  tenant_id: string;
  asset_id: string;
  profile_id?: string;
  operating_context?: string;
  cycle_id: number;
  event_time: string;
  ingestion_time: string;
  available_time: string;
  channels: ChannelReading[];
  independent_inspection_present: boolean;
  inspection_provenance_group?: string | null;
  is_simulated: boolean;
}

export interface ActionEvaluationRequest {
  tenant_id: string;
  asset_id: string;
  profile_id?: string;
  proposed_action: ProposedActionType;
  cutoff_time?: string;
  cutoff_cycle: number;
  observations: CausalObservationInput[];
  baseline?: BaselineRecord;
  state_confidence?: number;
  simulate_engine_failure?: boolean;
}

export interface LaterOutcomeEvent {
  event_id: string;
  event_type: string;
  detail: string;
  recorded_by: string;
  recorded_at: string;
}

export interface DecisionRecord8Field {
  evaluation_id: string;
  record_id: string;
  tenant_id: string;
  asset_id: string;
  cutoff_cycle: number;
  evaluated_at: string;
  engine_version: string;
  proposed_action: string;
  evidence_available: string[];
  missing_evidence: string[];
  required_standard: string;
  verdict: AuthorityVerdict;
  rationale: string;
  decision_owner: {
    lotew_evaluator?: string;
    operational_owner?: string;
    evaluator?: string;
  };
  later_outcome: string;
  what_would_change_this: string;
  does_not_authorize_operation: boolean;
  independent_sources_count: number;
  excluded_fault_channels: string[];
  linked_events: LaterOutcomeEvent[];
  profile_id?: string;
  operating_context?: string | null;
  documented_time?: string | null;
  expires_at?: string | null;
  supersedes_decision_id?: string | null;
  superseded_by_expiry?: boolean;
  provisional_status?: string;
  canonical_data_sha256: string;
  previous_hash: string;
  block_hash: string;
  block_index: number;
}

export interface ActionStandardRule {
  action: ProposedActionType;
  standard_id: string;
  version: string;
  profile_id?: string;
  provisional_status?: string;
  required_channels: string[];
  freshness_max_cycles: number;
  freshness_ttl_seconds: number;
  requires_independent_inspection: boolean;
  requires_verified_baseline: boolean;
  blocks_act_on_active_alert: boolean;
  rule_source: string;
}

export interface ChainVerificationRequest {
  records: DecisionRecord8Field[];
  trusted_head_hash?: string | null;
}

export interface ChainVerificationEntry {
  record_id: string;
  block_index: number;
  content_hash_match: boolean;
  chain_link_match: boolean;
  status: string;
}

export interface ChainVerificationResponse {
  verified: boolean;
  head_match: boolean;
  reason: string;
  entries: ChainVerificationEntry[];
}

export interface DemoDecisionRecord {
  entry_type: 'decision_record';
  chain_id: string;
  seq: number;
  prev_hash: string;
  hash: string;
  record_id: string;
  proposed_action: string;
  evidence_available: string[];
  missing_evidence: string[];
  required_standard: string;
  verdict: DisplayVerdict;
  rationale: string;
  decision_owner: {
    operational_owner: string;
    evaluator: string;
  };
  later_outcome: string;
  metadata: {
    engine_version: string;
    configuration_version: string;
    evaluation_time: string;
    valid_until: string;
    evidence_refs: string[];
    what_would_change_this: string;
    scenario: string;
    data_label: string;
  };
}

export interface DemoLinkedEvent {
  entry_type: 'linked_event';
  chain_id: string;
  seq: number;
  prev_hash: string;
  hash: string;
  event_id: string;
  event_type: 'operator_decision' | 'execution' | 'outcome';
  links_to: string;
  cycle: number;
  text: string;
  owner: string;
  status: string;
  data_label: string;
}

export type DemoLedgerEntry = DemoDecisionRecord | DemoLinkedEvent;

export interface ExportedDemoRecordPackage {
  format: string;
  note: string;
  chain_id: string;
  position: number;
  entry: Omit<DemoLedgerEntry, 'hash'>;
  hash: string;
  hash_algorithm: string;
  canonical_encoding: string;
  trusted_head_at_export: string;
  backend_record?: DecisionRecord8Field;
}
