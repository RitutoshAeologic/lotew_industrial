import { apiClient } from '../../../core/network/apiClient';
import { API_ENDPOINTS } from '../../../core/network/apiEndpoints';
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
import type { AdminRepository, GetTenantsOptions } from './adminRepository';

export const adminRepositoryApi: AdminRepository = {
  async getOverview(): Promise<AdminOverviewResponse> {
    const res = await apiClient.get<AdminOverviewResponse>(API_ENDPOINTS.adminOverview);
    return res.data;
  },
  async getTenants(options?: GetTenantsOptions): Promise<TenantItem[]> {
    const customerOnly = options?.customerOnly ?? true;
    const includeDeferred = options?.includeDeferred ?? false;
    const res = await apiClient.get<TenantItem[]>(API_ENDPOINTS.tenants, {
      params: {
        ...(customerOnly ? { customer_only: true } : {}),
        ...(includeDeferred ? { include_deferred: true } : {}),
      },
    });
    return res.data;
  },
  async createTenant(req: TenantCreateRequest): Promise<TenantItem> {
    const res = await apiClient.post<TenantItem>(API_ENDPOINTS.tenants, req);
    return res.data;
  },
  async getDatasets(): Promise<DatasetsResponse> {
    const res = await apiClient.get<DatasetsResponse>(API_ENDPOINTS.datasets);
    return res.data;
  },
  async activateProfile(profileId: string): Promise<{ status: string; active_profile_id: string; active_profile_ids?: string[] }> {
    const res = await apiClient.post<{ status: string; active_profile_id: string; active_profile_ids?: string[] }>(
      API_ENDPOINTS.datasetActivate(profileId)
    );
    return res.data;
  },
  async deactivateProfile(profileId: string): Promise<{ status: string; active_profile_id: string; active_profile_ids?: string[] }> {
    const res = await apiClient.post<{ status: string; active_profile_id: string; active_profile_ids?: string[] }>(
      API_ENDPOINTS.datasetDeactivate(profileId)
    );
    return res.data;
  },
  async getAssets(tenantName?: string): Promise<AssetItem[]> {
    const res = await apiClient.get<AssetItem[]>(API_ENDPOINTS.assets, {
      params: tenantName ? { tenant_name: tenantName } : undefined,
    });
    return res.data;
  },
  async createAsset(req: AssetCreateRequest, zipFile?: File | null): Promise<AssetItem> {
    const res = await apiClient.post<AssetItem>(API_ENDPOINTS.assets, req);
    if (zipFile) {
      const formData = new FormData();
      formData.append('file', zipFile);
      formData.append('tenant_id', res.data.tenant_id || req.tenant_name);
      formData.append('asset_id', res.data.asset_id);
      await apiClient.post(API_ENDPOINTS.evidenceUploadRigZip, formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
    }
    return res.data;
  },
  async appendAssetComponents(assetId: string, components: string[]): Promise<AssetItem> {
    const res = await apiClient.post<AssetItem>(API_ENDPOINTS.assetComponents(assetId), {
      components,
    });
    return res.data;
  },
  async getStandards(): Promise<{
    status: string;
    active_profile_id?: string;
    standards: Record<string, ActionStandardRule>;
    custom_standards?: CustomActionStandard[];
  }> {
    const res = await apiClient.get<{
      status: string;
      active_profile_id?: string;
      standards: Record<string, ActionStandardRule>;
      custom_standards?: CustomActionStandard[];
    }>(API_ENDPOINTS.authorityStandards);
    return res.data;
  },
  async createStandard(req: CustomActionStandard): Promise<CustomActionStandard> {
    const res = await apiClient.post<CustomActionStandard>(API_ENDPOINTS.authorityStandards, req);
    return res.data;
  },
  async getHealth(): Promise<{
    status: string;
    storage_mode: string;
    cycles_count: number;
    dataset_available: boolean;
  }> {
    const res = await apiClient.get<{
      status: string;
      storage_mode: string;
      cycles_count: number;
      dataset_available: boolean;
    }>(API_ENDPOINTS.health);
    return res.data;
  },
  async getUsers(): Promise<UserItem[]> {
    const res = await apiClient.get<UserItem[]>(API_ENDPOINTS.users);
    return res.data;
  },
  async createUser(req: UserCreateRequest): Promise<UserItem> {
    const res = await apiClient.post<UserItem>(API_ENDPOINTS.users, req);
    return res.data;
  },
  async updateUser(userId: number, req: UserUpdateRequest): Promise<UserItem> {
    const res = await apiClient.patch<UserItem>(API_ENDPOINTS.userById(userId), req);
    return res.data;
  },
  async deleteUser(userId: number): Promise<void> {
    await apiClient.delete(API_ENDPOINTS.userById(userId));
  },
};
