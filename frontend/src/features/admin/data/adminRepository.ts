import { USE_MOCK_API } from '../../../core/constants/appConstants';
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
import { adminRepositoryApi } from './adminRepositoryApi';
import { adminRepositoryMock } from './adminRepositoryMock';

export interface GetTenantsOptions {
  customerOnly?: boolean;
  includeDeferred?: boolean;
}

export interface AdminRepository {
  getOverview(): Promise<AdminOverviewResponse>;
  getTenants(options?: GetTenantsOptions): Promise<TenantItem[]>;
  createTenant(req: TenantCreateRequest): Promise<TenantItem>;
  getDatasets(): Promise<DatasetsResponse>;
  activateProfile(profileId: string): Promise<{ status: string; active_profile_id: string; active_profile_ids?: string[] }>;
  deactivateProfile(profileId: string): Promise<{ status: string; active_profile_id: string; active_profile_ids?: string[] }>;
  getAssets(tenantName?: string): Promise<AssetItem[]>;
  createAsset(req: AssetCreateRequest, zipFile?: File | null): Promise<AssetItem>;
  appendAssetComponents(assetId: string, components: string[]): Promise<AssetItem>;
  getStandards(): Promise<{
    status: string;
    active_profile_id?: string;
    standards: Record<string, ActionStandardRule>;
    custom_standards?: CustomActionStandard[];
  }>;
  createStandard(req: CustomActionStandard): Promise<CustomActionStandard>;
  getHealth(): Promise<{ status: string; storage_mode: string; cycles_count: number; dataset_available: boolean }>;
  getUsers(): Promise<UserItem[]>;
  createUser(req: UserCreateRequest): Promise<UserItem>;
  updateUser(userId: number, req: UserUpdateRequest): Promise<UserItem>;
  deleteUser(userId: number): Promise<void>;
}

export const adminRepository: AdminRepository = USE_MOCK_API
  ? adminRepositoryMock
  : adminRepositoryApi;
