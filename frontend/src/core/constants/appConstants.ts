import type { ActionKey, ProposedActionType, RoleId, RoleMeta, ScenarioId } from '../models/authority';

export const DEMO_LABEL = 'DEMONSTRATION DATA';
export const ZERO_HASH_64 = '0'.repeat(64);
export const GENESIS_PREV_HASH =
  '7f8b92c48100ae981744bc7a10992381992014ff912a781994cba012a91284ba';

export const USE_MOCK_API = import.meta.env.VITE_USE_MOCK_API === 'true';

export const CYCLE_CONSTANTS = {
  HANDOVER: 1665,
  DRIFT_ONSET: 1784,
  THERMAL_GAP: 1795,
  ALARM_CUTOFF: 1811,
  REASSESSMENT: 1812,
  OUTCOME_SEIZURE: 1826,
  REASSESS_START: 1100,
  REASSESS_REUSE: 1103,
  REASSESS_EXPIRED: 1108,
  REASSESS_RESTORED: 1112,
  DROP_DISCONNECT: 1900,
  DROP_UNCONFIRMED: 1903,
  DROP_CORROBORATED: 1904,
} as const;

export const DEMO_IDENTITIES = {
  PRIMARY_ADMIN_EMAIL: 'admin@lotew.io',
  DEFAULT_TENANT_ID: 'TEN-DEMO-YARD-01',
  DEFAULT_CASE_ID: 'CASE-DEMO-204',
  DEFAULT_POLICY_NUMBER: 'POL-DEMO-8812',
  DEFAULT_INSURER_ID: 'INS-DEMO-01',
  OPERATOR_EMAIL: 'operator@contractor.example.test',
  OPERATOR_BADGE: 'OP-DEMO-1',
  INSURER_EMAIL: 'claims@insurer.example.test',
  YARD_EMAIL: 'manager@yard.example.test',
  DEFAULT_WORK_ORDER: 'WO-DEMO-9912',
} as const;

export const ACTION_KEY_TO_BACKEND: Record<ActionKey, ProposedActionType> = {
  inspect: 'INSPECT_PUMP',
  replace: 'REPLACE_PUMP',
  continue: 'CONTINUE_OPERATION',
};

export const BACKEND_ACTION_TO_KEY: Record<ProposedActionType, ActionKey> = {
  INSPECT_PUMP: 'inspect',
  REPLACE_PUMP: 'replace',
  CONTINUE_OPERATION: 'continue',
};

export const ACTION_META: Record<
  ActionKey,
  { name: string; std: string; ver: string; owner: string; code: 'INSP' | 'REPL' | 'CONT' }
> = {
  inspect: {
    name: 'Inspection',
    std: 'STD-INSPECT',
    ver: 'v0.1-demo',
    owner: 'Demo Contractor Ltd (operator)',
    code: 'INSP',
  },
  replace: {
    name: 'Replacement',
    std: 'STD-REPLACE',
    ver: 'v0.1-demo',
    owner: 'Demo Rental Yard (asset owner)',
    code: 'REPL',
  },
  continue: {
    name: 'Operation Continue',
    std: 'STD-CONTINUE',
    ver: 'v0.1-demo',
    owner: 'Demo Contractor Ltd (operator)',
    code: 'CONT',
  },
};

export const ACTION_EVAL_ORDER: ActionKey[] = ['continue', 'inspect', 'replace'];
export const ACTION_ISSUE_ORDER: ActionKey[] = ['inspect', 'replace', 'continue'];

export const ROLE_CONFIG: Record<RoleId, RoleMeta> = {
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
    label: 'Rental Yard Manager · manager@yard.example.test',
    tenant: 'Demo Rental Yard',
    desc: 'Asset owner workspace',
    basePath: '/yard',
    nav: [
      { key: 'fleet', path: '/yard/fleet', icon: '▦', label: 'Fleet overview' },
      { key: 'assets', path: '/yard/assets', icon: '⚙', label: 'My assets' },
      { key: 'baseline', path: '/yard/baseline', icon: '◉', label: 'Pre-Rental Baseline' },
      { key: 'claims', path: '/yard/claims', icon: '▤', label: 'Damage claims' },
      { key: 'records', path: '/yard/records', icon: '◷', label: 'Decision records' },
    ],
  },
  operator: {
    id: 'operator',
    label: 'Fleet Operator · operator@contractor.example.test',
    tenant: 'Demo Contractor Ltd',
    desc: 'Job-site operations',
    basePath: '/operator',
    nav: [
      { key: 'live', path: '/operator/live', icon: '▦', label: 'Live fleet' },
      { key: 'alarms', path: '/operator/alarms', icon: '⚠', label: 'Active alarms' },
      { key: 'assets', path: '/operator/assets', icon: '⚙', label: 'Assets & components' },
      { key: 'decisions', path: '/operator/decisions', icon: '☷', label: 'Operational decisions' },
      { key: 'history', path: '/operator/history', icon: '◷', label: 'Activity history' },
    ],
  },
  insurer: {
    id: 'insurer',
    label: 'Insurer Claims Adjuster · claims@insurer.example.test',
    tenant: 'Demo Insurer Co.',
    desc: 'Read-only evidence review',
    basePath: '/insurer',
    nav: [
      { key: 'claims', path: '/insurer/claims', icon: '▦', label: 'Claim portfolio' },
      { key: 'replay', path: '/insurer/replay', icon: '◷', label: 'Claim replay' },
      { key: 'records', path: '/insurer/records', icon: '▤', label: 'Decision record packs' },
      { key: 'verify', path: '/insurer/verify', icon: '✓', label: 'Verify integrity' },
    ],
  },
};

export const SCENARIO_ORDER: ScenarioId[] = ['A', 'A2', 'B', 'C'];

export const CHAIN_LABELS: Record<string, string> = {
  A: 'Scenario A · Recorded demo timeline',
  A2: 'Scenario A2 · Simulated alternative',
  B: 'Scenario B · Reassessment',
  C: 'Scenario C · Missing channel and abrupt drop (optional)',
  LIVE: 'Live workspace · EX-204 (operator)',
};

export const VISIBLE_CHAINS_BY_ROLE: Record<'yard' | 'operator' | 'insurer', string[]> = {
  yard: ['A'],
  operator: ['LIVE'],
  insurer: ['A', 'A2', 'B', 'C'],
};

export const REPLAY_SPEEDS = [1, 2, 3] as const;

export const ILLUSTRATIVE_STANDARD_ROWS: string[][] = [
  [
    'Inspection',
    'STD-INSPECT v0.1-demo',
    'One fresh, qualified PS1 (pressure) observation outside the reference band',
    'FS1 flow outside band plus TS1 rise, both fresh and qualified',
    'PS1 no older than 6 cycles',
    'Not required',
    'WAIT when fresh, qualified evidence shows every channel inside the band',
    'No fresh PS1 and no qualified alternative; confirmed sensor fault',
  ],
  [
    'Replacement',
    'STD-REPLACE v0.1-demo',
    'Independent physical inspection confirming the fault, plus one fresh qualified PS1 observation outside the band',
    'None for the inspection (mandatory)',
    'PS1 no older than 6 cycles; inspection report no older than 20 cycles',
    'Mandatory. Several sensors behind one gateway count as ONE source',
    'WAIT only when fresh evidence shows no deviation. Missing evidence is never turned into WAIT',
    'Missing inspection; corroboration from a shared source only; unresolved contradiction',
  ],
  [
    'Operation Continue',
    'STD-CONTINUE v0.1-demo',
    'One fresh, qualified PS1 observation inside the band and no unresolved deviation trend',
    'A recent inspection result that clears the deviation',
    'PS1 no older than 6 cycles',
    'Not required',
    'WAIT when fresh evidence shows deviation (continuing is not justified). WAIT never authorises anything',
    'Expired evidence; unresolved deviation or contradiction; engine failure',
  ],
];
