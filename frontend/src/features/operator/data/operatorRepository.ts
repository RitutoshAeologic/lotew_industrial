import { USE_MOCK_API } from '../../../core/constants/appConstants';
import type {
  ActionEvaluationRequest,
  DecisionRecord8Field,
  LaterOutcomeEvent,
} from '../../../core/models/authority';
import type { AlertActionRequest, AlertActionResponse } from '../../../core/models/replay';
import type {
  AssetTelemetryResponse,
  ExpiryStatusResponse,
  OperatorDecisionLogItem,
  OperatorHistoryItem,
} from '../../../core/models/workspace';
import { operatorRepositoryApi } from './operatorRepositoryApi';
import { operatorRepositoryMock } from './operatorRepositoryMock';

export interface OperatorRepository {
  getTelemetry(assetId: string, episode?: string): Promise<AssetTelemetryResponse>;
  getExpiryStatus(assetId: string, triggerSweep?: boolean): Promise<ExpiryStatusResponse>;
  ingestCycle(cycleId: number, tenantId: string, assetId: string): Promise<void>;
  evaluateAction(req: ActionEvaluationRequest): Promise<DecisionRecord8Field>;
  logAlertAction(req: AlertActionRequest): Promise<AlertActionResponse>;
  appendOutcome(recordId: string, event: Omit<LaterOutcomeEvent, 'event_id' | 'recorded_at'>): Promise<DecisionRecord8Field>;
  getDecisionsLog(): Promise<OperatorDecisionLogItem[]>;
  getHistoryTimeline(): Promise<OperatorHistoryItem[]>;
}

export const operatorRepository: OperatorRepository = USE_MOCK_API
  ? operatorRepositoryMock
  : operatorRepositoryApi;
