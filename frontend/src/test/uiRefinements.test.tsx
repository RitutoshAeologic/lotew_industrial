import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { useAuthStore } from '../core/store/useAuthStore';
import { useUiStore } from '../core/store/useUiStore';
import { TopBar } from '../shared/components/TopBar';
import { SidebarNav } from '../shared/components/SidebarNav';
import { TrendChartSvg } from '../shared/components/TrendChartSvg';
import { ActionEvaluationCard } from '../shared/components/ActionEvaluationCard';
import { YardClaimsPage } from '../features/yard/presentation/YardClaimsPage';
import { yardRepository } from '../features/yard/data/yardRepository';
import { AdminAssetsPage } from '../features/admin/presentation/AdminAssetsPage';
import { adminRepository } from '../features/admin/data/adminRepository';
import { AddAssetModal } from '../shared/components/AddAssetModal';
import type { TelemetryHistoryPoint } from '../core/models/workspace';

describe('Day 2 UI Refinements & Layout Guards', () => {
  beforeEach(() => {
    useUiStore.setState({ toasts: [] });
    useAuthStore.setState({
      token: 'test-jwt-token',
      user: {
        user_id: 'yard@metro-porto.example.test',
        email: 'yard@metro-porto.example.test',
        full_name: 'Carlos Mendes',
        role: 'yard',
        tenant_id: 'metro_porto',
        user_scope: 'TENANT_SCOPED',
        status: 'ACTIVE',
      },
      loading: false,
    });
  });

  it('deduplicates identical active toasts while queuing distinct messages', () => {
    const store = useUiStore.getState();
    store.showToast('Same alert message', { tone: 'alert', title: 'Alert' });
    store.showToast('Same alert message', { tone: 'alert', title: 'Alert' });
    store.showToast('Different info message', { tone: 'info', title: 'Info' });

    const current = useUiStore.getState().toasts;
    expect(current).toHaveLength(2);
    expect(current.map((t) => t.message)).toEqual([
      'Same alert message',
      'Different info message',
    ]);
  });

  it('renders TopBar without Methodology button and displays FLEET MANAGER badge for yard', () => {
    render(
      <MemoryRouter initialEntries={['/yard/claims']}>
        <TopBar />
      </MemoryRouter>
    );

    expect(screen.queryByText(/Methodology/i)).toBeNull();
    expect(screen.getByText(/FLEET MANAGER/i)).toBeTruthy();
    expect(screen.getByText(/Carlos Mendes/i)).toBeTruthy();
  });

  it('renders SidebarNav Sign out button, cancels cleanly, and confirms logout with toast', async () => {
    render(
      <MemoryRouter initialEntries={['/yard/claims']}>
        <SidebarNav />
      </MemoryRouter>
    );

    const signOutBtn = screen.getByRole('button', { name: /Sign out/i });
    fireEvent.click(signOutBtn);

    expect(screen.getByText(/Sign out of Lotew Industrial/i)).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: /^Cancel$/i }));
    expect(useAuthStore.getState().token).toBe('test-jwt-token');

    fireEvent.click(signOutBtn);
    const confirmBtns = screen.getAllByRole('button', { name: /^Sign out$/i });
    fireEvent.click(confirmBtns[confirmBtns.length - 1]);

    await waitFor(() => {
      expect(useAuthStore.getState().token).toBeNull();
      expect(useUiStore.getState().toasts.some((t) => t.title === 'Signed out')).toBe(true);
    });
  });

  it('renders TrendChartSvg with SENSOR_GAP marker and ActionEvaluationCard with 2-column grid', () => {
    const history: TelemetryHistoryPoint[] = [
      {
        cycle: 1,
        timestamp: '2020-04-18T00:05:00Z',
        operating_context: 'LOADED',
        values: { TP2: 8.4, Oil_temperature: 68.5 },
      },
      {
        cycle: 2,
        timestamp: '2020-04-18T00:10:00Z',
        operating_context: 'SENSOR_GAP',
        values: { TP2: null, Oil_temperature: null },
      },
      {
        cycle: 3,
        timestamp: '2020-04-18T00:15:00Z',
        operating_context: 'LOADED',
        values: { TP2: 7.2, Oil_temperature: 76.1 },
      },
    ];

    const { container } = render(
      <>
        <TrendChartSvg
          assetId="APU-TRN-01"
          history={history}
          primaryChannel="TP2"
          secondaryChannel="Oil_temperature"
          primaryUnit="bar"
          thresholdLow={7.5}
          nominalRef={8.5}
        />
        <ActionEvaluationCard
          columns={2}
          cycle={1085}
          idPrefix="DR-APR18"
          evals={{
            inspect: {
              verdict: 'ACT',
              rationale: 'Fresh LOADED degradation satisfies STD-COMP-INSP-v1.',
              missing: [],
              change: 'Inspect compressor unit.',
              validUntil: 1120,
              refs: ['STD-COMP-INSP-v1'],
            },
            continue: {
              verdict: 'WAIT',
              rationale: 'Active restriction.',
              missing: [],
              change: 'Hold until inspection clears.',
              validUntil: null,
              refs: ['STD-COMP-CONT-v1'],
            },
          }}
        />
      </>
    );

    expect(screen.getByText('GAP')).toBeTruthy();
    expect(container.querySelector('.eval-grid-2')).toBeTruthy();
    expect(screen.getByText('Inspect Compressor')).toBeTruthy();
    expect(screen.getByText('Continue Operation')).toBeTruthy();
  });

  it('blocks future dates and end-before-start in Submit Damage Claim UTC inputs', async () => {
    vi.spyOn(yardRepository, 'getClaims').mockResolvedValue([]);
    vi.spyOn(yardRepository, 'getYardAssets').mockResolvedValue([
      {
        asset_id: 'APU-TRN-01',
        tenant_id: 'metro_porto',
        tenant: 'Metro do Porto — Fleet Engineering',
        type: 'Rotary Screw Air Compressor (APU)',
        components: ['Air Compressor'],
        status: 'Active',
      },
    ]);
    vi.spyOn(yardRepository, 'getInsurerAccounts').mockResolvedValue([
      {
        email: 'claims@metro-insurer.example.test',
        name: 'Beatriz Costa',
        insurer_org_id: 'INS-METRO-01',
        status: 'ACTIVE',
      },
    ]);
    const createSpy = vi.spyOn(yardRepository, 'createClaim').mockResolvedValue({
      claim_id: 'CLM-TEST-1',
      asset_id: 'APU-TRN-01',
      rental_party: 'Metro do Porto — Fleet Engineering',
      component: 'Dryer Valve',
      amount_demo_usd: 4500,
      status: 'Submitted · under insurer review',
    });

    render(
      <MemoryRouter initialEntries={['/yard/claims']}>
        <YardClaimsPage />
      </MemoryRouter>
    );

    const newBtn = await screen.findByRole('button', { name: /New claim/i });
    fireEvent.click(newBtn);

    const startInput = screen.getByLabelText(/Incident Start \(UTC\)/i) as HTMLInputElement;
    const endInput = screen.getByLabelText(/Incident End \(UTC\)/i) as HTMLInputElement;
    expect(startInput.max).toMatch(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/);
    expect(endInput.max).toMatch(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/);
    expect(endInput.min).toBe('2020-04-18T00:00');

    // Reject future date (e.g., 2027)
    fireEvent.change(startInput, { target: { value: '2027-01-15T10:00' } });
    fireEvent.change(endInput, { target: { value: '2027-01-15T12:00' } });
    fireEvent.click(screen.getByRole('button', { name: /Submit claim/i }));
    expect(screen.getByText(/cannot be in the future/i)).toBeTruthy();
    expect(createSpy).not.toHaveBeenCalled();

    // Reject Incident End earlier than Incident Start
    fireEvent.change(startInput, { target: { value: '2020-04-18T12:00' } });
    fireEvent.change(endInput, { target: { value: '2020-04-17T12:00' } });
    fireEvent.click(screen.getByRole('button', { name: /Submit claim/i }));
    expect(screen.getByText(/cannot be earlier than Incident Start/i)).toBeTruthy();
    expect(createSpy).not.toHaveBeenCalled();

    // Accept valid UTC incident window and serialize exact UTC Z timestamps
    fireEvent.change(startInput, { target: { value: '2020-04-18T00:00' } });
    fireEvent.change(endInput, { target: { value: '2020-04-18T23:59' } });
    fireEvent.click(screen.getByRole('button', { name: /Submit claim/i }));

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          incident_start_time: '2020-04-18T00:00:00.000Z',
          incident_end_time: '2020-04-18T23:59:00.000Z',
        })
      );
    });

    vi.restoreAllMocks();
  });

  it('uses Asset Name in AddAssetModal and searches & appends components on AdminAssetsPage', async () => {
    useAuthStore.setState({
      token: 'admin-jwt',
      user: {
        user_id: 'admin@lotew.io',
        email: 'admin@lotew.io',
        full_name: 'Elena Vance',
        role: 'admin',
        tenant_id: 'lotew_platform',
        user_scope: 'PLATFORM_INTERNAL',
        status: 'ACTIVE',
      },
      loading: false,
    });
    useUiStore.setState({ isAddAssetModalOpen: true, toasts: [] });

    vi.spyOn(adminRepository, 'getTenants').mockResolvedValue([
      { id: 'metro_porto', name: 'Metro do Porto — Fleet Engineering', industry: 'Rail Pneumatic Fleet', access: 'Active' },
    ]);
    vi.spyOn(adminRepository, 'getDatasets').mockResolvedValue({
      pilot_enabled: 'metropt3_air_compressor',
      active_profile_id: 'metropt3_air_compressor',
      datasets: [
        {
          profile_id: 'metropt3_air_compressor',
          name: 'MetroPT-3 Air Production Unit (APU)',
          tenant: 'Metro do Porto',
          format: 'CSV',
          records: '44,518',
          status: 'PILOT_ENABLED',
        },
      ],
    });
    const createAssetSpy = vi.spyOn(adminRepository, 'createAsset').mockResolvedValue({
      asset_id: 'AST-005-AB12',
      asset_name: 'Auxiliary Compressor Unit 5',
      tenant_id: 'metro_porto',
      tenant: 'Metro do Porto — Fleet Engineering',
      type: 'Rotary Screw Air Compressor (APU)',
      components: ['Air Compressor', 'Oil Cooler'],
      status: 'Active',
    });

    const { unmount } = render(<AddAssetModal />);
    expect(screen.getByLabelText(/2\. Asset Name \*/i)).toBeTruthy();
    expect(screen.queryByLabelText(/Asset ID \/ Identifier/i)).toBeNull();

    fireEvent.change(screen.getByLabelText(/2\. Asset Name \*/i), {
      target: { value: 'Auxiliary Compressor Unit 5' },
    });
    fireEvent.change(screen.getByLabelText(/3\. Equipment Type \*/i), {
      target: { value: 'Rotary Screw Air Compressor (APU)' },
    });
    fireEvent.change(screen.getByLabelText(/4\. Primary Component\(s\) \*/i), {
      target: { value: 'Air Compressor, Oil Cooler' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Register asset/i }));

    await waitFor(() => {
      expect(createAssetSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          asset_name: 'Auxiliary Compressor Unit 5',
          components: ['Air Compressor', 'Oil Cooler'],
        }),
        null
      );
    });
    unmount();

    vi.spyOn(adminRepository, 'getAssets').mockResolvedValue([
      {
        asset_id: 'APU-TRN-01',
        asset_name: 'Metro Train Compressor Unit APU-TRN-01 (Trainset 301)',
        tenant_id: 'metro_porto',
        tenant: 'Metro do Porto — Fleet Engineering',
        type: 'Rotary Screw Air Compressor (APU)',
        components: ['Air Compressor', 'Dryer Towers'],
        status: 'Active',
      },
      {
        asset_id: 'AST-005-AB12',
        asset_name: 'Auxiliary Compressor Unit 5',
        tenant_id: 'metro_porto',
        tenant: 'Metro do Porto — Fleet Engineering',
        type: 'Rotary Screw Air Compressor (APU)',
        components: ['Air Compressor', 'Oil Cooler'],
        status: 'Active',
      },
    ]);
    const appendSpy = vi.spyOn(adminRepository, 'appendAssetComponents').mockResolvedValue({
      asset_id: 'AST-005-AB12',
      asset_name: 'Auxiliary Compressor Unit 5',
      tenant_id: 'metro_porto',
      tenant: 'Metro do Porto — Fleet Engineering',
      type: 'Rotary Screw Air Compressor (APU)',
      components: ['Air Compressor', 'Oil Cooler', 'Pressure Relief Valve'],
      status: 'Active',
    });

    render(<AdminAssetsPage />);
    await screen.findByText('AST-005-AB12');

    // Search filter works in right-aligned header box
    const searchInput = screen.getByLabelText('Search asset registry');
    fireEvent.change(searchInput, { target: { value: 'Auxiliary' } });
    expect(screen.queryByText('APU-TRN-01')).toBeNull();
    expect(screen.getByText('AST-005-AB12')).toBeTruthy();

    // Append-only component modal shows locked existing components and no delete option
    fireEvent.click(screen.getByRole('button', { name: /Add component/i }));
    expect(screen.getByText('Existing Components')).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/New Component\(s\) to Add \*/i), {
      target: { value: 'Pressure Relief Valve' },
    });
    fireEvent.click(screen.getByRole('button', { name: /^Add component\(s\)$/i }));

    await waitFor(() => {
      expect(appendSpy).toHaveBeenCalledWith('AST-005-AB12', ['Pressure Relief Valve']);
    });

    vi.restoreAllMocks();
  });
});
