import { USE_MOCK_API } from '../../../core/constants/appConstants';
import type {
  AssetAssignmentsResponse,
  AssetBaselineResponse,
  AssetItem,
  BaselineCreateRequest,
  ClaimCreateRequest,
  ClaimItem,
  InsurerAccountItem,
  PostRepairSignoffRequest,
  PostRepairSignoffResponse,
} from '../../../core/models/workspace';
import { yardRepositoryApi } from './yardRepositoryApi';
import { yardRepositoryMock } from './yardRepositoryMock';

export interface YardRepository {
  getYardAssets(): Promise<AssetItem[]>;
  getAssetAssignments(assetId: string): Promise<AssetAssignmentsResponse>;
  updateAssetAssignments(assetId: string, operatorEmails: string[]): Promise<AssetAssignmentsResponse>;
  getInsurerAccounts(): Promise<InsurerAccountItem[]>;
  getBaseline(assetId: string, version?: string): Promise<AssetBaselineResponse>;
  saveBaseline(assetId: string, req: BaselineCreateRequest): Promise<AssetBaselineResponse>;
  verifyBaselineSignoff(assetId: string, req: PostRepairSignoffRequest): Promise<PostRepairSignoffResponse>;
  getClaims(): Promise<ClaimItem[]>;
  createClaim(req: ClaimCreateRequest): Promise<ClaimItem>;
}

export const yardRepository: YardRepository = USE_MOCK_API ? yardRepositoryMock : yardRepositoryApi;
