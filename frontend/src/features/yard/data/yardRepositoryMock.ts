import { DEMO_BASELINES } from '../../../core/data/demoFixtures';
import type {
  AssetAssignmentsResponse,
  AssetBaselineResponse,
  AssetItem,
  BaselineCreateRequest,
  ClaimCreateRequest,
  ClaimItem,
  InsurerAccountItem,
  PostRepairSignoffRequest,
  PostRepairSignoffResponse,
} from '../../../core/models/workspace';
import type { YardRepository } from './yardRepository';

const mockYardAssets: AssetItem[] = [
  { asset_id: 'APU-TRN-01', tenant: 'Metro do Porto — Fleet Engineering', type: 'Rotary Screw Air Compressor (APU)', profile_id: 'metropt3_air_compressor', operating_context: 'LOADED', components: ['Air Compressor', 'Dryer Towers', 'Oil Cooling Circuit'], status: 'Claim under insurer review', assigned_operators: ['operator@metro-ops.example.test'] },
  { asset_id: 'APU-TRN-02', tenant: 'Metro do Porto — Fleet Engineering', type: 'Rotary Screw Air Compressor (APU)', profile_id: 'metropt3_air_compressor', operating_context: 'UNLOADED', components: ['Air Compressor', 'Dryer Towers'], status: 'Active', assigned_operators: ['operator@metro-ops.example.test'] },
  { asset_id: 'APU-TRN-03', tenant: 'Metro Operations Control', type: 'Rotary Screw Air Compressor (APU)', profile_id: 'metropt3_air_compressor', operating_context: 'LOADED', components: ['Air Compressor', 'Dryer Valve DV'], status: 'In operation', assigned_operators: [] },
  { asset_id: 'APU-TRN-04', tenant: 'Metro Operations Control', type: 'Rotary Screw Air Compressor (APU)', profile_id: 'metropt3_air_compressor', operating_context: 'SENSOR_GAP', components: ['Air Compressor', 'Oil Level Sensor'], status: 'Inspection due', assigned_operators: [] },
];

const mockClaims: ClaimItem[] = [
  { claim_id: 'CLM-APU01-2020-04', asset_id: 'APU-TRN-01', rental_party: 'Metro do Porto — Line 3 Fleet', component: 'Air Leak / Pneumatic Pressure Loss (Apr 18, 2020)', amount_demo_usd: 14200, status: 'Under Claim Replay Review · Apr 18 Episode' },
  { claim_id: 'CLM-APU01-2020-07', asset_id: 'APU-TRN-01', rental_party: 'Metro do Porto — Line 3 Fleet', component: 'Air Leak & Jul 16 Maintenance (Jul 15 14:30–19:00; Maint. Jul 16 00:00)', amount_demo_usd: 22800, status: 'Evidence Audit · Jul 15–16 Episode' },
  { claim_id: 'CLM-APU01-2020-06', asset_id: 'APU-TRN-01', rental_party: 'Metro do Porto — Line 3 Fleet', component: 'Air Leak (Jun 5 10:00–Jun 7 14:30) & Maint. Jun 8 16:00 — Return to Service', amount_demo_usd: 9600, status: 'Post-Intervention Baseline v2 Review' },
];

export const yardRepositoryMock: YardRepository = {
  async getYardAssets(): Promise<AssetItem[]> {
    return [...mockYardAssets];
  },
  async getAssetAssignments(assetId: string): Promise<AssetAssignmentsResponse> {
    const matched = mockYardAssets.find((a) => a.asset_id === assetId);
    return {
      asset_id: assetId,
      tenant_id: 'metro_porto',
      operator_emails: [...(matched?.assigned_operators || [])],
    };
  },
  async updateAssetAssignments(assetId: string, operatorEmails: string[]): Promise<AssetAssignmentsResponse> {
    const matched = mockYardAssets.find((a) => a.asset_id === assetId);
    if (matched) {
      matched.assigned_operators = [...operatorEmails];
    }
    return {
      asset_id: assetId,
      tenant_id: 'metro_porto',
      operator_emails: [...operatorEmails],
    };
  },
  async getInsurerAccounts(): Promise<InsurerAccountItem[]> {
    return [
      { email: 'claims@metro-insurer.example.test', name: 'Beatriz Costa (Transit Equipment Insurer)', insurer_org_id: 'INS-METRO-01', status: 'ACTIVE' },
      { email: 'underwriting@iberian-rail.example.test', name: 'Mateus Ferreira (Iberian Rail Underwriters)', insurer_org_id: 'INS-IBERIA-02', status: 'ACTIVE' },
      { email: 'audit@eurotransit-risk.example.test', name: 'Claire Moreau (EuroTransit Risk Assurance)', insurer_org_id: 'INS-EURO-03', status: 'ACTIVE' },
    ];
  },
  async getBaseline(assetId: string, version?: string): Promise<AssetBaselineResponse> {
    if (version && version.toLowerCase().includes('v2')) {
      return {
        ...(DEMO_BASELINES[assetId] || DEMO_BASELINES['APU-TRN-01']),
        baseline_id: `BL-${assetId.replace('-', '')}-v2`,
        baseline_version: 'BL-v2',
        validity_status: 'UNVERIFIED_STABILITY',
        maturation_stage: 'STAGE_1_COLLECTING_WINDOWS',
        clean_active_windows: 3,
        required_active_windows: 6,
        independently_verified: false,
        signoff_actor: null,
        note: 'Post-repair Baseline v2 candidate (Two-Stage maturation: Stage 1 active LOADED windows + Stage 2 sign-off).',
      };
    }
    return DEMO_BASELINES[assetId] || DEMO_BASELINES['APU-TRN-01'];
  },
  async saveBaseline(assetId: string, req: BaselineCreateRequest): Promise<AssetBaselineResponse> {
    const bl: AssetBaselineResponse = {
      asset_id: assetId,
      cycle: req.cycle,
      baseline_version: `BL-${assetId}-c${req.cycle}`,
      validity_status: 'UNVERIFIED_STABILITY',
      note: req.note,
      channels: req.channels || DEMO_BASELINES['APU-TRN-01'].channels,
    };
    DEMO_BASELINES[assetId] = bl;
    return bl;
  },
  async verifyBaselineSignoff(assetId: string, req: PostRepairSignoffRequest): Promise<PostRepairSignoffResponse> {
    return {
      baseline_id: req.baseline_id,
      asset_id: assetId,
      validity_status: 'VERIFIED',
      maturation_stage: 'STAGE_2_VERIFIED',
      clean_active_windows: 6,
      required_active_windows: 6,
      independently_verified: true,
      signoff_actor: req.verifier_id,
      signoff_at: new Date().toISOString(),
      message: `${req.baseline_id} verified and promoted (6/6 clean active LOADED windows).`,
    };
  },
  async getClaims(): Promise<ClaimItem[]> {
    return [...mockClaims];
  },
  async createClaim(req: ClaimCreateRequest): Promise<ClaimItem> {
    const item: ClaimItem = {
      claim_id: `CLM-APU-${mockClaims.length + 1}`,
      asset_id: req.asset_id,
      rental_party: req.rental_party || 'Metro do Porto — Line 3 Fleet',
      component: req.component_name,
      amount_demo_usd: req.amount_demo_usd,
      status: 'Submitted · under insurer review',
    };
    mockClaims.unshift(item);
    return item;
  },
};
