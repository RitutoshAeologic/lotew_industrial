import { apiClient } from '../../../core/network/apiClient';
import { API_ENDPOINTS } from '../../../core/network/apiEndpoints';
import type {
  AssetBaselineResponse,
  AssetItem,
  BaselineCreateRequest,
  ClaimCreateRequest,
  ClaimItem,
  PostRepairSignoffRequest,
  PostRepairSignoffResponse,
} from '../../../core/models/workspace';
import type { YardRepository } from './yardRepository';

export const yardRepositoryApi: YardRepository = {
  async getYardAssets(): Promise<AssetItem[]> {
    const res = await apiClient.get<AssetItem[]>(API_ENDPOINTS.assets);
    return res.data;
  },
  async getBaseline(assetId: string, version?: string): Promise<AssetBaselineResponse> {
    const res = await apiClient.get<AssetBaselineResponse>(API_ENDPOINTS.assetBaseline(assetId), {
      params: version ? { version } : undefined,
    });
    return res.data;
  },
  async saveBaseline(assetId: string, req: BaselineCreateRequest): Promise<AssetBaselineResponse> {
    const res = await apiClient.post<AssetBaselineResponse>(
      API_ENDPOINTS.assetBaseline(assetId),
      req
    );
    return res.data;
  },
  async verifyBaselineSignoff(
    assetId: string,
    req: PostRepairSignoffRequest
  ): Promise<PostRepairSignoffResponse> {
    const res = await apiClient.post<PostRepairSignoffResponse>(
      API_ENDPOINTS.assetBaselineSignoff(assetId),
      req
    );
    return res.data;
  },
  async getClaims(): Promise<ClaimItem[]> {
    const res = await apiClient.get<ClaimItem[]>(API_ENDPOINTS.claims);
    return res.data;
  },
  async createClaim(req: ClaimCreateRequest): Promise<ClaimItem> {
    const res = await apiClient.post<ClaimItem>(API_ENDPOINTS.claims, req);
    return res.data;
  },
};
