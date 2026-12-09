import { create } from 'zustand';
import { DEMO_IDENTITIES } from '../constants/appConstants';
import {
  INITIAL_OPERATOR_DECISIONS,
  buildLiveEvalSet,
} from '../data/demoFixtures';
import type { ActionKey, DecisionRecord8Field } from '../models/authority';
import type { EvaluationSnapshot } from '../models/replay';
import type { AssetTelemetryResponse, OperatorDecisionLogItem } from '../models/workspace';
import { deepClone } from '../utils/formatters';
import { INITIAL_LIVE_HISTORY } from './useLedgerStore';

export type OperatorDecisionChoice = 'Awaiting' | 'ServiceRequested' | 'Dismissed';

export interface OperatorAlertState {
  decision: OperatorDecisionChoice;
  decidedAt: string | null;
  exec: string | null;
  outcome: string | null;
  wo: string;
  linkId: string | null;
}

export interface LiveEvalHistoryItem {
  id: string;
  cycle: number;
  act: ActionKey;
  verdict: EvaluationSnapshot['verdict'];
}

interface OperatorState {
  liveSelectedAsset: string;
  engineFailure: boolean;
  liveSet: {
    cycle: number;
    evals: Record<ActionKey, EvaluationSnapshot>;
  };
  apiEvaluations: Partial<Record<ActionKey, DecisionRecord8Field>>;
  apiError: string | null;
  liveHistory: LiveEvalHistoryItem[];
  liveEventCounter: number;
  opState: OperatorAlertState;
  operatorDecisions: OperatorDecisionLogItem[];
  telemetryByAsset: Record<string, AssetTelemetryResponse>;
  setLiveSelectedAsset: (assetId: string) => void;
  toggleEngineFailure: () => void;
  setEngineFailure: (fail: boolean) => void;
  setLiveSet: (setVal: { cycle: number; evals: Record<ActionKey, EvaluationSnapshot> }) => void;
  appendHistoryItems: (items: LiveEvalHistoryItem[]) => void;
  setApiEvaluation: (
    act: ActionKey,
    rec: DecisionRecord8Field | null,
    error?: string | null
  ) => void;
  setTelemetryForAsset: (assetId: string, data: AssetTelemetryResponse) => void;
  setOpState: (next: Partial<OperatorAlertState>) => void;
  prependOperatorDecision: (item: OperatorDecisionLogItem) => void;
  updateLatestDecisionOutcome: (patch: Partial<OperatorDecisionLogItem>) => void;
  incrementLiveEventCounter: () => number;
  resetOperator: () => void;
}

export const useOperatorStore = create<OperatorState>((set, get) => ({
  liveSelectedAsset: 'APU-TRN-01',
  engineFailure: false,
  liveSet: buildLiveEvalSet(false),
  apiEvaluations: {},
  apiError: null,
  liveHistory: deepClone(INITIAL_LIVE_HISTORY),
  liveEventCounter: 1,
  opState: {
    decision: 'Awaiting',
    decidedAt: null,
    exec: null,
    outcome: null,
    wo: DEMO_IDENTITIES.DEFAULT_WORK_ORDER,
    linkId: null,
  },
  operatorDecisions: deepClone(INITIAL_OPERATOR_DECISIONS),
  telemetryByAsset: {},

  setLiveSelectedAsset: (assetId) => set({ liveSelectedAsset: assetId }),
  toggleEngineFailure: () => set((s) => ({ engineFailure: !s.engineFailure })),
  setEngineFailure: (fail) => set({ engineFailure: fail }),
  setLiveSet: (setVal) => set({ liveSet: setVal }),
  appendHistoryItems: (items) =>
    set((s) => ({ liveHistory: [...s.liveHistory, ...items] })),
  setApiEvaluation: (act, rec, error = null) =>
    set((s) => {
      const next = { ...s.apiEvaluations };
      if (rec) next[act] = rec;
      return { apiEvaluations: next, apiError: error };
    }),
  setTelemetryForAsset: (assetId, data) =>
    set((s) => ({
      telemetryByAsset: { ...s.telemetryByAsset, [assetId]: data },
    })),
  setOpState: (next) => set((s) => ({ opState: { ...s.opState, ...next } })),
  prependOperatorDecision: (item) =>
    set((s) => ({ operatorDecisions: [item, ...s.operatorDecisions] })),
  updateLatestDecisionOutcome: (patch) =>
    set((s) => {
      if (s.operatorDecisions.length === 0) return s;
      const updated = [...s.operatorDecisions];
      updated[0] = { ...updated[0], ...patch };
      return { operatorDecisions: updated };
    }),
  incrementLiveEventCounter: () => {
    const current = get().liveEventCounter;
    set({ liveEventCounter: current + 1 });
    return current;
  },
  resetOperator: () =>
    set({
      liveSelectedAsset: 'APU-TRN-01',
      engineFailure: false,
      liveSet: buildLiveEvalSet(false),
      apiEvaluations: {},
      apiError: null,
      liveHistory: deepClone(INITIAL_LIVE_HISTORY),
      liveEventCounter: 1,
      opState: {
        decision: 'Awaiting',
        decidedAt: null,
        exec: null,
        outcome: null,
        wo: DEMO_IDENTITIES.DEFAULT_WORK_ORDER,
        linkId: null,
      },
      operatorDecisions: deepClone(INITIAL_OPERATOR_DECISIONS),
    }),
}));
