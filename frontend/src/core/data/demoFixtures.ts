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
    title: 'Healthy handover baseline BL-APU01-v1 (Feb 1, 2020)',
    evidence: [
      {
        id: 'EA1',
        kind: 'obs',
        text: 'Feb 1 00:24:47Z LOADED window: TP2 10.062 bar, TP3 10.034 bar, DV_pressure -0.024 bar, Oil_temperature 50.03 °C, Motor_current 6.28 A, COMP=0, LPS=0, Oil_level=1',
      },
    ],
    evals: {
      inspect: ev(
        'WAIT',
        'Fresh LOADED readings are inside commissioning reference bands; inspection condition is not triggered.',
        [],
        'LOADED observation showing TP2 < 7.5 bar, Oil_temperature > 75.0 degC, or DV_pressure > 1.0 bar.',
        2,
        ['EA1']
      ),
      continue: ev(
        'ACT',
        'Verified BL-APU01-v1, fresh LOADED channels, LPS=0, and Oil_level=1 satisfy STD-COMP-CONT-v1 (provisional 15m TTL).',
        [],
        '900s telemetry silence TTL expiry, LPS=1, Oil_level=0, or pressure/temp deviation.',
        2,
        ['EA1']
      ),
      restart: ev(
        'GET MORE EVIDENCE',
        'Two-Stage BL-APU01-v2 post-repair maturation not applicable prior to maintenance; independent sign-off required.',
        ['INDEPENDENT_PHYSICAL_INSPECTION (distinct provenance_group required)'],
        'Stage-1 (6 clean active windows) + Stage-2 sign-off.',
        null,
        ['EA1']
      ),
      isolate: ev(
        'GET MORE EVIDENCE',
        'Isolation requires corroborated critical fault and an independent physical inspection.',
        ['INDEPENDENT_PHYSICAL_INSPECTION (distinct provenance_group required)'],
        'Critical compressor deviation + independent inspection.',
        null,
        ['EA1']
      ),
    },
  },
  {
    cycle: CYCLE_CONSTANTS.DRIFT_ONSET,
    title: 'UNLOADED idling interval (COMP=1)',
    evidence: [
      {
        id: 'EA2',
        kind: 'obs',
        text: '2020-02-01T00:29:47Z UNLOADED (COMP=1, TP2=-0.01 bar, Motor_current=4.31 A). Context classifier suppresses false air-leak alarm during UNLOADED idling.',
      },
    ],
    evals: {
      inspect: ev(
        'WAIT',
        'Compressor operating context is UNLOADED (COMP=1). Near-zero TP2 is expected idling behavior, not an air leak.',
        [],
        'Compressor enters LOADED state (COMP=0) with TP2 < 7.5 bar or DV_pressure > 1.0 bar.',
        3,
        ['EA2']
      ),
      continue: ev(
        'ACT',
        'Compressor is safely idling in UNLOADED state with LPS=0 and Oil_level=1 inside 900s freshness window.',
        [],
        'TTL expiry (> 900s), LPS=1, Oil_level=0, or LOADED anomaly.',
        3,
        ['EA2']
      ),
      restart: ev(
        'GET MORE EVIDENCE',
        'Independent physical inspection required for STD-COMP-RESTART-v1.',
        ['INDEPENDENT_PHYSICAL_INSPECTION (distinct provenance_group required)'],
        'Stage-1 + Stage-2 BL-v2 verification.',
        null,
        ['EA2']
      ),
      isolate: ev(
        'GET MORE EVIDENCE',
        'No fault corroborated and no independent inspection on record.',
        ['INDEPENDENT_PHYSICAL_INSPECTION (distinct provenance_group required)'],
        'Corroborated critical fault + physical inspection.',
        null,
        ['EA2']
      ),
    },
  },
  {
    cycle: CYCLE_CONSTANTS.THERMAL_GAP,
    title: 'Telemetry sampling gap (>60s SENSOR_GAP)',
    evidence: [
      {
        id: 'EA3',
        kind: 'obs',
        text: 'Telemetry gap >60s detected in Apr 18 transition window. TP2 missing/unverified for interval.',
      },
    ],
    evals: {
      inspect: ev(
        'GET MORE EVIDENCE',
        'Compressor telemetry in SENSOR_GAP state; fresh complete LOADED window required before clearing or inspecting.',
        ['COMPLETE_CONTINUOUS_WINDOW'],
        'Receive complete telemetry rows with sampling gap <= 60s.',
        null,
        ['EA3']
      ),
      continue: ev(
        'GET MORE EVIDENCE',
        'Missing fresh continuous channels during SENSOR_GAP blocks CONTINUE_OPERATION.',
        ['COMPLETE_CONTINUOUS_WINDOW'],
        'Restore fresh complete telemetry within 900s TTL.',
        null,
        ['EA3']
      ),
      restart: ev(
        'GET MORE EVIDENCE',
        'Cannot validate restart during SENSOR_GAP.',
        ['COMPLETE_CONTINUOUS_WINDOW', 'INDEPENDENT_PHYSICAL_INSPECTION'],
        '6 clean active windows + sign-off.',
        null,
        ['EA3']
      ),
      isolate: ev(
        'GET MORE EVIDENCE',
        'Cannot establish isolation criteria during SENSOR_GAP.',
        ['INDEPENDENT_PHYSICAL_INSPECTION'],
        'Complete LOADED reading + physical inspection.',
        null,
        ['EA3']
      ),
    },
  },
  {
    cycle: CYCLE_CONSTANTS.ALARM_CUTOFF,
    title: 'Apr 18 Air Leak & Oil Temp Deviation (Window #4)',
    evidence: [
      {
        id: 'EA4',
        kind: 'obs',
        text: '2020-04-18T12:00:57Z LOADED window #4 (Apr 18 air leak episode): TP2=7.10 bar (<7.5), TP3=8.10 bar, DV_pressure=1.70 bar (>1.0), Oil_temperature=69.4 °C, COMP=0',
      },
      {
        id: 'DA1',
        kind: 'state',
        text: 'Operator action at Window #4: Dismiss alert recorded separately; evaluation remains immutable.',
      },
    ],
    evals: {
      inspect: ev(
        'ACT',
        'Fresh LOADED compressor deviation (TP2=7.10 bar, Oil_temperature=69.4 °C, DV_pressure=1.70 bar) satisfies STD-COMP-INSP-v1.',
        [],
        'Deviation clearing inside LOADED reference band or 900s window expiry.',
        5,
        ['EA4']
      ),
      continue: ev(
        'WAIT',
        'Active LOADED air leak & oil temp anomaly prevents authorizing continued operation under STD-COMP-CONT-v1.',
        [],
        'Maintenance inspection, repair, and BL-v2 two-stage maturation.',
        5,
        ['EA4']
      ),
      restart: ev(
        'GET MORE EVIDENCE',
        'Independent physical inspection and Two-Stage BL-APU01-v2 verification missing.',
        ['INDEPENDENT_PHYSICAL_INSPECTION (distinct provenance_group required)'],
        'Post-repair 6/6 clean windows + independent sign-off.',
        null,
        ['EA4']
      ),
      isolate: ev(
        'GET MORE EVIDENCE',
        'ISOLATE_OR_REPAIR requires independent physical inspection from a distinct provenance group.',
        ['INDEPENDENT_PHYSICAL_INSPECTION (distinct provenance_group required)'],
        'Independent inspection confirming compressor isolation fault.',
        null,
        ['EA4']
      ),
    },
  },
  {
    cycle: CYCLE_CONSTANTS.OUTCOME_SEIZURE,
    title: 'Post-cutoff unscheduled repair outcome (Window #6)',
    outcome: true,
    evidence: [
      {
        id: 'EA5',
        kind: 'sim-outcome',
        text: 'Later outcome: Sustained Apr 18 pneumatic leak escalated to unscheduled compressor overhaul. Recorded strictly after cutoff.',
      },
    ],
    evals: null,
  },
];

const SCENARIO_A2_STEPS: ReplayScenarioDefinition['steps'] = SCENARIO_A_STEPS.map((s) => {
  if (s.cycle !== CYCLE_CONSTANTS.ALARM_CUTOFF) return s;
  return {
    ...s,
    evidence: [
      s.evidence[0],
      {
        id: 'DA2',
        kind: 'sim-action',
        text: 'Alternative: Operator clicked [ Raise service request ] at Window #4 (WO-METRO-9912). Execution remains separate.',
      },
    ],
  };
});

export const REPLAY_SCENARIOS: Record<ReplayScenarioDefinition['id'], ReplayScenarioDefinition> = {
  A: {
    id: 'A',
    chain: 'A',
    label: 'Episode A · Apr 18 Air Leak (APU-TRN-01)',
    asset: 'APU-TRN-01',
    banner: 'Episode A (Provisional MetroPT-3 MVP) · Apr 18 Air Leak progression up to Window #4 cutoff.',
    steps: SCENARIO_A_STEPS,
    defaultIdx: 3,
    decision: {
      cycle: CYCLE_CONSTANTS.ALARM_CUTOFF,
      links: 'continue',
      text: 'Alert dismissed at Window #4; evaluation at cutoff remains WAIT on CONTINUE_OPERATION',
      owner: 'Metro Operations Control · OP-METRO-1',
      execution: null,
      outcome: {
        cycle: CYCLE_CONSTANTS.OUTCOME_SEIZURE,
        text: 'Apr 18 pneumatic overhaul recorded post-cutoff (excluded from Window #4 evaluation).',
      },
    },
  },
  A2: {
    id: 'A2',
    chain: 'A2',
    label: 'Episode A2 · Apr 18 Service Request Dispatched (APU-TRN-01)',
    asset: 'APU-TRN-01',
    banner: 'Episode A2 · Same Apr 18 telemetry evidence, with inspection dispatch raised by operator.',
    steps: SCENARIO_A2_STEPS,
    defaultIdx: 3,
    decision: {
      cycle: CYCLE_CONSTANTS.ALARM_CUTOFF,
      links: 'inspect',
      text: 'Inspection work order WO-METRO-9912 raised',
      owner: 'Metro Operations Control · OP-METRO-1',
      execution: {
        cycle: 5,
        text: 'Line engineer dispatched for pneumatic inspection',
      },
      outcome: null,
    },
  },
  B: {
    id: 'B',
    chain: 'B',
    label: 'Episode B · Jul 15–16 15m TTL Expiry & Maintenance Hold (APU-TRN-01)',
    asset: 'APU-TRN-01',
    banner: 'Episode B · Jul 15 14:30–19:00 Air Leak (Maint. Jul 16 00:00) demonstrating 900s Continue Operation TTL expiry and documented active maintenance hold [SIMULATED].',
    steps: [
      {
        cycle: 1,
        title: 'Fresh LOADED window (Jul 15 13:45:05Z · jul_15_16.csv)',
        evidence: [
          {
            id: 'EB1',
            kind: 'obs',
            text: 'TP2=8.786 bar, TP3=8.362 bar, Oil_temperature=74.98 °C, LPS=0, Oil_level=1 (within 900s Continue Operation TTL)',
          },
        ],
        evals: {
          continue: ev(
            'ACT',
            'Fresh LOADED readings and verified baseline satisfy STD-COMP-CONT-v1 (configurable 900s illustrative limit).',
            [],
            '900s TTL expiry, maintenance hold, or LOADED anomaly.',
            3,
            ['EB1']
          ),
        },
      },
      {
        cycle: 2,
        title: 'Within 15m Continue Operation TTL cap',
        evidence: [
          {
            id: 'EB2',
            kind: 'obs',
            text: 'Subsequent check inside 900s illustrative Continue Operation TTL window — authority remains valid.',
          },
        ],
        evals: {
          continue: ev(
            'ACT',
            'Fresh window remains within 900s illustrative Continue Operation TTL cap.',
            [],
            '900s elapsed without replacement telemetry or new hold.',
            3,
            ['EB2']
          ),
        },
      },
      {
        cycle: 4,
        title: '18 minutes without replacement telemetry -> Auto Expiry',
        evidence: [
          {
            id: 'EB3',
            kind: 'obs',
            text: '1,080s (> 900s Continue Operation TTL) elapsed without replacement telemetry. Original ACT unchanged; linked GET MORE EVIDENCE issued.',
          },
        ],
        evals: {
          continue: ev(
            'GET MORE EVIDENCE',
            'Illustrative 900s (15 min) Continue Operation freshness limit expired; prior ACT no longer current.',
            ['FRESH_OBSERVATION (exceeds 900s TTL)'],
            'Ingest fresh LOADED telemetry window unless an active restriction supports WAIT.',
            null,
            ['EB3']
          ),
        },
      },
      {
        cycle: 6,
        title: 'Jul 15 18:25:18Z Air Leak + Active Maintenance Hold [SIMULATED]',
        evidence: [
          {
            id: 'EB4',
            kind: 'state',
            text: 'Jul 15 18:25:18Z air leak (TP2=6.998 bar, Oil_temp=79.78 °C, LPS=1 operational evidence) + Documented active maintenance hold [SIMULATED] -> WAIT.',
          },
        ],
        evals: {
          continue: ev(
            'WAIT',
            'Documented active maintenance hold [SIMULATED] independently supports WAIT under STD-COMP-CONT-v1 (WAIT does not authorize Perform Repair).',
            [],
            'Clear active maintenance hold, complete Jul 16 00:00 maintenance, and satisfy Baseline v2 review.',
            null,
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
    label: 'Episode C · Jun 5–8 Air Leak & BL-v2 Return to Service',
    asset: 'APU-TRN-01',
    banner: 'Episode C · Jun 5 10:00–Jun 7 14:30 Air Leak, Maint. Jun 8 16:00 & 4-Condition Baseline v2 Review (Return to Service evaluated separately).',
    steps: [
      {
        cycle: 1,
        title: 'Dryer/Oil sensor disconnection',
        evidence: [
          {
            id: 'EC1',
            kind: 'obs',
            text: 'TP2 signal gap detected; usable channels preserved without silent backfill.',
          },
        ],
        evals: {
          inspect: ev(
            'GET MORE EVIDENCE',
            'Mandatory TP2 reading missing in SENSOR_GAP window.',
            ['VALID_CHANNEL:TP2'],
            'Fresh qualified TP2 reading.',
            null,
            ['EC1']
          ),
          continue: ev(
            'GET MORE EVIDENCE',
            'Missing TP2 channel blocks CONTINUE_OPERATION.',
            ['VALID_CHANNEL:TP2'],
            'Restore fresh TP2.',
            null,
            ['EC1']
          ),
          restart: ev(
            'GET MORE EVIDENCE',
            'BL-APU01-v2 Stage 1 windows incomplete.',
            ['BASELINE_V2_STAGE_1_WINDOWS'],
            'Complete 6 clean active windows + sign-off.',
            null,
            ['EC1']
          ),
          isolate: ev(
            'GET MORE EVIDENCE',
            'Independent inspection and fresh TP2 required.',
            ['VALID_CHANNEL:TP2'],
            'Telemetry restoration.',
            null,
            ['EC1']
          ),
        },
      },
      {
        cycle: 2,
        title: 'Jun 6 19:50:05Z LPS=1 Fault Alert -> WAIT Lock',
        evidence: [
          {
            id: 'EC2',
            kind: 'obs',
            text: '2020-06-06T19:50:05Z (jun_05_08.csv): LOADED TP2=4.686 bar, TP3=4.396 bar, DV_pressure=0.966 bar, Oil_temp=59.98 °C, LPS=1 active switch alert.',
          },
        ],
        evals: {
          inspect: ev(
            'ACT',
            'LOADED fault + LPS=1 satisfies STD-COMP-INSP-v1 inspection dispatch.',
            [],
            'Post-repair clean recovery.',
            3,
            ['EC2']
          ),
          continue: ev(
            'WAIT',
            'Active LPS=1 Low Pressure Switch fault prohibits continued operation (WAIT safety lock).',
            [],
            'Repair, LPS=0, and BL-v2 verification.',
            null,
            ['EC2']
          ),
          restart: ev(
            'GET MORE EVIDENCE',
            'BL-APU01-v2 at 2/6 clean windows; repair & recovery windows incomplete.',
            ['BASELINE_V2_STAGE_1_WINDOWS (2/6)'],
            'Observe 6 clean LOADED windows + human sign-off.',
            null,
            ['EC2']
          ),
          isolate: ev(
            'ACT',
            'Independent inspection + LPS=1 & TP2=6.78 bar corroborate severe fault -> ACT to isolate/repair.',
            [],
            'Completion of post-repair BL-v2.',
            null,
            ['EC2']
          ),
        },
      },
      {
        cycle: 6,
        title: 'Jun 8 16:10:45Z Post-Repair Recovery & BL-v2 Sign-Off',
        evidence: [
          {
            id: 'EC3',
            kind: 'obs',
            text: '2020-06-08T16:10:45Z (post-16:00 maintenance): 6/6 clean active LOADED windows (TP2=9.348 bar, TP3=8.938 bar, DV_pressure=-0.018 bar, Oil_temp=62.83 °C, LPS=0, Oil_level=1) + independent sign-off.',
          },
        ],
        evals: {
          restart: ev(
            'ACT',
            'Two-stage BL-APU01-v2 verified (6/6 clean LOADED windows + human sign-off), LPS=0, and Oil_level=1 satisfy STD-COMP-RESTART-v1.',
            [],
            '900s TTL expiry, LPS=1, Oil_level=0, or pressure/temp drift.',
            7,
            ['EC3']
          ),
          continue: ev(
            'ACT',
            'Verified BL-v2 and healthy LOADED telemetry authorize revenue service operation (15m TTL).',
            [],
            '900s TTL expiry or deviation.',
            7,
            ['EC3']
          ),
          inspect: ev(
            'WAIT',
            'Compressor inside nominal post-repair LOADED envelope; inspection not indicated.',
            [],
            'New LOADED deviation.',
            7,
            ['EC3']
          ),
          isolate: ev(
            'WAIT',
            'Fault resolved after Jun 8 repair.',
            [],
            'New escalated fault.',
            7,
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
  L1: 'Apr 18 Air Leak window: LOADED TP2=7.10 bar, TP3=8.10 bar, DV_pressure=1.70 bar, Oil_temperature=69.4 °C, LPS=0, Oil_level=1 via APU_PLC_GATEWAY',
  L2: 'Independent QA inspection report (distinct provenance group): pneumatic air leak confirmed at dryer assembly',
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
        'Fresh LOADED readings (TP2=7.10 bar, DV_pressure=1.70 bar, Oil_temperature=69.4 °C) satisfy STD-COMP-INSP-v1 (provisional 900s TTL).',
        [],
        '900s telemetry silence expiry or return inside LOADED envelope.',
        5,
        ['L1']
      ),
      continue: ev(
        'WAIT',
        'Active LOADED deviation prevents authorizing continued operation under STD-COMP-CONT-v1.',
        [],
        'Verified post-repair BL-v2 and healthy LOADED readings.',
        5,
        refs
      ),
      restart: withInspection
        ? ev(
            'GET MORE EVIDENCE',
            'Stage-1 BL-APU01-v2 requires 6 clean active LOADED 5-min windows after repair before restart is authorized.',
            ['BASELINE_V2_STAGE_1_WINDOWS (3/6 clean active LOADED windows)'],
            'Complete 6/6 clean active LOADED windows + human sign-off.',
            null,
            refs
          )
        : ev(
            'GET MORE EVIDENCE',
            'Post-repair restart requires BL-APU01-v2 6/6 clean windows AND independent human sign-off.',
            ['INDEPENDENT_PHYSICAL_INSPECTION (distinct provenance_group required)', 'BASELINE_V2_STAGE_1_WINDOWS (3/6)'],
            'Complete Stage 1 clean windows + Stage 2 sign-off.',
            null,
            ['L1']
          ),
      isolate: withInspection
        ? ev(
            'ACT',
            'Independent inspection + LOADED deviation (DV_pressure=2.01 bar, Oil_temperature=76.1 °C) authorize isolation/repair under STD-COMP-REPAIR-v1.',
            [],
            'Post-repair Baseline v2 completion.',
            6,
            ['L1', 'L2']
          )
        : ev(
            'GET MORE EVIDENCE',
            'STD-COMP-REPAIR-v1 requires an independent physical inspection from a distinct provenance group.',
            ['INDEPENDENT_PHYSICAL_INSPECTION (distinct provenance_group required)'],
            'Independent physical inspection confirmation.',
            null,
            ['L1']
          ),
    },
  };
}

export const STATIC_LIVE_EVALS: Record<string, { cycle: number; evals: Record<ActionKey, EvaluationSnapshot> }> = {
  'APU-TRN-02': {
    cycle: 1,
    evals: {
      inspect: ev('WAIT', 'Compressor in UNLOADED (COMP=1) idling mode; low TP2 is normal.', [], 'LOADED deviation.', 2, []),
      continue: ev('ACT', 'Healthy UNLOADED window inside 900s freshness TTL with LPS=0 and Oil_level=1.', [], 'TTL expiry or fault.', 2, []),
      restart: ev('WAIT', 'Active verified baseline BL-APU02-v1 in use.', [], 'Maintenance event.', 2, []),
      isolate: ev('WAIT', 'No critical fault active.', [], 'Escalated LOADED fault.', 2, []),
    },
  },
  'APU-TRN-03': {
    cycle: 6,
    evals: {
      inspect: ev('ACT', 'Jul 15 18:25Z LOADED air leak window (TP2=6.998 bar, LPS=1 operational evidence) triggers inspection.', [], 'Maintenance completion.', 7, []),
      continue: ev('WAIT', 'Documented active maintenance hold [SIMULATED] blocks Continue Operation.', [], 'Clear hold + Jul 16 maintenance + BL-v2 review.', 7, []),
      restart: ev('GET MORE EVIDENCE', 'Baseline v2 review conditions incomplete (pending windows & sign-off).', ['BASELINE_V2_STAGE_1_WINDOWS'], '6/6 clean windows (30m) + inspection + sign-off.', null, []),
      isolate: ev('GET MORE EVIDENCE', 'Independent QA inspection [SIMULATED] required for Perform Repair.', ['INDEPENDENT_PHYSICAL_INSCTION'], 'Inspection confirmation.', null, []),
    },
  },
  'APU-TRN-04': {
    cycle: 2,
    evals: {
      inspect: ev('GET MORE EVIDENCE', 'Telemetry currently in SENSOR_GAP state (>60s gap).', ['COMPLETE_CONTINUOUS_WINDOW'], 'Fresh telemetry window.', null, []),
      continue: ev('GET MORE EVIDENCE', 'SENSOR_GAP prevents authorizing Continue Operation.', ['COMPLETE_CONTINUOUS_WINDOW'], 'Fresh telemetry window.', null, []),
      restart: ev('GET MORE EVIDENCE', 'Return to Service blocked during gap.', ['COMPLETE_CONTINUOUS_WINDOW'], '6/6 clean windows (30m) + sign-off.', null, []),
      isolate: ev('GET MORE EVIDENCE', 'Cannot Perform Repair on stale gap without inspection.', ['COMPLETE_CONTINUOUS_WINDOW'], 'Complete window + inspection.', null, []),
    },
  },
};

export const DEMO_TELEMETRY_BY_ASSET: Record<string, AssetTelemetryResponse> = {
  'APU-TRN-01': {
    asset_id: 'APU-TRN-01',
    profile_id: 'metropt3_air_compressor',
    episode_id: 'APR_18',
    operating_context: 'LOADED',
    wait_restrictions: [],
    cycle: 4,
    provenance_group: 'APU_PLC_GATEWAY',
    source_count: 1,
    chart_channels: ['TP2', 'TP3', 'Oil_temperature', 'Motor_current'],
    channels: [
      { channel: 'TP2', value: 7.10, unit: 'bar', delta_pct: -29.4 },
      { channel: 'TP3', value: 8.10, unit: 'bar', delta_pct: -19.3 },
      { channel: 'Oil_temperature', value: 69.4, unit: 'degC', delta_pct: 38.7 },
      { channel: 'Motor_current', value: 6.30, unit: 'A', delta_pct: 0.3 },
      { channel: 'DV_pressure', value: 1.70, unit: 'bar', delta_pct: 0.0 },
    ],
    history_series: [
      { cycle: 1, timestamp: '2020-02-01T00:24:47Z', operating_context: 'LOADED', values: { TP2: 10.062, TP3: 10.034, Oil_temperature: 50.03, Motor_current: 6.28 } },
      { cycle: 2, timestamp: '2020-02-01T00:29:47Z', operating_context: 'UNLOADED', values: { TP2: -0.01, TP3: 8.82, Oil_temperature: 51.1, Motor_current: 4.31 } },
      { cycle: 3, timestamp: '2020-04-18T11:55:57Z', operating_context: 'SENSOR_GAP', values: { TP2: null, TP3: 8.40, Oil_temperature: 67.2, Motor_current: null } },
      { cycle: 4, timestamp: '2020-04-18T12:00:57Z', operating_context: 'LOADED', values: { TP2: 7.10, TP3: 8.10, Oil_temperature: 69.4, Motor_current: 6.30 } },
    ],
  },
  'APU-TRN-02': {
    asset_id: 'APU-TRN-02',
    profile_id: 'metropt3_air_compressor',
    episode_id: 'FEB_HEALTHY',
    operating_context: 'UNLOADED',
    wait_restrictions: [],
    cycle: 1,
    provenance_group: 'APU_PLC_GATEWAY',
    source_count: 1,
    chart_channels: ['TP2', 'TP3', 'Oil_temperature', 'Motor_current'],
    channels: [
      { channel: 'TP2', value: -0.01, unit: 'bar', delta_pct: 0.0 },
      { channel: 'TP3', value: 9.05, unit: 'bar', delta_pct: 0.0 },
      { channel: 'Oil_temperature', value: 55.4, unit: 'degC', delta_pct: -1.4 },
      { channel: 'Motor_current', value: 4.31, unit: 'A', delta_pct: 0.0 },
    ],
    history_series: [
      { cycle: 1, timestamp: '2020-02-01T00:24:47Z', operating_context: 'LOADED', values: { TP2: 10.062, TP3: 10.034, Oil_temperature: 50.03, Motor_current: 6.28 } },
      { cycle: 2, timestamp: '2020-02-01T00:29:47Z', operating_context: 'UNLOADED', values: { TP2: -0.01, TP3: 8.95, Oil_temperature: 51.1, Motor_current: 4.31 } },
    ],
  },
};

export const DEMO_BASELINES: Record<string, AssetBaselineResponse> = {
  'APU-TRN-01': {
    asset_id: 'APU-TRN-01',
    baseline_id: 'BL-APU01-v1',
    profile_id: 'metropt3_air_compressor',
    cycle: 1,
    baseline_version: 'BL-APU01-v1',
    validity_status: 'VERIFIED',
    maturation_stage: 'STAGE_2_VERIFIED',
    clean_active_windows: 24,
    required_active_windows: 6,
    independently_verified: true,
    signoff_actor: 'inspector@metro-porto.example.test',
    note: 'Commissioning baseline BL-APU01-v1 (Feb 2020 MetroPT-3 Healthy LOADED/UNLOADED envelope).',
    channels: [
      { channel: 'TP2 (Compressor Outlet Pressure)', value: 9.12, unit: 'bar', band: '7.5–9.8 bar (LOADED)' },
      { channel: 'TP3 (Pneumatic Panel Pressure)', value: 9.05, unit: 'bar', band: '7.5–10.5 bar (LOADED)' },
      { channel: 'DV_pressure (Dryer Valve Drop)', value: -0.02, unit: 'bar', band: '<= 0.50 bar' },
      { channel: 'Oil_temperature (Compressor Oil)', value: 56.2, unit: '°C', band: '<= 75.0 °C' },
      { channel: 'Motor_current (3-Phase Motor)', value: 6.02, unit: 'A', band: '5.0–8.8 A (LOADED)' },
    ],
  },
};

export const INITIAL_OPERATOR_DECISIONS: OperatorDecisionLogItem[] = [
  {
    time: 'Apr 18 · Window #4',
    asset: 'APU-TRN-01',
    observed: 'LOADED TP2=7.10 bar, DV_pressure=1.70 bar, Oil_temp=69.4 °C',
    verdict: 'Inspect Compressor: ACT | Continue: WAIT',
    decision: 'Pending operator action',
    owner: DEMO_IDENTITIES.OPERATOR_BADGE,
    exec: 'Not confirmed',
    outcome: 'Unknown',
  },
  {
    time: 'Jul 15–16 · Window #6',
    asset: 'APU-TRN-03',
    observed: 'LOADED TP2=6.998 bar, Oil_temp=79.78 °C, LPS=1 (operational evidence) -> Active hold [SIMULATED]',
    verdict: 'Continue Operation: WAIT (Documented maintenance hold [SIMULATED])',
    decision: 'Pending Jul 16 00:00 maintenance',
    owner: 'OP-METRO-2',
    exec: 'Not confirmed',
    outcome: 'Maint. recorded Jul 16 00:00 UTC',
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
    required_standard: `${meta.std} ${meta.ver} (Provisional)`,
    verdict: e.verdict,
    rationale: e.rationale,
    decision_owner: {
      operational_owner: meta.owner,
      evaluator: 'Lotew Core Authority Engine v2.1',
    },
    later_outcome: 'UNKNOWN at issuance (see linked events)',
    metadata: {
      engine_version: 'lotew-core-2.1 (MetroPT-3)',
      configuration_version: 'metropt3-provisional-v1',
      evaluation_time: `window ${cycle}`,
      valid_until: e.validUntil ? `window ${e.validUntil} (15m TTL cap)` : 'not applicable',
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
    status: 'RECORDED',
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

  void GENESIS_PREV_HASH;

  return { ledger, pristine, trusted, liveHistory };
}
