import { describe, it, expect, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { useAuthStore } from '../core/store/useAuthStore';
import { useUiStore } from '../core/store/useUiStore';
import { TopBar } from '../shared/components/TopBar';
import { SidebarNav } from '../shared/components/SidebarNav';
import { TrendChartSvg } from '../shared/components/TrendChartSvg';
import { ActionEvaluationCard } from '../shared/components/ActionEvaluationCard';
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
});
