import { create } from 'zustand';
import { ZERO_HASH_64 } from '../constants/appConstants';
import { buildInitialDemoChains } from '../data/demoFixtures';
import type { DemoDecisionRecord, DemoLedgerEntry, DemoLinkedEvent } from '../models/authority';
import { deepClone } from '../utils/formatters';
import { computeEntryHash } from '../utils/sha256';

export interface VerifyRowResult {
  seq: number;
  id: string;
  hashOk: boolean;
  linkOk: boolean;
  seqOk: boolean;
}

export interface ChainVerifySummary {
  ok: boolean;
  problems: string[];
  rows: VerifyRowResult[];
  expectedHead: string;
  expectedLen: number;
}

interface LedgerState {
  ledger: Record<string, DemoLedgerEntry[]>;
  pristine: Record<string, DemoLedgerEntry[]>;
  trusted: Record<string, { head: string; length: number }>;
  selectedRecordChain: string;
  verifyChainId: string;
  verifyTargetIdx: number;
  verifyResult: ChainVerifySummary | null;
  tamperNote: string;
  setSelectedRecordChain: (chain: string) => void;
  setVerifyChainId: (chain: string) => void;
  setVerifyTargetIdx: (idx: number) => void;
  appendEntry: (
    chain: string,
    content:
      | Omit<DemoDecisionRecord, 'chain_id' | 'seq' | 'prev_hash' | 'hash'>
      | Omit<DemoLinkedEvent, 'chain_id' | 'seq' | 'prev_hash' | 'hash'>
  ) => DemoLedgerEntry;
  runVerify: (chain: string) => ChainVerifySummary;
  tamperEntry: (chain: string, idx: number, kind: 'byte' | 'swap' | 'remove') => string | null;
  restoreChain: (chain: string) => void;
  resetLedger: () => void;
}

const initialChains = buildInitialDemoChains();

export const INITIAL_LIVE_HISTORY = initialChains.liveHistory;

export const useLedgerStore = create<LedgerState>((set, get) => ({
  ledger: initialChains.ledger,
  pristine: initialChains.pristine,
  trusted: initialChains.trusted,
  selectedRecordChain: 'LIVE_API',
  verifyChainId: 'A',
  verifyTargetIdx: 2,
  verifyResult: null,
  tamperNote: '',

  setSelectedRecordChain: (chain) => set({ selectedRecordChain: chain }),
  setVerifyChainId: (chain) =>
    set({ verifyChainId: chain, verifyTargetIdx: 0, verifyResult: null, tamperNote: '' }),
  setVerifyTargetIdx: (idx) => set({ verifyTargetIdx: idx }),

  appendEntry: (chain, content) => {
    const state = get();
    const pr = deepClone(state.pristine[chain] || []);
    const led = deepClone(state.ledger[chain] || []);
    const prevHash = pr.length > 0 ? pr[pr.length - 1].hash : ZERO_HASH_64;
    const unsigned = {
      ...content,
      chain_id: chain,
      seq: pr.length + 1,
      prev_hash: prevHash,
    };
    const hash = computeEntryHash(unsigned as unknown as Record<string, unknown>);
    const signed = { ...unsigned, hash } as DemoLedgerEntry;
    pr.push(deepClone(signed));
    led.push(deepClone(signed));

    set({
      pristine: { ...state.pristine, [chain]: pr },
      ledger: { ...state.ledger, [chain]: led },
      trusted: { ...state.trusted, [chain]: { head: hash, length: pr.length } },
    });
    return signed;
  },

  runVerify: (chain) => {
    const state = get();
    const arr = state.ledger[chain] || [];
    const rows: VerifyRowResult[] = [];
    const problems: string[] = [];
    let prev = ZERO_HASH_64;

    arr.forEach((entry, i) => {
      const recomputed = computeEntryHash(entry as unknown as Record<string, unknown>);
      const hashOk = recomputed === entry.hash && entry.hash.length === 64;
      const linkOk = entry.prev_hash === prev;
      const seqOk = entry.seq === i + 1;
      const id = entry.entry_type === 'decision_record' ? entry.record_id : entry.event_id;

      if (!hashOk) problems.push(`Content of ${id} does not match its hash`);
      if (!linkOk) problems.push(`Chain link broken at position ${i + 1} (${id})`);
      if (!seqOk) problems.push(`Position out of order at ${id}`);

      rows.push({ seq: i + 1, id, hashOk, linkOk, seqOk });
      prev = entry.hash;
    });

    const trustedInfo = state.trusted[chain] || { head: ZERO_HASH_64, length: 0 };
    const headOk =
      arr.length > 0 &&
      arr[arr.length - 1].hash === trustedInfo.head &&
      arr.length === trustedInfo.length;

    if (!headOk) {
      problems.push(
        'Chain head or length differs from the trusted head (a record was changed, reordered or removed)'
      );
    }

    const summary: ChainVerifySummary = {
      ok: problems.length === 0,
      problems,
      rows,
      expectedHead: trustedInfo.head,
      expectedLen: trustedInfo.length,
    };
    set({ verifyResult: summary });
    return summary;
  },

  tamperEntry: (chain, idx, kind) => {
    const state = get();
    const arr = deepClone(state.ledger[chain] || []);
    if (arr.length === 0 || idx < 0 || idx >= arr.length) return null;
    const entry = arr[idx];
    const id = entry.entry_type === 'decision_record' ? entry.record_id : entry.event_id;

    let note = '';
    if (kind === 'byte') {
      if (entry.entry_type === 'decision_record') {
        entry.rationale =
          String.fromCharCode(entry.rationale.charCodeAt(0) + 1) + entry.rationale.slice(1);
        note = `Changed one character in "rationale" of ${id}. The stored hash was not updated. Press "Verify chain".`;
      } else {
        entry.text = String.fromCharCode(entry.text.charCodeAt(0) + 1) + entry.text.slice(1);
        note = `Changed one character in "text" of ${id}. The stored hash was not updated. Press "Verify chain".`;
      }
    } else if (kind === 'swap') {
      if (idx + 1 >= arr.length) {
        return 'Choose a record that has one after it.';
      }
      const tmp = arr[idx];
      arr[idx] = arr[idx + 1];
      arr[idx + 1] = tmp;
      note = `Swapped ${id} with the next record. Press "Verify chain".`;
    } else {
      arr.splice(idx, 1);
      note = `Removed ${id} from the chain. Press "Verify chain".`;
    }

    set({
      ledger: { ...state.ledger, [chain]: arr },
      verifyResult: null,
      tamperNote: note,
    });
    return null;
  },

  restoreChain: (chain) => {
    const state = get();
    set({
      ledger: { ...state.ledger, [chain]: deepClone(state.pristine[chain] || []) },
      verifyResult: null,
      tamperNote: '',
    });
  },

  resetLedger: () => {
    const fresh = buildInitialDemoChains();
    set({
      ledger: fresh.ledger,
      pristine: fresh.pristine,
      trusted: fresh.trusted,
      selectedRecordChain: 'LIVE_API',
      verifyChainId: 'A',
      verifyTargetIdx: 2,
      verifyResult: null,
      tamperNote: '',
    });
  },
}));
