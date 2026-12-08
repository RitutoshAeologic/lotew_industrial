import { create } from 'zustand';
import { REPLAY_SCENARIOS } from '../data/demoFixtures';
import type { ScenarioId } from '../models/authority';
import type { DecisionRecordResponse } from '../models/replay';

interface ReplayState {
  scenarioId: ScenarioId;
  currentMilestoneIndex: number;
  replaySpeed: 1 | 2 | 3;
  isPlaying: boolean;
  insurerNote: {
    status: string;
    text: string;
    savedId: string | null;
  };
  apiReplayResult: DecisionRecordResponse | null;
  apiReplayError: string | null;
  setScenarioId: (id: ScenarioId) => void;
  setMilestoneIndex: (idx: number) => void;
  seekDelta: (delta: number) => void;
  setReplaySpeed: (speed: 1 | 2 | 3) => void;
  setPlaying: (playing: boolean) => void;
  stopReplay: () => void;
  saveInsurerNoteLocal: (status: string, text: string, savedId: string) => void;
  setApiReplayResult: (res: DecisionRecordResponse | null, error?: string | null) => void;
  resetReplay: () => void;
}

export const useReplayStore = create<ReplayState>((set, get) => ({
  scenarioId: 'A',
  currentMilestoneIndex: REPLAY_SCENARIOS.A.defaultIdx,
  replaySpeed: 1,
  isPlaying: false,
  insurerNote: {
    status: 'Under review',
    text: '',
    savedId: null,
  },
  apiReplayResult: null,
  apiReplayError: null,
  setScenarioId: (id) =>
    set({
      scenarioId: id,
      currentMilestoneIndex: REPLAY_SCENARIOS[id].defaultIdx,
      isPlaying: false,
      apiReplayResult: null,
      apiReplayError: null,
    }),
  setMilestoneIndex: (idx) => {
    const max = REPLAY_SCENARIOS[get().scenarioId].steps.length - 1;
    const clamped = Math.max(0, Math.min(max, idx));
    set({ currentMilestoneIndex: clamped });
  },
  seekDelta: (delta) => {
    const state = get();
    const max = REPLAY_SCENARIOS[state.scenarioId].steps.length - 1;
    const clamped = Math.max(0, Math.min(max, state.currentMilestoneIndex + delta));
    set({ currentMilestoneIndex: clamped, isPlaying: false });
  },
  setReplaySpeed: (speed) => set({ replaySpeed: speed }),
  setPlaying: (playing) => set({ isPlaying: playing }),
  stopReplay: () => set({ isPlaying: false }),
  saveInsurerNoteLocal: (status, text, savedId) =>
    set({ insurerNote: { status, text, savedId } }),
  setApiReplayResult: (res, error = null) =>
    set({ apiReplayResult: res, apiReplayError: error }),
  resetReplay: () =>
    set({
      scenarioId: 'A',
      currentMilestoneIndex: REPLAY_SCENARIOS.A.defaultIdx,
      replaySpeed: 1,
      isPlaying: false,
      insurerNote: { status: 'Under review', text: '', savedId: null },
      apiReplayResult: null,
      apiReplayError: null,
    }),
}));
