import { apiClient } from '../../../core/network/apiClient';
import { API_ENDPOINTS } from '../../../core/network/apiEndpoints';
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
import type { OperatorRepository } from './operatorRepository';

export const operatorRepositoryApi: OperatorRepository = {
  async getTelemetry(assetId: string, episode?: string): Promise<AssetTelemetryResponse> {
    const res = await apiClient.get<AssetTelemetryResponse>(API_ENDPOINTS.assetTelemetry(assetId), {
      params: episode ? { episode } : undefined,
    });
    return res.data;
  },
  async getExpiryStatus(assetId: string, triggerSweep = false): Promise<ExpiryStatusResponse> {
    const res = await apiClient.get<ExpiryStatusResponse>(API_ENDPOINTS.operationsExpiryStatus, {
      params: { asset_id: assetId, trigger_sweep: triggerSweep },
    });
    return res.data;
  },
  async ingestCycle(cycleId: number, tenantId: string, assetId: string): Promise<void> {
    await apiClient.post(API_ENDPOINTS.evidenceIngestCycle, {
      cycle_id: cycleId,
      tenant_id: tenantId,
      asset_id: assetId,
    });
  },
  async evaluateAction(req: ActionEvaluationRequest): Promise<DecisionRecord8Field> {
    const res = await apiClient.post<DecisionRecord8Field>(API_ENDPOINTS.authorityEvaluate, req);
    return res.data;
  },
  async logAlertAction(req: AlertActionRequest): Promise<AlertActionResponse> {
    const res = await apiClient.post<AlertActionResponse>(API_ENDPOINTS.operationsAlertAction, req);
    return res.data;
  },
  async appendOutcome(
    recordId: string,
    event: Omit<LaterOutcomeEvent, 'event_id' | 'recorded_at'>
  ): Promise<DecisionRecord8Field> {
    const res = await apiClient.post<DecisionRecord8Field>(
      API_ENDPOINTS.recordOutcomes(recordId),
      event
    );
    return res.data;
  },
  async getDecisionsLog(): Promise<OperatorDecisionLogItem[]> {
    const res = await apiClient.get<
      Array<{
        asset_id: string;
        cycle_id: number;
        action: string;
        operator_user_id: string;
        execution_confirmed: boolean;
        outcome_status: string;
        recorded_at: string;
      }>
    >(API_ENDPOINTS.operationsDecisions);
    return res.data.map((d) => ({
      time: d.recorded_at,
      asset: d.asset_id,
      observed: `Cycle ${d.cycle_id}`,
      verdict: 'Evaluated at cutoff',
      decision: d.action,
      owner: d.operator_user_id,
      exec: d.execution_confirmed ? 'Confirmed' : 'Not confirmed',
      outcome: d.outcome_status,
    }));
  },
  async getHistoryTimeline(): Promise<OperatorHistoryItem[]> {
    const res = await apiClient.get<OperatorHistoryItem[]>(API_ENDPOINTS.operationsHistory);
    return res.data;
  },
};
