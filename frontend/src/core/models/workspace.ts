export type TagTone = '' | 'green' | 'amber' | 'redtag' | 'blue';

export interface AdminOverviewResponse {
  tenants_count: number;
  assets_count: number;
  users_count: number;
  sealed_records_count: number;
  evidence_streams_count?: number;
  supabase_connected?: boolean;
  is_simulated_demo: boolean;
}

export interface TenantItem {
  id: string;
  name: string;
  industry: string;
  access: string;
}

export interface TenantCreateRequest {
  name: string;
  industry?: string;
  access?: string;
}

export interface DatasetItem {
  name: string;
  tenant: string;
  format: string;
  records: string;
  status: 'PILOT_ENABLED' | 'DEFERRED';
}

export interface DatasetsResponse {
  pilot_enabled: string;
  datasets: DatasetItem[];
}

export interface AssetItem {
  asset_id: string;
  tenant: string;
  type: string;
  components: string[];
  last?: string;
  status: string;
}

export interface AssetCreateRequest {
  asset_id: string;
  tenant_name: string;
  asset_type?: string;
  components: string[];
}

export interface UserItem {
  id: number;
  name: string;
  email: string;
  role: string;
  scope: string;
  status: string;
  active?: string;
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
  cycle: number;
  baseline_version: string;
  validity_status: string;
  note: string;
  channels: Array<{
    channel: string;
    value: number;
    unit: string;
    band: string;
  }>;
}

export interface TelemetryHistoryPoint {
  cycle: number;
  ps1: number | null;
  fs1: number;
  ts1: number;
}

export interface AssetTelemetryResponse {
  asset_id: string;
  cycle: number;
  provenance_group: string;
  source_count: number;
  source_backed_by?: string;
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
  asset_id: string;
  rental_party: string;
  component: string;
  amount_demo_usd: number;
  status: string;
}

export interface ClaimCreateRequest {
  asset_id: string;
  rental_party?: string;
  component_name: string;
  amount_demo_usd: number;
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
