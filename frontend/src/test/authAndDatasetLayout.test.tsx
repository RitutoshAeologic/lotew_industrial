import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import type { DecisionRecord8Field } from '../core/models/authority';
import { exportDemoRecordAsJson, mapBackendRecordToDemoEntry } from '../core/utils/exportRecord';
import { LoginPage } from '../features/auth/presentation/LoginPage';
import { insurerRepository } from '../features/insurer/data/insurerRepository';
import { VerifyIntegrityPage } from '../features/insurer/presentation/VerifyIntegrityPage';
import { DemoStrip } from '../shared/components/DemoStrip';

describe('Invite-Only Auth & Production Copy Guards', () => {
  it('renders Sign In without any public Sign Up option', () => {
    render(
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>
    );
    expect(screen.getByText(/Sign in to Lotew Industrial/i)).toBeInTheDocument();
    expect(screen.getByText(/Sign in with your invited work email/i)).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /sign up/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /sign up/i })).not.toBeInTheDocument();
  });

  it('hides sandbox demo controls and fictional wording by default', () => {
    render(<DemoStrip />);
    expect(screen.getByText(/UCI METROPT-3 HISTORICAL TELEMETRY/i)).toBeInTheDocument();
    expect(screen.queryByText(/fictional/i)).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Simulate engine failure/i })).not.toBeInTheDocument();
  });

  it('embeds raw backend_record inside LIVE_API exported JSON packages', async () => {
    const rawRec: DecisionRecord8Field = {
      evaluation_id: 'EVAL-1',
      record_id: 'DR-APU-LIVE-1',
      tenant_id: 'metro_porto',
      asset_id: 'APU-TRN-01',
      cutoff_cycle: 4,
      evaluated_at: '2020-04-18T12:00:57Z',
      engine_version: '1.0.0',
      proposed_action: 'INSPECT_COMPRESSOR',
      evidence_available: ['TP2=7.10 bar'],
      missing_evidence: [],
      required_standard: 'STD-COMP-INSP-v1',
      verdict: 'ACT',
      rationale: 'Deviation confirmed.',
      decision_owner: { operational_owner: 'Metro Ops' },
      later_outcome: 'UNKNOWN',
      what_would_change_this: 'Clean window',
      does_not_authorize_operation: true,
      independent_sources_count: 1,
      excluded_fault_channels: [],
      linked_events: [],
      canonical_data_sha256: 'a'.repeat(64),
      previous_hash: '0'.repeat(64),
      block_hash: 'b'.repeat(64),
      block_index: 1,
    };
    let capturedBlob: Blob | null = null;
    const origCreate = URL.createObjectURL;
    const origRevoke = URL.revokeObjectURL;
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    URL.createObjectURL = vi.fn((blob: Blob) => {
      capturedBlob = blob;
      return 'blob:test';
    });
    URL.revokeObjectURL = vi.fn();

    const mapped = mapBackendRecordToDemoEntry(rawRec);
    exportDemoRecordAsJson('LIVE_API', mapped.record_id, vi.fn(), mapped, rawRec);

    expect(capturedBlob).not.toBeNull();
    const rawText = await new Promise<string>((resolve) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.readAsText(capturedBlob!);
    });
    const parsed = JSON.parse(rawText);
    expect(parsed.format).toBe('lotew-record/1.0');
    expect(parsed.backend_record.record_id).toBe('DR-APU-LIVE-1');
    expect(parsed.backend_record.block_hash).toBe('b'.repeat(64));

    clickSpy.mockRestore();
    URL.createObjectURL = origCreate;
    URL.revokeObjectURL = origRevoke;
  });

  it('verifies valid exported LIVE_API .json files and rejects 1-byte tampered copies', async () => {
    const rawRec: DecisionRecord8Field = {
      evaluation_id: 'EVAL-1',
      record_id: 'DR-APU-LIVE-1',
      tenant_id: 'metro_porto',
      asset_id: 'APU-TRN-01',
      cutoff_cycle: 4,
      evaluated_at: '2020-04-18T12:00:57Z',
      engine_version: '1.0.0',
      proposed_action: 'INSPECT_COMPRESSOR',
      evidence_available: ['TP2=7.10 bar'],
      missing_evidence: [],
      required_standard: 'STD-COMP-INSP-v1',
      verdict: 'ACT',
      rationale: 'Deviation confirmed.',
      decision_owner: { operational_owner: 'Metro Ops' },
      later_outcome: 'UNKNOWN',
      what_would_change_this: 'Clean window',
      does_not_authorize_operation: true,
      independent_sources_count: 1,
      excluded_fault_channels: [],
      linked_events: [],
      canonical_data_sha256: 'a'.repeat(64),
      previous_hash: '0'.repeat(64),
      block_hash: 'b'.repeat(64),
      block_index: 1,
    };
    let capturedBlob: Blob | null = null;
    const origCreate = URL.createObjectURL;
    const origRevoke = URL.revokeObjectURL;
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    URL.createObjectURL = vi.fn((blob: Blob) => {
      capturedBlob = blob;
      return 'blob:test';
    });
    URL.revokeObjectURL = vi.fn();

    const mapped = mapBackendRecordToDemoEntry(rawRec);
    exportDemoRecordAsJson('LIVE_API', mapped.record_id, vi.fn(), mapped, rawRec);
    const rawText = await new Promise<string>((resolve) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.readAsText(capturedBlob!);
    });
    clickSpy.mockRestore();
    URL.createObjectURL = origCreate;
    URL.revokeObjectURL = origRevoke;

    const verifySpy = vi.spyOn(insurerRepository, 'verifyChain').mockImplementation(async (req) => {
      const tampered = req.records[0].rationale !== 'Deviation confirmed.';
      return {
        verified: !tampered,
        head_match: !tampered,
        reason: tampered ? 'Content hash or chain link mismatch detected.' : 'All records verified intact.',
        entries: [
          {
            record_id: req.records[0].record_id,
            block_index: req.records[0].block_index,
            content_hash_match: !tampered,
            chain_link_match: !tampered,
            status: tampered ? 'TAMPER_OR_LINK_MISMATCH' : 'OK',
          },
        ],
      };
    });
    const recsSpy = vi.spyOn(insurerRepository, 'getRecords').mockResolvedValue([rawRec]);

    render(<VerifyIntegrityPage />);
    const input = screen.getByLabelText(/Exported record \(\.json\)/i);

    const validFile = new File([rawText], 'lotew-decision-record-DR-APU-LIVE-1.json', {
      type: 'application/json',
    });
    fireEvent.change(input, { target: { files: [validFile] } });
    await waitFor(() => {
      expect(screen.getByText('File verified')).toBeInTheDocument();
    });

    const parsedObj = JSON.parse(rawText);
    parsedObj.backend_record.rationale = `${parsedObj.backend_record.rationale}!`;
    const tamperedFile = new File([JSON.stringify(parsedObj)], 'tampered.json', {
      type: 'application/json',
    });
    fireEvent.change(input, { target: { files: [tamperedFile] } });
    await waitFor(() => {
      expect(screen.getByText('FILE VERIFICATION FAILED')).toBeInTheDocument();
    });

    verifySpy.mockRestore();
    recsSpy.mockRestore();
  });
});
