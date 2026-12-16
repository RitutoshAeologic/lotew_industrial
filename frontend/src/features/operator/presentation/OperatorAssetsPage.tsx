import React, { useEffect, useState } from 'react';
import type { AssetItem, OperatorObservationResponse } from '../../../core/models/workspace';
import { apiClient } from '../../../core/network/apiClient';
import { API_ENDPOINTS } from '../../../core/network/apiEndpoints';
import { getErrorMessage } from '../../../core/network/networkException';
import { useAuthStore } from '../../../core/store/useAuthStore';
import { useOperatorStore } from '../../../core/store/useOperatorStore';
import { useUiStore } from '../../../core/store/useUiStore';
import { DataTable } from '../../../shared/components/DataTable';
import { ModalDialog } from '../../../shared/components/ModalDialog';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { SelectField } from '../../../shared/components/SelectField';
import { StatusTag } from '../../../shared/components/StatusTag';
import { adminRepository } from '../../admin/data/adminRepository';

const SUBMISSION_TYPES = [
  { value: 'OBSERVATION', label: 'Field Observation' },
  { value: 'READING', label: 'Manual Sensor Reading' },
  { value: 'PHOTO', label: 'Inspection Photo' },
  { value: 'DOCUMENT', label: 'Inspection / Field Document' },
  { value: 'SERVICE_RECORD', label: 'Service Record' },
  { value: 'INCIDENT_REPORT', label: 'Incident Report' },
];

export const OperatorAssetsPage: React.FC = () => {
  const currentUser = useAuthStore((s) => s.user);
  const opState = useOperatorStore((s) => s.opState);
  const showToast = useUiStore((s) => s.showToast);
  const registryVersion = useUiStore((s) => s.registryVersion);

  const [assets, setAssets] = useState<AssetItem[]>([]);
  const [loading, setLoading] = useState(true);

  const [submitAsset, setSubmitAsset] = useState<AssetItem | null>(null);
  const [submissionType, setSubmissionType] = useState('OBSERVATION');
  const [componentId, setComponentId] = useState('system');
  const [notes, setNotes] = useState('');
  const [readingChannel, setReadingChannel] = useState('TP2');
  const [readingValue, setReadingValue] = useState('');
  const [readingUnit, setReadingUnit] = useState('bar');
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [lastResult, setLastResult] = useState<OperatorObservationResponse | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    void adminRepository
      .getAssets()
      .then(setAssets)
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to load operator assets.', 'alert');
      })
      .finally(() => setLoading(false));
  }, [registryVersion, showToast]);

  const apu01Status = {
    Awaiting: 'Compressor deviation · awaiting decision',
    ServiceRequested: 'Service request raised · execution not confirmed',
    Dismissed: 'Alert dismissed',
  }[opState.decision];

  const toneFor = (assetId: string, status: string) => {
    if (assetId === 'APU-TRN-01' && opState.decision === 'Awaiting') return 'amber';
    if (status.toLowerCase().includes('due') || status.toLowerCase().includes('alert')) return 'amber';
    if (status.toLowerCase().includes('operation')) return 'blue';
    return 'green';
  };

  const openSubmitModal = (asset: AssetItem) => {
    setSubmitAsset(asset);
    setSubmissionType('OBSERVATION');
    setComponentId(asset.components[0] || 'system');
    setNotes('');
    setReadingChannel('TP2');
    setReadingValue('');
    setReadingUnit('bar');
    setSelectedFile(null);
    setLastResult(null);
    setSubmitError(null);
  };

  const handleSubmitObservation = async () => {
    if (!submitAsset) return;
    if (!notes.trim() && !readingValue.trim() && !selectedFile) {
      setSubmitError('Provide notes, a sensor reading, or attach a file before submitting.');
      return;
    }
    setSubmitting(true);
    setSubmitError(null);
    try {
      const formData = new FormData();
      formData.append('tenant_id', submitAsset.tenant_id || currentUser?.tenant_id || 'metro_porto');
      formData.append('asset_id', submitAsset.asset_id);
      formData.append('submission_type', submissionType);
      formData.append('notes', notes.trim());
      formData.append('component_id', componentId || 'system');
      if (readingValue.trim() !== '') {
        formData.append('reading_channel', readingChannel.trim() || 'TP2');
        formData.append('reading_value', readingValue.trim());
        formData.append('reading_unit', readingUnit.trim());
      }
      if (selectedFile) {
        formData.append('file', selectedFile);
      }
      const { data } = await apiClient.post<OperatorObservationResponse>(
        API_ENDPOINTS.evidenceSubmitObservation,
        formData,
        { headers: { 'Content-Type': 'multipart/form-data' } }
      );
      setLastResult(data);
      if (data.validation_status === 'REJECTED_CORRUPT') {
        showToast(`Submission rejected by Quality Gate: ${data.reason}`, 'warning');
      } else {
        showToast(`${data.submission_type} validated (${data.validation_status}) for ${data.asset_id}.`, 'success');
      }
    } catch (err) {
      setSubmitError(getErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <>
      <PageHeader
        eyebrow="FLEET OPERATOR WORKSPACE"
        title="Assigned assets"
        subtitle="Access only assets assigned to you by your Rental Tenant Manager and submit validated field evidence or incident reports."
      />

      <SectionCard title={`Assigned assets (${assets.length})`}>
        {!loading && assets.length === 0 ? (
          <p className="small muted">
            No assets are currently assigned to your account. Contact your Rental Tenant Manager to assign assets.
          </p>
        ) : (
          <DataTable
            headers={['Asset ID', 'Tenant', 'Type', 'Component(s) monitored', 'Current status', 'Field Evidence']}
            loading={loading}
            rows={assets.map((a) => [
              <b key={`${a.asset_id}-id`}>{a.asset_id}</b>,
              a.tenant,
              a.type,
              a.components.join(', '),
              <StatusTag
                key={`${a.asset_id}-s`}
                label={a.asset_id === 'APU-TRN-01' ? apu01Status : a.status}
                tone={toneFor(a.asset_id, a.status)}
              />,
              <button
                key={`${a.asset_id}-sub`}
                type="button"
                className="btn sm primary"
                onClick={() => openSubmitModal(a)}
              >
                Submit evidence / incident
              </button>,
            ])}
          />
        )}
      </SectionCard>

      <ModalDialog
        isOpen={Boolean(submitAsset)}
        title={`Submit Field Evidence · ${submitAsset?.asset_id ?? ''}`}
        subtitle="All observations, readings, photos, documents, service records, and incident reports go through Quality Gate validation before entering evidence streams."
        onClose={() => !submitting && setSubmitAsset(null)}
        footer={
          lastResult ? (
            <button type="button" className="btn primary" onClick={() => setSubmitAsset(null)}>
              Done
            </button>
          ) : (
            <>
              <button type="button" className="btn" onClick={() => setSubmitAsset(null)} disabled={submitting}>
                Cancel
              </button>
              <button type="button" className="btn primary" onClick={() => void handleSubmitObservation()} disabled={submitting}>
                {submitting ? 'Validating...' : 'Submit for validation'}
              </button>
            </>
          )
        }
      >
        {lastResult ? (
          <div style={{ display: 'grid', gap: 10 }}>
            <div className={`auth-alert ${lastResult.validation_status === 'REJECTED_CORRUPT' ? 'err' : 'ok'}`}>
              Quality Gate status: <b>{lastResult.validation_status}</b> ({lastResult.quality_flag}) — {lastResult.reason}
            </div>
            <div className="small mono muted">
              SHA-256: {lastResult.raw_file_sha256}
              {lastResult.evidence_id ? ` · Evidence ID: ${lastResult.evidence_id}` : ''}
            </div>
          </div>
        ) : (
          <div className="modal-grid">
            <div>
              <label className="plabel" htmlFor="obsTypeSelect">
                Submission Type *
              </label>
              <SelectField
                id="obsTypeSelect"
                value={submissionType}
                options={SUBMISSION_TYPES}
                onChange={(val) => setSubmissionType(val)}
              />
            </div>
            <div>
              <label className="plabel" htmlFor="obsComponentSelect">
                Component
              </label>
              <SelectField
                id="obsComponentSelect"
                value={componentId}
                options={[
                  ...(submitAsset?.components || ['system']).map((c) => ({
                    value: c,
                    label: c,
                  })),
                  { value: 'system', label: 'Whole unit (system)' },
                ]}
                onChange={(val) => setComponentId(val)}
              />
            </div>
            <div>
              <label className="plabel" htmlFor="obsNotesInput">
                Observation / Service / Incident Notes
              </label>
              <textarea
                id="obsNotesInput"
                className="modal-input"
                rows={3}
                placeholder="Describe physical observation, service action, or incident details..."
                value={notes}
                onChange={(e) => {
                  setNotes(e.target.value);
                  if (submitError) setSubmitError(null);
                }}
              />
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 0.7fr', gap: 10, alignItems: 'end' }}>
              <div>
                <label className="plabel" htmlFor="obsChannelInput">
                  Channel (optional)
                </label>
                <input
                  id="obsChannelInput"
                  className="modal-input"
                  value={readingChannel}
                  onChange={(e) => setReadingChannel(e.target.value)}
                />
              </div>
              <div>
                <label className="plabel" htmlFor="obsValueInput">
                  Value (optional)
                </label>
                <input
                  id="obsValueInput"
                  type="number"
                  step="any"
                  className="modal-input"
                  placeholder="e.g. 9.15"
                  value={readingValue}
                  onChange={(e) => setReadingValue(e.target.value)}
                />
              </div>
              <div>
                <label className="plabel" htmlFor="obsUnitInput">
                  Unit
                </label>
                <input
                  id="obsUnitInput"
                  className="modal-input"
                  value={readingUnit}
                  onChange={(e) => setReadingUnit(e.target.value)}
                />
              </div>
            </div>
            <div>
              <label className="plabel" htmlFor="obsFileInput">
                Attachment (PDF, Photo PNG/JPG, or CSV — optional)
              </label>
              <input
                id="obsFileInput"
                type="file"
                accept=".pdf,.png,.jpg,.jpeg,.csv"
                className="modal-input"
                onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
              />
            </div>
            {submitError ? <div className="form-error">{submitError}</div> : null}
          </div>
        )}
      </ModalDialog>
    </>
  );
};
