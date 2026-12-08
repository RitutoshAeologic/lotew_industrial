import { DEMO_IDENTITIES } from '../../../core/constants/appConstants';
import type { ActionStandardRule, ProposedActionType } from '../../../core/models/authority';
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
import type { AdminRepository } from './adminRepository';

const mockTenants: TenantItem[] = [
  { id: 'TEN-001', name: 'Demo Rental Yard', industry: 'Equipment rental', access: 'Active' },
  { id: 'TEN-002', name: 'Demo Contractor Ltd', industry: 'Fleet operator', access: 'Active' },
  { id: 'TEN-003', name: 'Demo Insurer Co.', industry: 'Insurance', access: 'Read-only' },
  { id: 'TEN-004', name: 'Hydraulic Demo Lab', industry: 'Dataset sandbox', access: 'Sandbox' },
];

let mockUsers: UserItem[] = [
  { id: 1, name: 'Lotew Super Admin', email: 'admin@lotew.io', role: 'Platform admin', scope: 'All tenants', status: 'Active', active: 'Demo' },
  { id: 2, name: 'Rental Yard Manager', email: 'manager@yard.example.test', role: 'Asset owner', scope: 'Demo Rental Yard', status: 'Active', active: 'Demo' },
  { id: 3, name: 'Fleet Operator', email: 'operator@contractor.example.test', role: 'Operator', scope: 'Demo Contractor Ltd', status: 'Active', active: 'Demo' },
  { id: 4, name: 'Insurer Claims Adjuster', email: 'claims@insurer.example.test', role: 'Insurer read-only', scope: 'Demo Insurer Co.', status: 'Active', active: 'Demo' },
];

const mockAssets: AssetItem[] = [
  { asset_id: 'EX-204', tenant: 'Demo Rental Yard', type: 'Excavator', components: ['Axial piston main pump', 'Hydraulic circuit'], last: 'Demo', status: 'Active' },
  { asset_id: 'BOB-018', tenant: 'Demo Rental Yard', type: 'Skid-steer loader', components: ['Hydraulic circuit'], last: 'Demo', status: 'Active' },
  { asset_id: 'EX-117', tenant: 'Demo Contractor Ltd', type: 'Excavator', components: ['Main boom cylinder'], last: 'Demo', status: 'In operation' },
  { asset_id: 'HYD-RIG-01', tenant: 'Hydraulic Demo Lab', type: 'Test rig', components: ['Hydraulic test circuit'], last: 'Demo', status: 'Sandbox' },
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
      tenants_count: mockTenants.length,
      assets_count: mockAssets.length,
      users_count: mockUsers.length,
      sealed_records_count: sealedCount,
      is_simulated_demo: true,
    };
  },

  async getTenants(): Promise<TenantItem[]> {
    return [...mockTenants];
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
      pilot_enabled: 'UCI Hydraulic Systems',
      datasets: [
        { name: 'UCI Hydraulic Systems', tenant: 'Hydraulic Demo Lab', format: 'CSV / TXT', records: '2,205 cycles (as typed; backend count not confirmed)', status: 'PILOT_ENABLED' },
        { name: 'MetroPT-3', tenant: 'Not enabled', format: 'CSV', records: '—', status: 'DEFERRED' },
        { name: 'SCANIA Component X', tenant: 'Not enabled', format: 'CSV', records: '—', status: 'DEFERRED' },
        { name: 'Petrobras 3W', tenant: 'Not enabled', format: 'Parquet', records: '—', status: 'DEFERRED' },
      ],
    };
  },

  async getAssets(tenantName?: string): Promise<AssetItem[]> {
    if (tenantName) {
      return mockAssets.filter((a) => a.tenant === tenantName);
    }
    return [...mockAssets];
  },

  async createAsset(req: AssetCreateRequest): Promise<AssetItem> {
    const item: AssetItem = {
      asset_id: req.asset_id,
      tenant: req.tenant_name,
      type: req.asset_type || 'Not specified',
      components: req.components,
      last: 'Just now',
      status: 'Active',
    };
    mockAssets.unshift(item);
    return item;
  },

  async getStandards(): Promise<{
    status: string;
    standards: Record<ProposedActionType, ActionStandardRule>;
    custom_standards?: CustomActionStandard[];
  }> {
    return {
      status: 'ILLUSTRATIVE_DEMO_STANDARDS',
      custom_standards: [...mockCustomStandards],
      standards: {
        INSPECT_PUMP: {
          action: 'INSPECT_PUMP',
          standard_id: 'STD-INSPECT',
          version: 'v0.1-demo',
          required_channels: ['PS1', 'FS1'],
          freshness_max_cycles: 6,
          freshness_ttl_seconds: 3600,
          requires_independent_inspection: false,
          requires_verified_baseline: false,
          blocks_act_on_active_alert: false,
          rule_source: 'ILLUSTRATIVE_HYDRAULIC_STANDARD',
        },
        REPLACE_PUMP: {
          action: 'REPLACE_PUMP',
          standard_id: 'STD-REPLACE',
          version: 'v0.1-demo',
          required_channels: ['PS1', 'FS1'],
          freshness_max_cycles: 6,
          freshness_ttl_seconds: 3600,
          requires_independent_inspection: true,
          requires_verified_baseline: false,
          blocks_act_on_active_alert: false,
          rule_source: 'ILLUSTRATIVE_HYDRAULIC_STANDARD',
        },
        CONTINUE_OPERATION: {
          action: 'CONTINUE_OPERATION',
          standard_id: 'STD-CONTINUE',
          version: 'v0.1-demo',
          required_channels: ['PS1', 'FS1', 'TS1'],
          freshness_max_cycles: 6,
          freshness_ttl_seconds: 3600,
          requires_independent_inspection: false,
          requires_verified_baseline: true,
          blocks_act_on_active_alert: true,
          rule_source: 'ILLUSTRATIVE_HYDRAULIC_STANDARD',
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
