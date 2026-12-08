import {
  ACTION_ISSUE_ORDER,
  ACTION_META,
  CYCLE_CONSTANTS,
  DEMO_IDENTITIES,
  DEMO_LABEL,
  GENESIS_PREV_HASH,
} from '../constants/appConstants';
import type { ActionKey, DemoDecisionRecord, DemoLedgerEntry, DemoLinkedEvent } from '../models/authority';
import type {
  EvaluationSnapshot,
  ReplayScenarioDefinition,
  ScenarioEvidenceItem,
} from '../models/replay';
import type { AssetBaselineResponse, AssetTelemetryResponse, OperatorDecisionLogItem } from '../models/workspace';
import { deepClone } from '../utils/formatters';
import { computeEntryHash } from '../utils/sha256';

function ev(
  verdict: EvaluationSnapshot['verdict'],
  rationale: string,
  missing: string[],
  change: string,
  validUntil: number | null,
  refs: string[]
): EvaluationSnapshot {
  return { verdict, rationale, missing, change, validUntil, refs };
}

const SCENARIO_A_STEPS: ReplayScenarioDefinition['steps'] = [
  {
    cycle: CYCLE_CONSTANTS.HANDOVER,
    title: 'Handover measurements recorded',
    evidence: [
      {
        id: 'EA1',
        kind: 'obs',
        text: 'Handover measurements: PS1 155.0 bar, FS1 19.2 L/min, TS1 34.0 °C, VS1 0.60 mm/s (all inside the illustrative reference band)',
      },
    ],
    evals: {
      inspect: ev(
        'WAIT',
        'Fresh, qualified observations show every channel inside the reference band. The condition for an inspection is not met.',
        [],
        'A fresh PS1 observation outside the band (illustrative: below 146.0 bar).',
        1671,
        ['EA1']
      ),
      replace: ev(
        'WAIT',
        'Fresh evidence shows no deviation, so the replacement condition is not met.',
        [],
        'A fresh deviation plus an independent inspection that confirms a fault.',
        1671,
        ['EA1']
      ),
      continue: ev(
        'ACT',
        'The recorded handover measurements are fresh, qualified and inside the band, which satisfies the standard for this scope only. This is a record of what was measured at handover. It is not a certification of the whole machine.',
        [],
        'Expiry of the observation (after cycle 1671) or any new deviation.',
        1671,
        ['EA1']
      ),
    },
  },
  {
    cycle: CYCLE_CONSTANTS.DRIFT_ONSET,
    title: 'Flow slippage drift',
    evidence: [
      {
        id: 'EA2',
        kind: 'obs',
        text: 'PS1 154.0 bar, FS1 18.8 L/min (0.4 L/min slippage), TS1 34.6 °C, VS1 0.62 mm/s via gateway HC-01. All still inside the band',
      },
    ],
    evals: {
      inspect: ev(
        'WAIT',
        'Fresh observations are inside the band. The drift is small and the inspection condition is not met.',
        [],
        'A fresh PS1 observation outside the band.',
        1790,
        ['EA2']
      ),
      replace: ev(
        'WAIT',
        'No qualified deviation is established, so the replacement condition is not met.',
        [],
        'A fresh deviation plus an independent inspection that confirms a fault.',
        1790,
        ['EA2']
      ),
      continue: ev(
        'ACT',
        'A new fresh, qualified in-band observation satisfies the standard. The earlier result from cycle 1665 had expired and was not carried over; this is a new evaluation.',
        [],
        'Expiry of the observation (after cycle 1790) or a deviation outside the band.',
        1790,
        ['EA2']
      ),
    },
  },
  {
    cycle: CYCLE_CONSTANTS.THERMAL_GAP,
    title: 'Thermal rise, no pressure reading',
    evidence: [
      {
        id: 'EA3',
        kind: 'obs',
        text: 'TS1 35.8 °C (+5.3% vs handover record), FS1 18.6 L/min. No PS1 value was received for this cycle',
      },
    ],
    evals: {
      inspect: ev(
        'GET MORE EVIDENCE',
        'Flow and temperature are drifting, but the mandatory PS1 observation is not fresh (last seen at cycle 1784). The alternative (FS1 outside the band) is not met either.',
        ['Fresh qualified PS1 observation'],
        'A fresh PS1 reading, or FS1 outside the band.',
        null,
        ['EA2', 'EA3']
      ),
      replace: ev(
        'GET MORE EVIDENCE',
        'The replacement standard needs an independent inspection and a fresh PS1 observation. Neither exists.',
        ['Independent physical inspection (mandatory)', 'Fresh qualified PS1 observation'],
        'An independent inspection report and a fresh PS1 reading.',
        null,
        ['EA3']
      ),
      continue: ev(
        'GET MORE EVIDENCE',
        'The earlier result (cycle 1784) has expired and does not carry over. A deviation trend is unresolved and there is no fresh PS1 observation.',
        ['Fresh qualified PS1 observation', 'Resolution of the FS1 / TS1 drift trend'],
        'A fresh in-band PS1 reading or an inspection result that clears the trend.',
        null,
        ['EA3']
      ),
    },
  },
  {
    cycle: CYCLE_CONSTANTS.ALARM_CUTOFF,
    title: 'Level 2 in-cab alarm',
    evidence: [
      {
        id: 'EA4',
        kind: 'obs',
        text: 'Level 2 alarm: PS1 145.0 bar (-6.5%), FS1 17.5 L/min (-8.8%), TS1 37.5 °C (+10.3%), VS1 0.75 mm/s. All four channels reach Lotew through ONE gateway (HC-01), so they count as one source',
      },
      {
        id: 'EA5',
        kind: 'state',
        text: 'State-confidence score 0.91 (informational only; it cannot create authority)',
      },
    ],
    evals: {
      inspect: ev(
        'ACT',
        'A fresh, qualified PS1 observation outside the band (145.0 bar) satisfies the inspection standard. An inspection is justified. This does not by itself justify replacing the pump.',
        [],
        'Expiry of the PS1 observation (after cycle 1817) or a confirmed PS1 sensor fault.',
        1817,
        ['EA4']
      ),
      replace: ev(
        'GET MORE EVIDENCE',
        'The replacement standard requires an independent inspection, which is not available. Four agreeing channels behind one gateway count as one source. The high state-confidence score cannot replace the mandatory inspection.',
        ['Independent physical inspection (mandatory)'],
        'An independent inspection report that confirms or rules out the fault.',
        null,
        ['EA4', 'EA5']
      ),
      continue: ev(
        'WAIT',
        'Fresh, qualified evidence shows a deviation outside the band, so continued operation is not justified on this evidence. WAIT is not a stop order and does not authorise anything by itself.',
        [],
        'A fresh in-band observation or an inspection result that clears the deviation.',
        1817,
        ['EA4']
      ),
    },
  },
  {
    cycle: CYCLE_CONSTANTS.OUTCOME_SEIZURE,
    title: 'Pump seizure (simulated outcome)',
    outcome: true,
    evidence: [
      {
        id: 'EA6',
        kind: 'sim-outcome',
        text: 'Pump seizure recorded (SIMULATED outcome). Demo repair-invoice figure: $18,500',
      },
    ],
    evals: null,
  },
];

const SCENARIO_A2_STEPS = deepClone(SCENARIO_A_STEPS);
SCENARIO_A2_STEPS[4] = {
  cycle: CYCLE_CONSTANTS.OUTCOME_SEIZURE,
  title: 'Later period (not modelled)',
  outcome: true,
  evidence: [
    {
      id: 'EA6',
      kind: 'sim-outcome',
      text: 'SIMULATED alternative: a service visit was recorded; events after this point are not modelled',
    },
  ],
  evals: null,
};

export const REPLAY_SCENARIOS: Record<ReplayScenarioDefinition['id'], ReplayScenarioDefinition> = {
  A: {
    id: 'A',
    chain: 'A',
    label: 'A · Recorded demo timeline (EX-204)',
    asset: 'EX-204',
    banner: 'Scenario A · Recorded demo timeline. The operator dismissed the alert (a simulated decision).',
    steps: SCENARIO_A_STEPS,
    defaultIdx: 3,
    decision: {
      cycle: CYCLE_CONSTANTS.ALARM_CUTOFF,
      links: 'continue',
      text: 'Alert dismissed; operator continued operating (simulated decision)',
      owner: 'Demo Contractor Ltd · operator OP-DEMO-1 (simulated)',
      execution: null,
      outcome: {
        cycle: CYCLE_CONSTANTS.OUTCOME_SEIZURE,
        text: 'Pump seizure recorded (simulated outcome). Demo repair-invoice figure: $18,500',
      },
    },
  },
  A2: {
    id: 'A2',
    chain: 'A2',
    label: 'A2 · SIMULATED ALTERNATIVE: operator raised a service request (EX-204)',
    asset: 'EX-204',
    banner:
      'Scenario A2 · SIMULATED ALTERNATIVE. Same evidence as Scenario A, but the operator raised a service request instead. It has its own identity and its own records.',
    steps: SCENARIO_A2_STEPS,
    defaultIdx: 3,
    decision: {
      cycle: CYCLE_CONSTANTS.ALARM_CUTOFF,
      links: 'inspect',
      text: 'Service request raised (WO-DEMO-9912) (simulated decision)',
      owner: 'Demo Contractor Ltd · operator OP-DEMO-1 (simulated)',
      execution: {
        cycle: 1815,
        text: 'Service visit confirmed by technician (simulated)',
      },
      outcome: null,
    },
  },
  B: {
    id: 'B',
    chain: 'B',
    label: 'B · Reassessment as evidence changes (EX-117, simulated)',
    asset: 'EX-117',
    banner:
      'Scenario B · SIMULATED reassessment of one action instance, AI-EX117-CONT-01 (Operation Continue). Each result below has its own ID and time. An earlier ACT never carries over.',
    steps: [
      {
        cycle: CYCLE_CONSTANTS.REASSESS_START,
        title: 'Fresh PS1 observation',
        evidence: [
          {
            id: 'EB1',
            kind: 'obs',
            text: 'PS1 154.5 bar, fresh, qualified, inside the band (cycle 1100)',
          },
        ],
        evals: {
          continue: ev(
            'ACT',
            'A fresh, qualified in-band PS1 observation satisfies the continue-operation standard.',
            [],
            'Expiry of the PS1 observation after cycle 1106.',
            1106,
            ['EB1']
          ),
        },
      },
      {
        cycle: CYCLE_CONSTANTS.REASSESS_REUSE,
        title: 'Other channel updated, evidence reused',
        evidence: [
          {
            id: 'EB2',
            kind: 'obs',
            text: 'TS1 33.5 °C inside the band (cycle 1103). No new PS1 reading',
          },
        ],
        evals: {
          continue: ev(
            'ACT',
            'The PS1 observation from cycle 1100 is still fresh and applicable, so it is reused. This is a new evaluation with its own ID.',
            [],
            'Expiry of the PS1 observation after cycle 1106.',
            1106,
            ['EB1', 'EB2']
          ),
        },
      },
      {
        cycle: CYCLE_CONSTANTS.REASSESS_EXPIRED,
        title: 'Time passes with no new reading',
        evidence: [
          {
            id: 'EB3',
            kind: 'obs',
            text: 'No new readings received (cycle 1108). The PS1 observation from cycle 1100 is past its 6-cycle freshness limit',
          },
        ],
        evals: {
          continue: ev(
            'GET MORE EVIDENCE',
            'The mandatory PS1 observation has expired (time expiry, with no new sensor reading). The ACT from cycles 1100 and 1103 does not carry over.',
            ['Fresh qualified PS1 observation'],
            'A new fresh, qualified PS1 observation.',
            null,
            ['EB3']
          ),
        },
      },
      {
        cycle: CYCLE_CONSTANTS.REASSESS_RESTORED,
        title: 'New fresh PS1 observation',
        evidence: [
          {
            id: 'EB4',
            kind: 'obs',
            text: 'PS1 154.2 bar, fresh, qualified, inside the band (cycle 1112)',
          },
        ],
        evals: {
          continue: ev(
            'ACT',
            'Sufficient evidence is restored by a new fresh observation. This is a new ACT with its own ID. It is not the earlier ACT coming back.',
            [],
            'Expiry of the PS1 observation after cycle 1118.',
            1118,
            ['EB4']
          ),
        },
      },
    ],
    defaultIdx: 2,
    decision: null,
  },
  C: {
    id: 'C',
    chain: 'C',
    label: 'C · Missing channel and abrupt drop (EX-204, simulated) · optional, scope to be agreed',
    asset: 'EX-204',
    banner:
      'Scenario C · SIMULATED. A pressure channel disconnects, then an abrupt but physically possible drop is seen, first unconfirmed and then supported by a second source. This scenario is optional and its scope is still to be agreed with the client.',
    steps: [
      {
        cycle: CYCLE_CONSTANTS.DROP_DISCONNECT,
        title: 'PS1 disconnected, other channels usable',
        evidence: [
          {
            id: 'EC1',
            kind: 'obs',
            text: 'PS1 disconnect code 0xE1 received (the gap is kept). FS1 19.3 L/min and TS1 34.1 °C remain usable and inside the band. Raw and derived values stay linked',
          },
        ],
        evals: {
          inspect: ev(
            'WAIT',
            'The alternative evidence (FS1 and TS1, fresh and inside the band) shows the inspection condition is not met. The PS1 gap stays visible and is not treated as a good reading.',
            [],
            'A PS1 reading outside the band, or FS1 outside the band.',
            1906,
            ['EC1']
          ),
          replace: ev(
            'GET MORE EVIDENCE',
            'The replacement standard needs a fresh PS1 observation (channel disconnected) and an independent inspection.',
            [
              'Fresh qualified PS1 observation (channel disconnected)',
              'Independent physical inspection (mandatory)',
            ],
            'PS1 restored and an independent inspection report.',
            null,
            ['EC1']
          ),
          continue: ev(
            'GET MORE EVIDENCE',
            'The continue-operation standard needs a fresh PS1 observation, and the channel is disconnected.',
            ['Fresh qualified PS1 observation (channel disconnected)'],
            'PS1 restored with a fresh in-band reading.',
            null,
            ['EC1']
          ),
        },
      },
      {
        cycle: CYCLE_CONSTANTS.DROP_UNCONFIRMED,
        title: 'Abrupt PS1 drop, unconfirmed',
        evidence: [
          {
            id: 'EC2',
            kind: 'obs',
            text: 'PS1 reconnects at 139.0 bar (about -10% in one cycle). FS1 19.2 L/min and TS1 34.0 °C are unchanged. The drop is physically possible, unconfirmed, and is kept rather than discarded',
          },
        ],
        evals: {
          inspect: ev(
            'ACT',
            'A fresh, qualified PS1 observation outside the band satisfies the inspection standard. The uncertainty is kept: one source, unconfirmed.',
            [],
            'Expiry of the observation (after cycle 1909) or a confirmed PS1 sensor fault.',
            1909,
            ['EC2']
          ),
          replace: ev(
            'GET MORE EVIDENCE',
            'The independent inspection that the replacement standard requires is not available.',
            ['Independent physical inspection (mandatory)'],
            'An independent inspection report.',
            null,
            ['EC2']
          ),
          continue: ev(
            'GET MORE EVIDENCE',
            'A contradiction is unresolved: pressure dropped abruptly while flow and temperature did not move. This needs resolving before a justified determination.',
            ['Resolution of the PS1 versus FS1 / TS1 contradiction'],
            'Independent corroboration or an inspection result.',
            null,
            ['EC2']
          ),
        },
      },
      {
        cycle: CYCLE_CONSTANTS.DROP_CORROBORATED,
        title: 'Second source supports the drop',
        evidence: [
          {
            id: 'EC3',
            kind: 'obs',
            text: 'A second pressure source on a separate controller (HC-02) reads 139.4 bar. This is independent corroboration. It supports the reading but does not prove it',
          },
        ],
        evals: {
          inspect: ev(
            'ACT',
            'The inspection standard stays satisfied and is now supported by independent corroboration. Corroboration is support, not proof.',
            [],
            'Expiry of the observation (after cycle 1910) or a confirmed sensor fault.',
            1910,
            ['EC2', 'EC3']
          ),
          replace: ev(
            'GET MORE EVIDENCE',
            'Corroboration of the pressure drop does not replace the mandatory independent physical inspection.',
            ['Independent physical inspection (mandatory)'],
            'An independent inspection report.',
            null,
            ['EC2', 'EC3']
          ),
          continue: ev(
            'WAIT',
            'The deviation is now corroborated, so continued operation is not justified on this evidence. WAIT does not authorise anything by itself.',
            [],
            'A fresh in-band observation or an inspection result that clears the deviation.',
            1910,
            ['EC3']
          ),
        },
      },
    ],
    defaultIdx: 1,
    decision: null,
  },
};

export const LIVE_EVIDENCE_TEXT: Record<string, string> = {
  L1: 'Level 2 alarm: PS1 145.0 bar (-6.5%), FS1 17.5 L/min (-8.8%), TS1 37.5 °C (+10.3%), VS1 0.75 mm/s via gateway HC-01 (counts as one source)',
  L2: 'Independent inspection report (SIMULATED, added by the demo button): internal pump leakage confirmed',
};

export function buildLiveEvalSet(withInspection: boolean): {
  cycle: number;
  evals: Record<ActionKey, EvaluationSnapshot>;
} {
  const refs = withInspection ? ['L1', 'L2'] : ['L1'];
  return {
    cycle: withInspection ? CYCLE_CONSTANTS.REASSESSMENT : CYCLE_CONSTANTS.ALARM_CUTOFF,
    evals: {
      inspect: ev(
        'ACT',
        'A fresh, qualified PS1 observation outside the band (145.0 bar) satisfies the inspection standard. An inspection is justified.',
        [],
        'Expiry of the PS1 observation (after cycle 1817) or a confirmed PS1 sensor fault.',
        1817,
        ['L1']
      ),
      replace: withInspection
        ? ev(
            'ACT',
            'An independent inspection report (simulated) confirms the fault and 4 degraded cycles with fresh PS1 observations are present. Every mandatory requirement of the illustrative replacement standard is met.',
            [],
            'Expiry of the PS1 observation (after cycle 1817), an inspection finding that contradicts the fault, or a change of scope.',
            1817,
            ['L1', 'L2']
          )
        : ev(
            'GET MORE EVIDENCE',
            'The replacement standard requires an independent inspection, which is not available. Four agreeing channels behind one gateway count as one source. The high state-confidence score (0.91) cannot replace the mandatory inspection.',
            ['Independent physical inspection (mandatory)'],
            'An independent inspection report that confirms or rules out the fault.',
            null,
            ['L1']
          ),
      continue: ev(
        'WAIT',
        "Fresh, qualified evidence shows a deviation outside the band, so continued operation is not justified on this evidence. WAIT is not a stop order from Lotew. Independent safety controls and the operator's own decision are unaffected.",
        [],
        'A fresh in-band observation or an inspection result that clears the deviation.',
        1817,
        refs
      ),
    },
  };
}

export const STATIC_LIVE_EVALS: Record<'EX-117' | 'LD-032', { cycle: number; evals: Record<ActionKey, EvaluationSnapshot> }> = {
  'EX-117': {
    cycle: 1112,
    evals: {
      inspect: ev(
        'WAIT',
        'Fresh readings are inside the band recorded at handover, so the inspection condition is not met.',
        [],
        'A fresh PS1 reading outside the band.',
        1118,
        []
      ),
      replace: ev(
        'WAIT',
        'No deviation is established, so the replacement condition is not met.',
        [],
        'A deviation plus an independent inspection.',
        1118,
        []
      ),
      continue: ev(
        'ACT',
        'A fresh, qualified in-band observation satisfies the standard for this scope.',
        [],
        'Expiry after cycle 1118 or a deviation.',
        1118,
        []
      ),
    },
  },
  'LD-032': {
    cycle: 1050,
    evals: {
      inspect: ev(
        'WAIT',
        'Fresh readings are inside the band, so the inspection condition is not met.',
        [],
        'A fresh reading outside the band.',
        1056,
        []
      ),
      replace: ev(
        'WAIT',
        'No deviation is established, so the replacement condition is not met.',
        [],
        'A deviation plus an independent inspection.',
        1056,
        []
      ),
      continue: ev(
        'ACT',
        'A fresh, qualified in-band observation satisfies the standard for this scope.',
        [],
        'Expiry after cycle 1056 or a deviation.',
        1056,
        []
      ),
    },
  },
};

export const DEMO_TELEMETRY_BY_ASSET: Record<string, AssetTelemetryResponse> = {
  'EX-204': {
    asset_id: 'EX-204',
    cycle: CYCLE_CONSTANTS.ALARM_CUTOFF,
    provenance_group: 'PLC_GATEWAY_01',
    source_count: 1,
    channels: [
      { channel: 'PS1', value: 145.0, unit: 'bar', delta_pct: -6.5 },
      { channel: 'FS1', value: 17.5, unit: 'L/min', delta_pct: -8.8 },
      { channel: 'TS1', value: 37.5, unit: 'degC', delta_pct: 10.3 },
      { channel: 'VS1', value: 0.75, unit: 'mm/s', delta_pct: 25.0 },
    ],
    history_series: [
      { cycle: 1665, ps1: 155.0, fs1: 19.2, ts1: 34.0 },
      { cycle: 1784, ps1: 154.0, fs1: 18.8, ts1: 34.6 },
      { cycle: 1795, ps1: null, fs1: 18.6, ts1: 35.8 },
      { cycle: 1811, ps1: 145.0, fs1: 17.5, ts1: 37.5 },
    ],
  },
  'EX-117': {
    asset_id: 'EX-117',
    cycle: 1112,
    provenance_group: 'PLC_GATEWAY_03',
    source_count: 1,
    channels: [
      { channel: 'PS1', value: 154.5, unit: 'bar', delta_pct: 0.0 },
      { channel: 'FS1', value: 19.1, unit: 'L/min', delta_pct: 0.0 },
      { channel: 'TS1', value: 34.2, unit: 'degC', delta_pct: 0.6 },
      { channel: 'VS1', value: 0.58, unit: 'mm/s', delta_pct: -3.3 },
    ],
    history_series: [
      { cycle: 1100, ps1: 154.5, fs1: 19.1, ts1: 33.5 },
      { cycle: 1103, ps1: 154.4, fs1: 19.1, ts1: 33.8 },
      { cycle: 1108, ps1: 154.3, fs1: 19.0, ts1: 34.0 },
      { cycle: 1112, ps1: 154.5, fs1: 19.1, ts1: 34.2 },
    ],
  },
  'LD-032': {
    asset_id: 'LD-032',
    cycle: 1050,
    provenance_group: 'PLC_GATEWAY_09',
    source_count: 1,
    channels: [
      { channel: 'PS1', value: 158.0, unit: 'bar', delta_pct: 1.9 },
      { channel: 'FS1', value: 19.4, unit: 'L/min', delta_pct: 1.0 },
      { channel: 'TS1', value: 33.8, unit: 'degC', delta_pct: -0.6 },
      { channel: 'VS1', value: 0.52, unit: 'mm/s', delta_pct: -13.3 },
    ],
    history_series: [
      { cycle: 1030, ps1: 157.8, fs1: 19.3, ts1: 33.6 },
      { cycle: 1040, ps1: 158.1, fs1: 19.4, ts1: 33.7 },
      { cycle: 1050, ps1: 158.0, fs1: 19.4, ts1: 33.8 },
    ],
  },
};

export const DEMO_BASELINES: Record<string, AssetBaselineResponse> = {
  'EX-204': {
    asset_id: 'EX-204',
    cycle: 1665,
    baseline_version: 'BL-EX204-v1',
    validity_status: 'UNVERIFIED_STABILITY',
    note: 'Recorded handover measurements only; not independently verified as whole-machine health.',
    channels: [
      { channel: 'PS1 (Primary pump pressure)', value: 155.0, unit: 'bar', band: '150.0–160.0 bar' },
      { channel: 'PS2 (Secondary accumulator)', value: 123.5, unit: 'bar', band: '120.0–130.0 bar' },
      { channel: 'FS1 (Circuit flow rate)', value: 19.2, unit: 'L/min', band: '18.5–20.0 L/min' },
      { channel: 'TS1 (Oil temperature)', value: 34.0, unit: '°C', band: '30.0–40.0 °C' },
      { channel: 'VS1 (Pump bearing vibration)', value: 0.6, unit: 'mm/s', band: '0.50–0.70 mm/s' },
    ],
  },
  'BOB-018': {
    asset_id: 'BOB-018',
    cycle: 1420,
    baseline_version: 'BL-BOB018-v1',
    validity_status: 'UNVERIFIED_STABILITY',
    note: 'Recorded handover measurements only.',
    channels: [
      { channel: 'PS1 (Primary pump pressure)', value: 152.0, unit: 'bar', band: '150.0–160.0 bar' },
      { channel: 'PS2 (Secondary accumulator)', value: 121.0, unit: 'bar', band: '120.0–130.0 bar' },
      { channel: 'FS1 (Circuit flow rate)', value: 19.0, unit: 'L/min', band: '18.5–20.0 L/min' },
      { channel: 'TS1 (Oil temperature)', value: 35.0, unit: '°C', band: '30.0–40.0 °C' },
      { channel: 'VS1 (Pump bearing vibration)', value: 0.58, unit: 'mm/s', band: '0.50–0.70 mm/s' },
    ],
  },
  'EX-117': {
    asset_id: 'EX-117',
    cycle: 1100,
    baseline_version: 'BL-EX117-v1',
    validity_status: 'UNVERIFIED_STABILITY',
    note: 'Recorded handover measurements only.',
    channels: [
      { channel: 'PS1 (Primary pump pressure)', value: 154.5, unit: 'bar', band: '150.0–160.0 bar' },
      { channel: 'PS2 (Secondary accumulator)', value: 122.8, unit: 'bar', band: '120.0–130.0 bar' },
      { channel: 'FS1 (Circuit flow rate)', value: 19.1, unit: 'L/min', band: '18.5–20.0 L/min' },
      { channel: 'TS1 (Oil temperature)', value: 33.5, unit: '°C', band: '30.0–40.0 °C' },
      { channel: 'VS1 (Pump bearing vibration)', value: 0.61, unit: 'mm/s', band: '0.50–0.70 mm/s' },
    ],
  },
};

export const INITIAL_OPERATOR_DECISIONS: OperatorDecisionLogItem[] = [
  {
    time: 'Demo · earlier',
    asset: 'EX-117',
    observed: 'Lubrication interval reached',
    verdict: 'Operation Continue: ACT',
    decision: 'Scheduled lube and pressure check',
    owner: DEMO_IDENTITIES.OPERATOR_BADGE,
    exec: 'Confirmed (simulated)',
    outcome: 'Check recorded (simulated)',
  },
  {
    time: 'Demo · earlier',
    asset: 'LD-032',
    observed: 'Thermal warning',
    verdict: 'Inspection: ACT',
    decision: 'Field technician requested',
    owner: 'SUP-DEMO-2',
    exec: 'Confirmed (simulated)',
    outcome: 'Inspection recorded (simulated)',
  },
  {
    time: 'Demo · earlier',
    asset: 'BOB-018',
    observed: 'Vibration above Level 2 threshold',
    verdict: 'Operation Continue: WAIT',
    decision: 'Continued operation',
    owner: 'OP-DEMO-3',
    exec: 'Not confirmed',
    outcome: 'Unknown',
  },
  {
    time: 'Demo · earlier',
    asset: 'EX-117',
    observed: 'Thermal alert unacknowledged',
    verdict: 'Not evaluated',
    decision: 'None recorded (SLA window expired)',
    owner: 'system-telematics',
    exec: 'n/a',
    outcome: 'Unknown',
  },
];

export function makeEvalRecordContent(
  sc: string,
  cycle: number,
  act: ActionKey,
  e: EvaluationSnapshot,
  evidenceTexts: string[]
): Omit<DemoDecisionRecord, 'chain_id' | 'seq' | 'prev_hash' | 'hash'> {
  const meta = ACTION_META[act];
  return {
    entry_type: 'decision_record',
    record_id: `DR-${sc}-${cycle}-${meta.code}`,
    proposed_action: meta.name,
    evidence_available: evidenceTexts,
    missing_evidence: e.missing,
    required_standard: `${meta.std} ${meta.ver} (illustrative, not frozen)`,
    verdict: e.verdict,
    rationale: e.rationale,
    decision_owner: {
      operational_owner: meta.owner,
      evaluator: 'Lotew evaluator (simulated)',
    },
    later_outcome: 'UNKNOWN at issuance (see linked events)',
    metadata: {
      engine_version: 'demo-engine-0.0 (simulated)',
      configuration_version: 'demo-config-0.1',
      evaluation_time: `cycle ${cycle} (demo availability clock, zero latency assumed)`,
      valid_until: e.validUntil ? `cycle ${e.validUntil}` : 'not applicable',
      evidence_refs: e.refs,
      what_would_change_this: e.change,
      scenario: sc,
      data_label: DEMO_LABEL,
    },
  };
}

export function makeLinkedEventContent(
  sc: string,
  n: number,
  eventType: DemoLinkedEvent['event_type'],
  cycle: number,
  linksTo: string,
  text: string,
  owner?: string
): Omit<DemoLinkedEvent, 'chain_id' | 'seq' | 'prev_hash' | 'hash'> {
  return {
    entry_type: 'linked_event',
    event_id: `EVT-${sc}-${n}`,
    event_type: eventType,
    links_to: linksTo,
    cycle,
    text,
    owner: owner || 'n/a',
    status: 'SIMULATED',
    data_label: DEMO_LABEL,
  };
}

export function buildInitialDemoChains(): {
  ledger: Record<string, DemoLedgerEntry[]>;
  pristine: Record<string, DemoLedgerEntry[]>;
  trusted: Record<string, { head: string; length: number }>;
  liveHistory: Array<{ id: string; cycle: number; act: ActionKey; verdict: EvaluationSnapshot['verdict'] }>;
} {
  const ledger: Record<string, DemoLedgerEntry[]> = {};
  const pristine: Record<string, DemoLedgerEntry[]> = {};
  const trusted: Record<string, { head: string; length: number }> = {};

  const append = (
    chain: string,
    content:
      | Omit<DemoDecisionRecord, 'chain_id' | 'seq' | 'prev_hash' | 'hash'>
      | Omit<DemoLinkedEvent, 'chain_id' | 'seq' | 'prev_hash' | 'hash'>
  ): DemoLedgerEntry => {
    if (!pristine[chain]) pristine[chain] = [];
    if (!ledger[chain]) ledger[chain] = [];
    const pr = pristine[chain];
    const prevHash = pr.length > 0 ? pr[pr.length - 1].hash : '0'.repeat(64);
    const unsigned = {
      ...content,
      chain_id: chain,
      seq: pr.length + 1,
      prev_hash: prevHash,
    };
    const hash = computeEntryHash(unsigned as unknown as Record<string, unknown>);
    const signed = { ...unsigned, hash } as DemoLedgerEntry;
    pr.push(deepClone(signed));
    ledger[chain].push(deepClone(signed));
    trusted[chain] = { head: hash, length: pr.length };
    return signed;
  };

  (['A', 'A2', 'B', 'C'] as const).forEach((sc) => {
    const scen = REPLAY_SCENARIOS[sc];
    scen.steps.forEach((step, idx) => {
      if (!step.evals) return;
      const evidenceUpTo: ScenarioEvidenceItem[] = [];
      scen.steps.forEach((s, i) => {
        if (i <= idx) {
          s.evidence.forEach((x) => {
            if (x.kind === 'obs' || x.kind === 'state') evidenceUpTo.push(x);
          });
        }
      });
      ACTION_ISSUE_ORDER.forEach((act) => {
        const snap = step.evals?.[act];
        if (snap) {
          append(
            scen.chain,
            makeEvalRecordContent(
              sc,
              step.cycle,
              act,
              snap,
              evidenceUpTo.map((x) => `${x.id}: ${x.text}`)
            )
          );
        }
      });
    });

    if (scen.decision) {
      const d = scen.decision;
      const link = `DR-${sc}-${d.cycle}-${ACTION_META[d.links].code}`;
      let n = 1;
      append(scen.chain, makeLinkedEventContent(sc, n++, 'operator_decision', d.cycle, link, d.text, d.owner));
      if (d.execution) {
        append(
          scen.chain,
          makeLinkedEventContent(sc, n++, 'execution', d.execution.cycle, link, d.execution.text, d.owner)
        );
      }
      if (d.outcome) {
        append(scen.chain, makeLinkedEventContent(sc, n++, 'outcome', d.outcome.cycle, link, d.outcome.text, 'n/a'));
      }
    }
  });

  const liveInit = buildLiveEvalSet(false);
  const liveHistory: Array<{
    id: string;
    cycle: number;
    act: ActionKey;
    verdict: EvaluationSnapshot['verdict'];
  }> = [];

  ACTION_ISSUE_ORDER.forEach((act) => {
    const snap = liveInit.evals[act];
    const texts = snap.refs.map((r) => `${r}: ${LIVE_EVIDENCE_TEXT[r]}`);
    const entry = append(
      'LIVE',
      makeEvalRecordContent('LIVE', liveInit.cycle, act, snap, texts)
    ) as DemoDecisionRecord;
    liveHistory.push({
      id: entry.record_id,
      cycle: liveInit.cycle,
      act,
      verdict: snap.verdict,
    });
  });

  // Exported constant referenced to keep linter clean if genesis is needed by API adapters
  void GENESIS_PREV_HASH;

  return { ledger, pristine, trusted, liveHistory };
}
