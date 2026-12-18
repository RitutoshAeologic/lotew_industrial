import type { InviteCreateResponse } from './authority';

export type TagTone = '' | 'green' | 'amber' | 'redtag' | 'blue';

export interface AdminOverviewResponse {
  tenants_count: number;
  assets_count: number;
  users_count: number;
  sealed_records_count: number;
  evidence_streams_count?: number;
  active_profile_id?: string;
  active_dataset?: string;
  supabase_connected?: boolean;
  is_simulated_demo: boolean;
}

export interface TenantItem {
  id: string;
  name: string;
  industry: string;
  access: string;
  manager_invite?: InviteCreateResponse;
}

export interface TenantCreateRequest {
  name: string;
  industry?: string;
  access?: string;
  manager_name?: string;
  manager_email?: string;
}

export interface ChannelSpec {
  channel: string;
  label: string;
  unit: string;
  component: string;
  role: string;
  safe_loaded?: [number, number] | null;
  safe_unloaded?: [number, number] | null;
  safe_min?: number | null;
  safe_max?: number | null;
  fault_value?: number | null;
}

export interface WindowConfig {
  sampling_interval_seconds: number;
  window_duration_seconds: number;
  replay_point_resolution_seconds: number;
  gap_threshold_seconds: number;
  stale_ttl_seconds: number;
}

export interface DatasetProfile {
  profile_id: string;
  display_name: string;
  asset_class: string;
  adapter_key: string;
  is_active: boolean;
  status: string;
  provisional_status: string;
  provisional_notes?: string | null;
  channels: ChannelSpec[];
  operating_modes: string[];
  chart_primary_channels: string[];
  default_thresholds: Record<string, unknown>;
  window_config: WindowConfig;
  action_standard_ids: string[];
}

export interface MetroEpisodeMeta {
  episode_id: string;
  title: string;
  start_utc: string;
  end_utc: string;
  baseline_id: string;
  provisional_status: string;
}

export interface DatasetItem {
  profile_id?: string;
  name: string;
  tenant: string;
  format: string;
  records: string;
  status: 'PILOT_ENABLED' | 'DEFERRED' | 'ACTIVE' | 'STANDBY';
  asset_class?: string;
  provisional_status?: string;
  window_config?: WindowConfig;
}

export interface DatasetsResponse {
  pilot_enabled: string;
  active_profile_id?: string;
  active_profile_ids?: string[];
  active_profile?: DatasetProfile;
  profiles?: DatasetProfile[];
  episodes?: MetroEpisodeMeta[];
  datasets: DatasetItem[];
}

export interface AssetItem {
  asset_id: string;
  asset_name?: string;
  tenant_id?: string;
  tenant: string;
  type: string;
  profile_id?: string;
  operating_context?: string;
  components: string[];
  last?: string;
  status: string;
  assigned_operators?: string[];
}

export interface AssetAssignmentsResponse {
  asset_id: string;
  tenant_id: string;
  operator_emails: string[];
}

export interface InsurerAccountItem {
  email: string;
  name: string;
  insurer_org_id: string;
  status: string;
}

export interface OperatorObservationResponse {
  evidence_id: string | null;
  tenant_id: string;
  asset_id: string;
  component_id: string;
  submission_type: string;
  validation_status: string;
  quality_flag: string;
  raw_file_sha256: string;
  reason: string;
  submitted_by: string;
  submitted_at: string;
}

export interface AssetCreateRequest {
  asset_id?: string;
  asset_name: string;
  tenant_name: string;
  asset_type?: string;
  profile_id?: string;
  components: string[];
}

export interface UserItem {
  id: number;
  name: string;
  email: string;
  role: string;
  tenant_id?: string;
  scope: string;
  user_scope?: 'PLATFORM_INTERNAL' | 'TENANT_SCOPED';
  insurer_org_id?: string | null;
  status: string;
  active?: string;
  last_login_at?: string | null;
}

export interface UserCreateRequest {
  name: string;
  email: string;
  role: string;
  scope: string;
}

export interface UserUpdateRequest {
  role?: string;
  scope?: string;
  status?: string;
}

export interface AssetBaselineResponse {
  asset_id: string;
  baseline_id?: string;
  profile_id?: string;
  cycle: number;
  baseline_version: string;
  validity_status: string;
  maturation_stage?: string;
  clean_active_windows?: number;
  required_active_windows?: number;
  intervention_documented?: boolean;
  intervention_reference?: string | null;
  inspection_requirements_satisfied?: boolean;
  independently_verified?: boolean;
  signoff_actor?: string | null;
  signoff_at?: string | null;
  signoff_is_simulated?: boolean;
  note: string;
  channels: Array<{
    channel: string;
    value: number;
    unit: string;
    band: string;
  }>;
}

export interface PostRepairSignoffRequest {
  asset_id: string;
  baseline_id: string;
  verifier_id: string;
  notes?: string;
}

export interface PostRepairSignoffResponse {
  baseline_id: string;
  asset_id: string;
  validity_status: string;
  maturation_stage: string;
  clean_active_windows: number;
  required_active_windows: number;
  independently_verified: boolean;
  signoff_actor?: string | null;
  signoff_at?: string | null;
  message: string;
}

export interface ExpiryStatusResponse {
  asset_id: string;
  checked_at: string;
  ttl_seconds: number;
  last_telemetry_at?: string | null;
  active_decision_id?: string | null;
  active_verdict?: string | null;
  expires_at?: string | null;
  remaining_seconds?: number | null;
  is_expired: boolean;
  superseded_by_decision_id?: string | null;
  sweeper_enabled: boolean;
}

export interface TelemetryHistoryPoint {
  cycle: number;
  timestamp?: string;
  operating_context?: string;
  values?: Record<string, number | null>;
  ps1?: number | null;
  fs1?: number;
  ts1?: number;
}

export interface AssetTelemetryResponse {
  asset_id: string;
  profile_id?: string;
  episode_id?: string;
  operating_context?: string;
  wait_restrictions?: string[];
  cycle: number;
  timestamp?: string;
  provenance_group: string;
  source_count: number;
  source_backed_by?: string;
  chart_channels?: string[];
  expiry_status?: ExpiryStatusResponse;
  channels: Array<{
    channel: string;
    value: number;
    unit: string;
    delta_pct: number;
  }>;
  history_series: TelemetryHistoryPoint[];
}

export interface ClaimItem {
  claim_id: string;
  tenant_id?: string;
  asset_id: string;
  rental_party: string;
  component: string;
  amount_demo_usd: number;
  status: string;
  incident_start_time?: string | null;
  incident_end_time?: string | null;
  lead_in_hours?: number;
  assigned_insurer_id?: string | null;
  assigned_insurer_name?: string | null;
  assigned_reviewer_email?: string | null;
  baseline_id?: string | null;
  replay_scope?: string;
}

export interface ClaimCreateRequest {
  asset_id: string;
  rental_party?: string;
  component_name: string;
  amount_demo_usd: number;
  incident_start_time?: string;
  incident_end_time?: string;
  lead_in_hours?: number;
  assigned_insurer_id?: string;
  assigned_insurer_name?: string;
  assigned_reviewer_email?: string;
  baseline_id?: string;
  replay_scope?: string;
}

export interface OperatorDecisionLogItem {
  time: string;
  asset: string;
  observed: string;
  verdict: string;
  decision: string;
  owner: string;
  exec: string;
  outcome: string;
}

export interface OperatorHistoryItem {
  title: string;
  detail: string;
  timestamp: string;
}

export interface CustomActionStandard {
  standard_id: string;
  version: string;
  proposed_action: string;
  required_channels: string[];
  freshness_max_cycles: number;
  freshness_ttl_seconds: number;
  requires_independent_inspection: boolean;
  requires_verified_baseline: boolean;
  rule_source: string;
}

export interface BaselineCreateRequest {
  cycle: number;
  note: string;
  channels?: Array<{
    channel: string;
    value: number;
    unit: string;
    band: string;
  }>;
}
