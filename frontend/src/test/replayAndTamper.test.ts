import { beforeEach, describe, expect, it } from 'vitest';
import { REPLAY_SCENARIOS } from '../core/data/demoFixtures';
import { useLedgerStore } from '../core/store/useLedgerStore';
import { useOperatorStore } from '../core/store/useOperatorStore';
import { useReplayStore } from '../core/store/useReplayStore';

describe('Replay Isolation & Chain Tamper Detection', () => {
  beforeEach(() => {
    useLedgerStore.getState().resetLedger();
    useOperatorStore.getState().resetOperator();
    useReplayStore.getState().resetReplay();
  });

  it('keeps Scenario A & A2 historical replay isolated from live operator state', () => {
    const scenarioABefore = JSON.stringify(REPLAY_SCENARIOS.A);

    useOperatorStore.getState().setOpState({
      decision: 'ServiceRequested',
      decidedAt: '12:00',
    });
    useOperatorStore.getState().prependOperatorDecision({
      time: 'Today 12:00',
      asset: 'APU-TRN-01',
      observed: 'TP2 7.38 bar',
      verdict: 'Inspect Compressor: ACT',
      decision: 'Service request raised',
      owner: 'OP-DEMO-1',
      exec: 'Not confirmed',
      outcome: 'Unknown',
    });

    expect(JSON.stringify(REPLAY_SCENARIOS.A)).toBe(scenarioABefore);
    expect(useReplayStore.getState().scenarioId).toBe('A');
    expect(useReplayStore.getState().currentMilestoneIndex).toBe(3);
  });

  it('passes pristine verification and fails immediately on 1-byte tamper, swap, or removal', () => {
    const store = useLedgerStore.getState();

    // 1. Pristine chain passes
    const clean = store.runVerify('A');
    expect(clean.ok).toBe(true);
    expect(clean.problems).toHaveLength(0);

    // 2. 1-byte tamper fails
    store.tamperEntry('A', 0, 'byte');
    const byteTampered = useLedgerStore.getState().runVerify('A');
    expect(byteTampered.ok).toBe(false);
    expect(byteTampered.problems.length).toBeGreaterThan(0);

    // 3. Restore passes again
    useLedgerStore.getState().restoreChain('A');
    expect(useLedgerStore.getState().runVerify('A').ok).toBe(true);

    // 4. Swap fails
    useLedgerStore.getState().tamperEntry('A', 0, 'swap');
    expect(useLedgerStore.getState().runVerify('A').ok).toBe(false);

    // 5. Restore + remove trailing entry fails trusted head check
    useLedgerStore.getState().restoreChain('A');
    const lastIdx = useLedgerStore.getState().ledger.A.length - 1;
    useLedgerStore.getState().tamperEntry('A', lastIdx, 'remove');
    const removed = useLedgerStore.getState().runVerify('A');
    expect(removed.ok).toBe(false);
  });
});
