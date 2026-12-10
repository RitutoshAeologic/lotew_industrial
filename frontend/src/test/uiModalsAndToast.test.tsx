import { describe, expect, it, beforeEach, vi } from 'vitest';
import { act, render, screen, fireEvent } from '@testing-library/react';
import type { DecisionRecord8Field } from '../core/models/authority';
import { mapBackendRecordToDemoEntry } from '../core/utils/exportRecord';
import { useUiStore } from '../core/store/useUiStore';
import { DecisionRecordModal } from '../shared/components/DecisionRecordModal';
import { Toast } from '../shared/components/Toast';
import { ModalDialog } from '../shared/components/ModalDialog';

describe('Dynamic Toast & Website Modal Components', () => {
  beforeEach(() => {
    useUiStore.getState().clearToast();
  });

  it('queues and renders dynamic alert and success toasts and allows dismissing', () => {
    render(<Toast />);
    act(() => {
      useUiStore.getState().showToast('Level 2 hydraulic alarm active', {
        tone: 'alert',
        title: 'Active Alert',
      });
      useUiStore.getState().showToast('Tenant created successfully', 'success');
    });

    expect(screen.getByText('Level 2 hydraulic alarm active')).toBeInTheDocument();
    expect(screen.getByText('Tenant created successfully')).toBeInTheDocument();

    const dismissButtons = screen.getAllByRole('button', { name: 'Dismiss notification' });
    fireEvent.click(dismissButtons[0]);
    expect(screen.queryByText('Level 2 hydraulic alarm active')).not.toBeInTheDocument();
    expect(screen.getByText('Tenant created successfully')).toBeInTheDocument();
  });

  it('renders accessible website ModalDialog and closes via close button or Escape', () => {
    let closed = false;
    render(
      <ModalDialog
        isOpen={true}
        title="Create Tenant Workspace"
        onClose={() => {
          closed = true;
        }}
      >
        <div>Custom website modal body</div>
      </ModalDialog>
    );

    expect(screen.getByRole('dialog', { name: 'Create Tenant Workspace' })).toBeInTheDocument();
    expect(screen.getByText('Custom website modal body')).toBeInTheDocument();

    fireEvent.keyDown(window, { key: 'Escape' });
    expect(closed).toBe(true);
  });

  it('renders live backend metadata & linked_events and embeds backend_record on modal export', async () => {
    const rawRec: DecisionRecord8Field = {
      evaluation_id: 'EVAL-MODAL-1',
      record_id: 'DR-APU-MODAL-1',
      tenant_id: 'metro_porto',
      asset_id: 'APU-TRN-01',
      cutoff_cycle: 8,
      evaluated_at: '2020-04-18T12:15:00Z',
      engine_version: '1.0.0',
      proposed_action: 'CONTINUE_OPERATION',
      evidence_available: ['TP2=8.9 bar'],
      missing_evidence: [],
      required_standard: 'STD-COMP-CONT-v1',
      verdict: 'ACT',
      rationale: 'Steady LOADED window.',
      decision_owner: { operational_owner: 'Metro Ops' },
      later_outcome: 'OUTCOME: Healthy window',
      what_would_change_this: 'Pressure drop',
      does_not_authorize_operation: false,
      independent_sources_count: 1,
      excluded_fault_channels: [],
      operating_context: 'UNLOADED',
      documented_time: '2020-04-18T12:16:00Z',
      expires_at: '2020-04-18T12:30:00Z',
      linked_events: [
        {
          event_id: 'ev_out_1',
          event_type: 'OUTCOME_VERIFIED',
          detail: 'Compressor finished duty cycle cleanly',
          recorded_by: 'operator@metro-ops.example.test',
          recorded_at: '2020-04-18T12:40:00Z',
        },
      ],
      canonical_data_sha256: 'c'.repeat(64),
      previous_hash: '0'.repeat(64),
      block_hash: 'd'.repeat(64),
      block_index: 1,
    };

    const mapped = mapBackendRecordToDemoEntry(rawRec);
    act(() => {
      useUiStore.getState().openRecordModal('LIVE_API', mapped, rawRec);
    });

    render(<DecisionRecordModal />);
    expect(screen.getByText('UNLOADED')).toBeInTheDocument();
    expect(screen.getByText('2020-04-18T12:16:00Z')).toBeInTheDocument();
    expect(screen.getByText('2020-04-18T12:30:00Z')).toBeInTheDocument();
    expect(
      screen.getByText(/Compressor finished duty cycle cleanly \(ev_out_1/i)
    ).toBeInTheDocument();

    let capturedBlob: Blob | null = null;
    const origCreate = URL.createObjectURL;
    const origRevoke = URL.revokeObjectURL;
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    URL.createObjectURL = vi.fn((blob: Blob) => {
      capturedBlob = blob;
      return 'blob:modal-test';
    });
    URL.revokeObjectURL = vi.fn();

    fireEvent.click(screen.getByRole('button', { name: /Export this record \(JSON\)/i }));
    expect(capturedBlob).not.toBeNull();
    const rawText = await new Promise<string>((resolve) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.readAsText(capturedBlob!);
    });
    const parsed = JSON.parse(rawText);
    expect(parsed.backend_record.record_id).toBe('DR-APU-MODAL-1');
    expect(parsed.backend_record.operating_context).toBe('UNLOADED');

    clickSpy.mockRestore();
    URL.createObjectURL = origCreate;
    URL.revokeObjectURL = origRevoke;
    act(() => {
      useUiStore.getState().closeRecordModal();
    });
  });
});
