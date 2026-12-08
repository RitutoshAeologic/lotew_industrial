import { DEMO_BASELINES } from '../../../core/data/demoFixtures';
import type {
  AssetBaselineResponse,
  AssetItem,
  BaselineCreateRequest,
  ClaimCreateRequest,
  ClaimItem,
} from '../../../core/models/workspace';
import type { YardRepository } from './yardRepository';

const mockYardAssets: AssetItem[] = [
  { asset_id: 'EX-204', tenant: 'Demo Rental Yard', type: 'Excavator', components: ['Hydraulics', 'pump', 'engine'], status: 'Claim under insurer review' },
  { asset_id: 'BOB-018', tenant: 'Demo Rental Yard', type: 'Skid-steer', components: ['Hydraulics', 'lift arm'], status: 'On rent' },
  { asset_id: 'EX-117', tenant: 'Demo Rental Yard', type: 'Excavator', components: ['Hydraulics', 'tracks'], status: 'Operating' },
  { asset_id: 'LD-032', tenant: 'Demo Rental Yard', type: 'Wheel loader', components: ['Engine', 'transmission'], status: 'Inspection due' },
];

const mockClaims: ClaimItem[] = [
  { claim_id: 'DEMO-CLM-204', asset_id: 'EX-204', rental_party: 'Demo Contractor Ltd', component: 'Axial piston main pump', amount_demo_usd: 18500, status: 'Submitted · under insurer review' },
  { claim_id: 'DEMO-CLM-188', asset_id: 'BOB-018', rental_party: 'Demo Site Co.', component: 'Lift arm pin', amount_demo_usd: 3200, status: 'Evidence requested' },
];

export const yardRepositoryMock: YardRepository = {
  async getYardAssets(): Promise<AssetItem[]> {
    return [...mockYardAssets];
  },
  async getBaseline(assetId: string): Promise<AssetBaselineResponse> {
    return DEMO_BASELINES[assetId] || DEMO_BASELINES['EX-204'];
  },
  async saveBaseline(assetId: string, req: BaselineCreateRequest): Promise<AssetBaselineResponse> {
    const bl: AssetBaselineResponse = {
      asset_id: assetId,
      cycle: req.cycle,
      baseline_version: `BL-${assetId}-c${req.cycle}`,
      validity_status: 'UNVERIFIED_STABILITY',
      note: req.note,
      channels: req.channels || DEMO_BASELINES['EX-204'].channels,
    };
    DEMO_BASELINES[assetId] = bl;
    return bl;
  },
  async getClaims(): Promise<ClaimItem[]> {
    return [...mockClaims];
  },
  async createClaim(req: ClaimCreateRequest): Promise<ClaimItem> {
    const item: ClaimItem = {
      claim_id: `DEMO-CLM-${mockClaims.length + 205}`,
      asset_id: req.asset_id,
      rental_party: req.rental_party || 'Demo Contractor Ltd',
      component: req.component_name,
      amount_demo_usd: req.amount_demo_usd,
      status: 'Submitted · under insurer review',
    };
    mockClaims.unshift(item);
    return item;
  },
};
