import { apiClient } from '../../../core/network/apiClient';
import { API_ENDPOINTS } from '../../../core/network/apiEndpoints';
import type {
  ChainVerificationRequest,
  ChainVerificationResponse,
  DecisionRecord8Field,
} from '../../../core/models/authority';
import type {
  ClaimDeterminationRequest,
  ClaimDeterminationResponse,
  DecisionRecordResponse,
  ReplayEvaluationRequest,
} from '../../../core/models/replay';
import type { ClaimItem } from '../../../core/models/workspace';
import type { InsurerRepository } from './insurerRepository';

export const insurerRepositoryApi: InsurerRepository = {
  async getClaims(): Promise<ClaimItem[]> {
    const res = await apiClient.get<ClaimItem[]>(API_ENDPOINTS.claims);
    return res.data;
  },
  async evaluateReplay(req: ReplayEvaluationRequest): Promise<DecisionRecordResponse> {
    const res = await apiClient.post<DecisionRecordResponse>(API_ENDPOINTS.replayEvaluate, req);
    return res.data;
  },
  async saveDetermination(req: ClaimDeterminationRequest): Promise<ClaimDeterminationResponse> {
    const res = await apiClient.post<ClaimDeterminationResponse>(
      API_ENDPOINTS.claimDetermine,
      req
    );
    return res.data;
  },
  async verifyChain(req: ChainVerificationRequest): Promise<ChainVerificationResponse> {
    const res = await apiClient.post<ChainVerificationResponse>(API_ENDPOINTS.recordsVerify, req);
    return res.data;
  },
  async getRecords(): Promise<DecisionRecord8Field[]> {
    const res = await apiClient.get<DecisionRecord8Field[]>(API_ENDPOINTS.records);
    return res.data;
  },
};
