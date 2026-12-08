import { USE_MOCK_API } from '../../../core/constants/appConstants';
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
import { insurerRepositoryApi } from './insurerRepositoryApi';
import { insurerRepositoryMock } from './insurerRepositoryMock';

export interface InsurerRepository {
  getClaims(): Promise<ClaimItem[]>;
  evaluateReplay(req: ReplayEvaluationRequest): Promise<DecisionRecordResponse>;
  saveDetermination(req: ClaimDeterminationRequest): Promise<ClaimDeterminationResponse>;
  verifyChain(req: ChainVerificationRequest): Promise<ChainVerificationResponse>;
  getRecords(): Promise<DecisionRecord8Field[]>;
}

export const insurerRepository: InsurerRepository = USE_MOCK_API
  ? insurerRepositoryMock
  : insurerRepositoryApi;
