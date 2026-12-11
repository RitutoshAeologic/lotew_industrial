import type { ActionKey, ProposedActionType, RoleId, RoleMeta, ScenarioId } from '../models/authority';

export const DEMO_LABEL = 'AUTHENTIC HISTORICAL TELEMETRY (UCI METROPT-3) · PROVISIONAL RULES';
export const ZERO_HASH_64 = '0'.repeat(64);
export const GENESIS_PREV_HASH =
  '7f8b92c48100ae981744bc7a10992381992014ff912a781994cba012a91284ba';

export const USE_MOCK_API = import.meta.env.VITE_USE_MOCK_API === 'true';
export const ENABLE_SANDBOX_CONTROLS = import.meta.env.VITE_ENABLE_SANDBOX_CONTROLS === 'true';

export const CYCLE_CONSTANTS = {
  HANDOVER: 1,
  DRIFT_ONSET: 2,
  THERMAL_GAP: 3,
  ALARM_CUTOFF: 4,
  REASSESSMENT: 5,
  OUTCOME_SEIZURE: 6,
  REASSESS_START: 1,
  REASSESS_REUSE: 2,
  REASSESS_EXPIRED: 4,
  REASSESS_RESTORED: 6,
  DROP_DISCONNECT: 1,
  DROP_UNCONFIRMED: 2,
  DROP_CORROBORATED: 6,
} as const;

export const DEMO_IDENTITIES = {
  PRIMARY_ADMIN_EMAIL: 'admin@lotew.io',
  DEFAULT_TENANT_ID: 'metro_porto',
  DEFAULT_ASSET_ID: 'APU-TRN-01',
  DEFAULT_CASE_ID: 'CLM-APU01-2020-04',
  DEFAULT_POLICY_NUMBER: 'POL-METRO-8812',
  DEFAULT_INSURER_ID: 'INS-DEMO-01',
  OPERATOR_EMAIL: 'operator@metro-ops.example.test',
  OPERATOR_BADGE: 'OP-METRO-1',
  INSURER_EMAIL: 'claims@metro-insurer.example.test',
  YARD_EMAIL: 'fleet@metro-porto.example.test',
  DEFAULT_WORK_ORDER: 'WO-METRO-9912',
} as const;

export const ACTION_KEY_TO_BACKEND: Record<ActionKey, ProposedActionType> = {
  inspect: 'INSPECT_COMPRESSOR',
  continue: 'CONTINUE_OPERATION',
  restart: 'POST_REPAIR_RESTART',
  isolate: 'ISOLATE_OR_REPAIR',
};

export const BACKEND_ACTION_TO_KEY: Record<ProposedActionType, ActionKey> = {
  INSPECT_COMPRESSOR: 'inspect',
  CONTINUE_OPERATION: 'continue',
  POST_REPAIR_RESTART: 'restart',
  ISOLATE_OR_REPAIR: 'isolate',
  INSPECT_PUMP: 'inspect',
  REPLACE_PUMP: 'isolate',
};

export const ACTION_META: Record<
  ActionKey,
  { name: string; std: string; ver: string; owner: string; code: 'INSP' | 'CONT' | 'REST' | 'ISOL' }
> = {
  inspect: {
    name: 'Inspect Compressor',
    std: 'STD-COMP-INSP-v1',
    ver: 'v1-provisional',
    owner: 'Metro Operations Control (operator)',
    code: 'INSP',
  },
  continue: {
    name: 'Continue Operation',
    std: 'STD-COMP-CONT-v1',
    ver: 'v1-provisional',
    owner: 'Metro Operations Control (operator)',
    code: 'CONT',
  },
  restart: {
    name: 'Post-Repair Restart',
    std: 'STD-COMP-RESTART-v1',
    ver: 'v1-provisional',
    owner: 'Metro Fleet Engineering (asset owner)',
    code: 'REST',
  },
  isolate: {
    name: 'Isolate / Repair',
    std: 'STD-COMP-REPAIR-v1',
    ver: 'v1-provisional',
    owner: 'Metro Fleet Engineering (asset owner)',
    code: 'ISOL',
  },
};

export const ACTION_EVAL_ORDER: ActionKey[] = ['continue', 'inspect', 'restart', 'isolate'];
export const ACTION_ISSUE_ORDER: ActionKey[] = ['inspect', 'continue', 'restart', 'isolate'];

const OPERATOR_META: RoleMeta = {
  id: 'operator',
  label: 'Control Room Operator · operator@metro-ops.example.test',
  tenant: 'Metro Operations Control',
  desc: 'Live rail APU operations',
  basePath: '/operator',
  nav: [
    { key: 'live', path: '/operator/live', icon: '▦', label: 'Live fleet' },
    { key: 'alarms', path: '/operator/alarms', icon: '⚠', label: 'Active alarms' },
    { key: 'assets', path: '/operator/assets', icon: '⚙', label: 'Assets & components' },
    { key: 'decisions', path: '/operator/decisions', icon: '☷', label: 'Operational decisions' },
    { key: 'history', path: '/operator/history', icon: '◷', label: 'Activity history' },
  ],
};

export const ROLE_CONFIG: Partial<Record<RoleId, RoleMeta>> = {
  admin: {
    id: 'admin',
    label: 'Lotew Super Admin · admin@lotew.io',
    tenant: 'Lotew Platform',
    desc: 'Global administration',
    basePath: '/admin',
    nav: [
      { key: 'overview', path: '/admin/overview', icon: '▦', label: 'Overview' },
      { key: 'tenants', path: '/admin/tenants', icon: '▣', label: 'Tenant directory' },
      { key: 'datasets', path: '/admin/datasets', icon: '⇧', label: 'Datasets & imports' },
      { key: 'assets', path: '/admin/assets', icon: '⚙', label: 'Assets & components' },
      { key: 'standards', path: '/admin/standards', icon: '☷', label: 'Actions & standards' },
      { key: 'users', path: '/admin/users', icon: '♙', label: 'User management' },
    ],
  },
  yard: {
    id: 'yard',
    label: 'Metro Fleet Engineering · fleet@metro-porto.example.test',
    tenant: 'Metro do Porto — Fleet Engineering',
    desc: 'Asset owner workspace',
    basePath: '/yard',
    nav: [
      { key: 'fleet', path: '/yard/fleet', icon: '▦', label: 'Fleet overview' },
      { key: 'assets', path: '/yard/assets', icon: '⚙', label: 'My assets' },
      { key: 'baseline', path: '/yard/baseline', icon: '◉', label: 'Commissioning Baseline' },
      { key: 'claims', path: '/yard/claims', icon: '▤', label: 'Incident & claims' },
      { key: 'records', path: '/yard/records', icon: '◷', label: 'Decision records' },
      { key: 'team', path: '/yard/team', icon: '♙', label: 'Team & invites' },
    ],
  },
  operator: OPERATOR_META,
  // Inspector role commented out until client requests it
  // inspector: {
  //   id: 'inspector',
  //   label: 'Fleet Inspector (Independent QA) · inspector@metro-porto.example.test',
  //   tenant: 'Metro do Porto — Independent QA',
  //   desc: 'Physical inspection & BL-v2 sign-off',
  //   basePath: '/inspector',
  //   nav: [
  //     { key: 'inspections', path: '/inspector/inspections', icon: '✓', label: 'QA Verification & Sign-Off' },
  //     { key: 'records', path: '/inspector/records', icon: '◷', label: 'Decision records' },
  //   ],
  // },
  insurer: {
    id: 'insurer',
    label: 'Equipment Underwriter · claims@metro-insurer.example.test',
    tenant: 'Transit Equipment Insurer',
    desc: 'Read-only evidence review',
    basePath: '/insurer',
    nav: [
      { key: 'claims', path: '/insurer/claims', icon: '▦', label: 'Incident portfolio' },
      { key: 'replay', path: '/insurer/replay', icon: '◷', label: 'Episode replay' },
      { key: 'records', path: '/insurer/records', icon: '▤', label: 'Decision record packs' },
      { key: 'verify', path: '/insurer/verify', icon: '✓', label: 'Verify integrity' },
    ],
  },
};

export function getRoleMeta(roleId: RoleId): RoleMeta {
  return ROLE_CONFIG[roleId] ?? OPERATOR_META;
}

export const SCENARIO_ORDER: ScenarioId[] = ['A', 'A2', 'B', 'C'];

export const CHAIN_LABELS: Record<string, string> = {
  A: 'Episode A · Apr 18 Air Leak (Recorded)',
  A2: 'Episode A2 · Apr 18 Inspection Dispatched',
  B: 'Episode B · May 29 15m TTL Expiry Reassessment',
  C: 'Episode C · Jun 5–8 Fault & BL-v2 Post-Repair Restart',
  LIVE: 'Live workspace · APU-TRN-01 (operator)',
};

export const VISIBLE_CHAINS_BY_ROLE: Record<'yard' | 'operator' | 'insurer', string[]> = {
  yard: ['A'],
  operator: ['LIVE'],
  insurer: ['A', 'A2', 'B', 'C'],
};

export const REPLAY_SPEEDS = [1, 2, 3] as const;

export const ILLUSTRATIVE_STANDARD_ROWS: string[][] = [
  [
    'Inspect Compressor (STD-COMP-INSP-v1)',
    'STD-COMP-INSP-v1 v1-provisional',
    'Fresh LOADED window with TP2 < 7.5 bar, Oil_temperature > 75.0 degC, or DV_pressure > 1.0 bar',
    'LPS == 1 or Oil_level == 0 inside LOADED window',
    '<= 900s (15 min) provisional TTL without telemetry',
    'Preferred via distinct gateway or cross-channel check',
    'WAIT when compressor is UNLOADED (COMP=1) or OFFLINE, or when LOADED channels are nominal',
    'SENSOR_GAP, expired TTL (> 900s), or missing primary channels',
  ],
  [
    'Continue Operation (STD-COMP-CONT-v1)',
    'STD-COMP-CONT-v1 v1-provisional',
    'Verified baseline, fresh telemetry (< 900s), LPS == 0, Oil_level == 1, and healthy LOADED/UNLOADED envelope',
    'None (safety switches mandatory)',
    '<= 900s (15 min) provisional auto-expiry',
    'Requires verified baseline',
    'WAIT whenever LPS == 1, Oil_level == 0, or LOADED anomaly active; WAIT never authorizes operation',
    'TTL expiry, SENSOR_GAP, or unverified baseline',
  ],
  [
    'Post-Repair Restart (STD-COMP-RESTART-v1)',
    'STD-COMP-RESTART-v1 v1-provisional',
    'Two-Stage Baseline BL-v2 (>= 6 clean active LOADED 5-min windows AND human sign-off), LPS == 0, Oil_level == 1',
    'None (both Stage 1 & Stage 2 required)',
    '<= 900s (15 min) provisional TTL after maturation',
    'Mandatory independent human sign-off',
    'WAIT when safety restriction (LPS=1 / Oil_level=0) active',
    'BL-v2 Stage 1 (< 6 windows) or Stage 2 unsigned',
  ],
  [
    'Isolate / Repair (STD-COMP-REPAIR-v1)',
    'STD-COMP-REPAIR-v1 v1-provisional',
    'Independent physical inspection corroborating severe LOADED fault or active safety lock',
    'Escalated multi-sensor fault (TP2 < 7.0 bar, Oil_temperature > 75 degC, DV_pressure > 1.0 bar)',
    '<= 900s (15 min) telemetry freshness',
    'Mandatory distinct provenance group inspection',
    'WAIT when fault not yet corroborated above threshold',
    'Missing independent physical inspection or stale window',
  ],
];
