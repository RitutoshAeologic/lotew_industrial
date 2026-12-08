import { USE_MOCK_API } from '../../../core/constants/appConstants';
import type {
  AssetBaselineResponse,
  AssetItem,
  BaselineCreateRequest,
  ClaimCreateRequest,
  ClaimItem,
} from '../../../core/models/workspace';
import { yardRepositoryApi } from './yardRepositoryApi';
import { yardRepositoryMock } from './yardRepositoryMock';

export interface YardRepository {
  getYardAssets(): Promise<AssetItem[]>;
  getBaseline(assetId: string): Promise<AssetBaselineResponse>;
  saveBaseline(assetId: string, req: BaselineCreateRequest): Promise<AssetBaselineResponse>;
  getClaims(): Promise<ClaimItem[]>;
  createClaim(req: ClaimCreateRequest): Promise<ClaimItem>;
}

export const yardRepository: YardRepository = USE_MOCK_API ? yardRepositoryMock : yardRepositoryApi;
