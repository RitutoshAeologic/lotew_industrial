import { DEMO_IDENTITIES } from '../../../core/constants/appConstants';
import type { ActionStandardRule } from '../../../core/models/authority';
import type {
  AdminOverviewResponse,
  AssetCreateRequest,
  AssetItem,
  CustomActionStandard,
  DatasetsResponse,
  TenantCreateRequest,
  TenantItem,
  UserCreateRequest,
  UserItem,
  UserUpdateRequest,
} from '../../../core/models/workspace';
import { NetworkException } from '../../../core/network/networkException';
import { useLedgerStore } from '../../../core/store/useLedgerStore';
import type { AdminRepository, GetTenantsOptions } from './adminRepository';

const mockTenants: TenantItem[] = [
  { id: 'metro_porto', name: 'Metro do Porto — Fleet Engineering', industry: 'Rail Pneumatic Fleet', access: 'Active' },
  { id: 'hydraulic_lab', name: 'UCI Hydraulic Systems Test Rig', industry: 'Dataset benchmark (Deferred)', access: 'DEFERRED' },
];

const NON_CUSTOMER_TENANT_IDS = new Set(['lotew_platform', 'metro_insurer', 'metro_ops']);
const STANDBY_DATASET_TENANT_IDS = new Set(['hydraulic_lab', 'scania_fleet', 'petrobras_3w']);

function isCustomerTenantMock(t: TenantItem, includeDeferred: boolean): boolean {
  const tid = (t.id || '').trim();
  const ind = (t.industry || '').trim().toLowerCase();
  const acc = (t.access || '').trim().toUpperCase();
  if (NON_CUSTOMER_TENANT_IDS.has(tid) || tid.toUpperCase().startsWith('INS-') || ind === 'insurance' || ind === 'platform governance') {
    return false;
  }
  if (!includeDeferred && (STANDBY_DATASET_TENANT_IDS.has(tid) || acc === 'DEFERRED')) {
    return false;
  }
  return true;
}

let mockUsers: UserItem[] = [
  { id: 1, name: 'Lotew Super Admin', email: 'admin@lotew.io', role: 'Platform admin', scope: 'All tenants', status: 'Active', active: 'Active' },
  { id: 2, name: 'Metro Fleet Engineer', email: 'fleet@metro-porto.example.test', role: 'Asset owner', scope: 'Metro do Porto — Fleet Engineering', status: 'Active', active: 'Active' },
  { id: 3, name: 'Control Room Operator', email: 'operator@metro-ops.example.test', role: 'Operator', scope: 'Metro Operations Control', status: 'Active', active: 'Active' },
  { id: 4, name: 'Equipment Underwriting Reviewer', email: 'claims@metro-insurer.example.test', role: 'Insurer read-only', scope: 'Transit Equipment Insurer (Read-Only)', status: 'Active', active: 'Active' },
];

const mockAssets: AssetItem[] = [
  { asset_id: 'APU-TRN-01', tenant: 'Metro do Porto — Fleet Engineering', type: 'Rotary Screw Air Compressor (APU)', profile_id: 'metropt3_air_compressor', operating_context: 'LOADED', components: ['Air Compressor', 'Dryer Towers', 'Oil Cooling Circuit'], last: 'Apr 18 · W.4', status: 'Active' },
  { asset_id: 'APU-TRN-02', tenant: 'Metro do Porto — Fleet Engineering', type: 'Rotary Screw Air Compressor (APU)', profile_id: 'metropt3_air_compressor', operating_context: 'UNLOADED', components: ['Air Compressor', 'Dryer Towers'], last: 'Feb 1 · W.1', status: 'Active' },
  { asset_id: 'APU-TRN-03', tenant: 'Metro Operations Control', type: 'Rotary Screw Air Compressor (APU)', profile_id: 'metropt3_air_compressor', operating_context: 'LOADED', components: ['Air Compressor', 'Dryer Valve DV'], last: 'Jul 15–16 · W.6', status: 'In operation' },
  { asset_id: 'APU-TRN-04', tenant: 'Metro Operations Control', type: 'Rotary Screw Air Compressor (APU)', profile_id: 'metropt3_air_compressor', operating_context: 'SENSOR_GAP', components: ['Air Compressor', 'Oil Level Sensor'], last: 'Jun 5–8 · W.2', status: 'Inspection due' },
];

const mockCustomStandards: CustomActionStandard[] = [];

export const adminRepositoryMock: AdminRepository = {
  async getOverview(): Promise<AdminOverviewResponse> {
    const ledger = useLedgerStore.getState().ledger;
    const sealedCount = Object.values(ledger).reduce(
      (sum, arr) => sum + arr.filter((e) => e.entry_type === 'decision_record').length,
      0
    );
    return {
      tenants_count: mockTenants.filter((t) => isCustomerTenantMock(t, false)).length,
      assets_count: mockAssets.length,
      users_count: mockUsers.length,
      sealed_records_count: sealedCount,
      is_simulated_demo: true,
    };
  },

  async getTenants(options?: GetTenantsOptions): Promise<TenantItem[]> {
    const customerOnly = options?.customerOnly ?? true;
    const includeDeferred = options?.includeDeferred ?? false;
    if (!customerOnly) {
      return [...mockTenants];
    }
    return mockTenants.filter((t) => isCustomerTenantMock(t, includeDeferred));
  },

  async createTenant(req: TenantCreateRequest): Promise<TenantItem> {
    const item: TenantItem = {
      id: `TEN-00${mockTenants.length + 1}`,
      name: req.name,
      industry: req.industry || 'Equipment rental',
      access: req.access || 'Active',
    };
    mockTenants.push(item);
    return item;
  },

  async getDatasets(): Promise<DatasetsResponse> {
    return {
      pilot_enabled: 'MetroPT-3 Air Production Unit (APU)',
      active_profile_id: 'metropt3_air_compressor',
      datasets: [
        { profile_id: 'metropt3_air_compressor', name: 'MetroPT-3 Air Production Unit (APU)', tenant: 'Metro do Porto — Fleet Engineering', format: 'CSV / ZSTD Parquet', records: '1,516,948 master CSV rows · 44,518 episode rows', status: 'PILOT_ENABLED', asset_class: 'AIR_COMPRESSOR', provisional_status: 'PROVISIONAL_ILLUSTRATIVE' },
        { profile_id: 'uci_hydraulic_test_bench', name: 'UCI Hydraulic Test Bench (Deferred)', tenant: 'Hydraulic Demo Lab', format: 'TXT / Parquet', records: '2,205 cycles (Deferred)', status: 'DEFERRED', asset_class: 'HYDRAULIC_RIG' },
        { profile_id: 'scania_fleet', name: 'SCANIA Component X Fleet (Deferred)', tenant: 'Deferred Registry', format: 'CSV / Parquet', records: 'Schema adapter registered', status: 'DEFERRED', asset_class: 'HEAVY_TRUCK_APU' },
        { profile_id: 'petrobras_3w', name: 'Petrobras 3W Oil Well (Deferred)', tenant: 'Deferred Registry', format: 'CSV / Parquet', records: 'Schema adapter registered', status: 'DEFERRED', asset_class: 'OFFSHORE_WELL' },
      ],
    };
  },

  async activateProfile(profileId: string): Promise<{ status: string; active_profile_id: string }> {
    return { status: 'ACTIVATED', active_profile_id: profileId };
  },

  async getAssets(tenantName?: string): Promise<AssetItem[]> {
    if (tenantName) {
      return mockAssets.filter((a) => a.tenant === tenantName);
    }
    return [...mockAssets];
  },

  async createAsset(req: AssetCreateRequest): Promise<AssetItem> {
    const generatedId =
      req.asset_id?.trim() ||
      `AST-${String(mockAssets.length + 1).padStart(3, '0')}-${Math.random().toString(16).slice(2, 6).toUpperCase()}`;
    const item: AssetItem = {
      asset_id: generatedId,
      asset_name: req.asset_name.trim() || generatedId,
      tenant: req.tenant_name,
      type: req.asset_type || 'Not specified',
      components: req.components,
      last: 'Just now',
      status: 'Active',
    };
    mockAssets.unshift(item);
    return item;
  },

  async appendAssetComponents(assetId: string, components: string[]): Promise<AssetItem> {
    const idx = mockAssets.findIndex((a) => a.asset_id === assetId);
    if (idx < 0) throw new Error(`Asset '${assetId}' not found.`);
    const existing = mockAssets[idx];
    const existingLow = new Set(existing.components.map((c) => c.trim().toLowerCase()));
    const toAdd = components
      .map((c) => c.trim())
      .filter((c) => c && !existingLow.has(c.toLowerCase()));
    const updated: AssetItem = {
      ...existing,
      components: [...existing.components, ...toAdd],
      last: 'Just now',
    };
    mockAssets[idx] = updated;
    return updated;
  },

  async getStandards(): Promise<{
    status: string;
    active_profile_id?: string;
    standards: Record<string, ActionStandardRule>;
    custom_standards?: CustomActionStandard[];
  }> {
    return {
      status: 'PROVISIONAL_ILLUSTRATIVE',
      active_profile_id: 'metropt3_air_compressor',
      custom_standards: [...mockCustomStandards],
      standards: {
        INSPECT_COMPRESSOR: {
          action: 'INSPECT_COMPRESSOR',
          standard_id: 'STD-COMP-INSP-v1',
          version: '1.0.0-provisional',
          required_channels: ['TP2', 'TP3', 'Oil_temperature', 'Motor_current', 'COMP'],
          freshness_max_cycles: 90,
          freshness_ttl_seconds: 900,
          requires_independent_inspection: false,
          requires_verified_baseline: true,
          blocks_act_on_active_alert: false,
          rule_source: 'PROVISIONAL_ILLUSTRATIVE',
        },
        CONTINUE_OPERATION: {
          action: 'CONTINUE_OPERATION',
          standard_id: 'STD-COMP-CONT-v1',
          version: '1.0.0-provisional',
          required_channels: ['TP2', 'TP3', 'Oil_temperature', 'Motor_current', 'LPS', 'Oil_level'],
          freshness_max_cycles: 90,
          freshness_ttl_seconds: 900,
          requires_independent_inspection: false,
          requires_verified_baseline: true,
          blocks_act_on_active_alert: true,
          rule_source: 'PROVISIONAL_ILLUSTRATIVE',
        },
        POST_REPAIR_RESTART: {
          action: 'POST_REPAIR_RESTART',
          standard_id: 'STD-COMP-RESTART-v1',
          version: '1.0.0-provisional',
          required_channels: ['TP2', 'TP3', 'Oil_temperature', 'Motor_current', 'LPS', 'Oil_level'],
          freshness_max_cycles: 90,
          freshness_ttl_seconds: 900,
          requires_independent_inspection: true,
          requires_verified_baseline: true,
          blocks_act_on_active_alert: true,
          rule_source: 'PROVISIONAL_ILLUSTRATIVE',
        },
        ISOLATE_OR_REPAIR: {
          action: 'ISOLATE_OR_REPAIR',
          standard_id: 'STD-COMP-REPAIR-v1',
          version: '1.0.0-provisional',
          required_channels: ['TP2', 'Oil_temperature', 'DV_pressure', 'LPS', 'Oil_level'],
          freshness_max_cycles: 90,
          freshness_ttl_seconds: 900,
          requires_independent_inspection: true,
          requires_verified_baseline: false,
          blocks_act_on_active_alert: false,
          rule_source: 'PROVISIONAL_ILLUSTRATIVE',
        },
      },
    };
  },

  async createStandard(req: CustomActionStandard): Promise<CustomActionStandard> {
    mockCustomStandards.push(req);
    return req;
  },

  async getHealth() {
    return {
      status: 'HEALTHY',
      storage_mode: 'BROWSER_MOCK',
      cycles_count: 2205,
      dataset_available: true,
    };
  },

  async getUsers(): Promise<UserItem[]> {
    return [...mockUsers];
  },

  async createUser(req: UserCreateRequest): Promise<UserItem> {
    const newId = mockUsers.reduce((max, u) => Math.max(max, u.id), 0) + 1;
    const item: UserItem = {
      id: newId,
      name: req.name,
      email: req.email,
      role: req.role,
      scope: req.scope,
      status: 'Active',
      active: 'Just now',
    };
    mockUsers.push(item);
    return item;
  },

  async updateUser(userId: number, req: UserUpdateRequest): Promise<UserItem> {
    const found = mockUsers.find((u) => u.id === userId);
    if (!found) {
      throw new NetworkException('User not found', 404, false);
    }
    if (req.role !== undefined) found.role = req.role;
    if (req.scope !== undefined) found.scope = req.scope;
    if (req.status !== undefined) found.status = req.status;
    return { ...found };
  },

  async deleteUser(userId: number): Promise<void> {
    const found = mockUsers.find((u) => u.id === userId);
    if (!found) {
      throw new NetworkException('User not found', 404, false);
    }
    if (found.email === DEMO_IDENTITIES.PRIMARY_ADMIN_EMAIL) {
      throw new NetworkException('Cannot delete primary Platform Administrator.', 400, false);
    }
    mockUsers = mockUsers.filter((u) => u.id !== userId);
  },
};
