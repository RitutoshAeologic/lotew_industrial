import React, { useEffect, useState } from 'react';
import type { TenantItem } from '../../../core/models/workspace';
import { apiClient } from '../../../core/network/apiClient';
import { API_ENDPOINTS } from '../../../core/network/apiEndpoints';
import { getErrorMessage } from '../../../core/network/networkException';
import { useUiStore } from '../../../core/store/useUiStore';
import { SelectField } from '../../../shared/components/SelectField';
import { adminRepository } from '../data/adminRepository';

interface CsvPreviewResult {
  filename: string;
  columns: string[];
  inferred_types: Record<string, string>;
  detected_timestamp_col: string | null;
  row_count_sampled: number;
  median_dt_seconds: number | null;
  suggested_window_seconds: number;
  sample_rows: Record<string, string>[];
  duplicate_for_tenant?: boolean;
  duplicate_asset_id?: string | null;
}

interface ChannelMapDraft {
  csv_col: string;
  channel_name: string;
  unit: string;
  role: 'primary' | 'secondary' | 'state';
  safe_min: string;
  safe_max: string;
  selected: boolean;
}

interface DatasetOnboardingWizardProps {
  onComplete: () => Promise<void> | void;
  onClose: () => void;
}

function deriveDatasetEntityName(filename: string): string {
  const stem = filename.replace(/\.[^.]+$/i, '').trim();
  if (!stem || ['dataset', 'upload', 'data', 'telemetry'].includes(stem.toLowerCase())) {
    return '';
  }
  const parenMatches = [...stem.matchAll(/\(([^)]+)\)/g)]
    .map((m) => m[1].trim())
    .filter((val) => val && !/^\d+$/.test(val));
  if (parenMatches.length > 0) {
    const cleaned = parenMatches[0].replace(/[_-]+/g, ' ').trim();
    if (cleaned) return cleaned;
  }
  return stem.replace(/[_-]+/g, ' ').trim();
}

export const DatasetOnboardingWizard: React.FC<DatasetOnboardingWizardProps> = ({
  onComplete,
  onClose,
}) => {
  const showToast = useUiStore((s) => s.showToast);

  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<CsvPreviewResult | null>(null);
  const [displayName, setDisplayName] = useState('');
  const [assetClass, setAssetClass] = useState('CUSTOM_INDUSTRIAL_MACHINE');
  const [timestampCol, setTimestampCol] = useState('');
  const [windowSeconds, setWindowSeconds] = useState(300);
  const [channelMaps, setChannelMaps] = useState<ChannelMapDraft[]>([]);
  const [tenants, setTenants] = useState<TenantItem[]>([]);
  const [existingProfileNames, setExistingProfileNames] = useState<string[]>([]);
  const [tenantId, setTenantId] = useState('metro_porto');
  const [assetName, setAssetName] = useState('');
  const [activateProfile, setActivateProfile] = useState(false);
  const [busy, setBusy] = useState(false);
  const [ingestPhase, setIngestPhase] = useState<'idle' | 'profile' | 'uploading' | 'processing' | 'done'>('idle');
  const [ingestProgress, setIngestProgress] = useState(0);
  const [ingestStatusText, setIngestStatusText] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [savedProfileId, setSavedProfileId] = useState<string | null>(null);
  const [createdAssetId, setCreatedAssetId] = useState<string | null>(null);
  const [createdAssetName, setCreatedAssetName] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    void adminRepository
      .getTenants({ customerOnly: true })
      .then((list) => {
        if (!active) return;
        setTenants(list);
        if (list.length > 0 && !list.some((t) => t.id === tenantId)) {
          setTenantId(list[0].id);
        }
      })
      .catch(() => {
        // Keep default fallback tenantId cleanly
      });
    void adminRepository
      .getDatasets()
      .then((res) => {
        if (!active) return;
        setExistingProfileNames((res.datasets || []).map((d) => d.name.trim().toLowerCase()));
      })
      .catch(() => {});
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handlePreview = async () => {
    if (!file) {
      setError('Select a CSV file first.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const form = new FormData();
      form.append('file', file);
      form.append('tenant_id', tenantId);
      const { data } = await apiClient.post<CsvPreviewResult>(API_ENDPOINTS.datasetPreviewCsv, form, {
        headers: { 'Content-Type': 'multipart/form-data' },
        timeout: 300000,
      });
      if (data.duplicate_for_tenant) {
        setError(
          `This exact CSV dataset has already been imported for tenant "${tenantId}" (asset: ${data.duplicate_asset_id || 'existing asset'}). Upload a different CSV file or select another tenant.`
        );
        return;
      }
      setPreview(data);
      const baseTitle = file.name.replace(/\.csv$/i, '').replace(/[_-]+/g, ' ').trim();
      setDisplayName((prev) => prev || baseTitle || 'Custom Industrial Dataset');
      const derivedEntity = deriveDatasetEntityName(file.name);
      if (derivedEntity) {
        setAssetName((prev) => prev || derivedEntity);
      }
      const tsCol = data.detected_timestamp_col || data.columns[0] || 'timestamp';
      setTimestampCol(tsCol);
      setWindowSeconds(data.suggested_window_seconds || 300);

      const drafts: ChannelMapDraft[] = data.columns
        .filter((c) => c !== tsCol)
        .map((c, idx) => ({
          csv_col: c,
          channel_name: c,
          unit: '',
          role: idx < 2 ? 'primary' : 'secondary',
          safe_min: '',
          safe_max: '',
          selected: data.inferred_types[c] === 'number' && idx < 8,
        }));
      setChannelMaps(drafts);
      setStep(2);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const handleSaveAndIngest = async () => {
    if (!file || !preview) return;
    const cleanProfileName = displayName.trim();
    if (!cleanProfileName) {
      setError('Dataset profile name is required.');
      return;
    }
    if (existingProfileNames.includes(cleanProfileName.toLowerCase())) {
      setError(`Dataset profile "${cleanProfileName}" already exists. Use a different dataset profile name.`);
      return;
    }
    if (!assetName.trim()) {
      setError('Target asset name is required.');
      return;
    }
    const chosen = channelMaps.filter((c) => c.selected && c.channel_name.trim());
    if (chosen.length === 0) {
      setError('Select at least one numeric sensor column to map.');
      return;
    }

    setBusy(true);
    setError(null);
    setIngestPhase('profile');
    setIngestProgress(6);
    setIngestStatusText('Creating dataset profile & channel schema...');
    let processingTimer: number | null = null;
    try {
      const { data: profRes } = await apiClient.post<{ profile: { profile_id: string } }>(
        API_ENDPOINTS.datasetCustomProfiles,
        {
          display_name: cleanProfileName,
          asset_class: assetClass.trim() || 'CUSTOM_INDUSTRIAL_MACHINE',
          timestamp_col: timestampCol,
          window_seconds: Number(windowSeconds) || 300,
          activate: activateProfile,
          channels: chosen.map((c) => ({
            channel_name: c.channel_name.trim(),
            unit: c.unit.trim(),
            role: c.role,
            safe_min: c.safe_min !== '' ? Number(c.safe_min) : null,
            safe_max: c.safe_max !== '' ? Number(c.safe_max) : null,
          })),
        }
      );

      const profileId = profRes.profile.profile_id;
      setSavedProfileId(profileId);
      setIngestPhase('uploading');
      setIngestProgress(10);
      setIngestStatusText('Uploading CSV telemetry to server...');

      const ingestForm = new FormData();
      ingestForm.append('file', file);
      ingestForm.append('tenant_id', tenantId.trim() || 'metro_porto');
      ingestForm.append('asset_name', assetName.trim());
      ingestForm.append('asset_type', cleanProfileName || 'Custom Asset');
      ingestForm.append('timestamp_col', timestampCol);
      ingestForm.append('window_seconds', String(Number(windowSeconds) || 300));
      ingestForm.append('register_asset', 'true');
      ingestForm.append(
        'channel_mappings_json',
        JSON.stringify(
          chosen.map((c) => ({
            csv_col: c.csv_col,
            channel_name: c.channel_name.trim(),
            unit: c.unit.trim(),
          }))
        )
      );

      const { data: ingRes } = await apiClient.post<{
        rows_ingested: number;
        windows_created: number;
        asset_id: string;
        asset_name?: string;
      }>(API_ENDPOINTS.datasetIngestCsv(profileId), ingestForm, {
        headers: { 'Content-Type': 'multipart/form-data' },
        timeout: 300000,
        onUploadProgress: (evt) => {
          const total = evt.total || file.size || 0;
          if (total > 0) {
            const ratio = Math.min(1, evt.loaded / total);
            const pct = Math.round(10 + ratio * 55);
            setIngestProgress(pct);
            const loadedMb = (evt.loaded / (1024 * 1024)).toFixed(1);
            const totalMb = (total / (1024 * 1024)).toFixed(1);
            if (ratio < 1) {
              setIngestPhase('uploading');
              setIngestStatusText(`Uploading CSV telemetry (${loadedMb} / ${totalMb} MB)...`);
            } else if (processingTimer === null) {
              setIngestPhase('processing');
              setIngestStatusText('Parsing CSV & persisting operational windows to Supabase...');
              processingTimer = window.setInterval(() => {
                setIngestProgress((prev) => (prev < 94 ? prev + 1 : prev));
              }, 700);
            }
          }
        },
      });

      if (processingTimer !== null) {
        window.clearInterval(processingTimer);
        processingTimer = null;
      }
      setIngestPhase('done');
      setIngestProgress(100);
      setIngestStatusText(`Completed: ${ingRes.rows_ingested.toLocaleString()} rows into ${ingRes.windows_created.toLocaleString()} windows.`);

      setCreatedAssetId(ingRes.asset_id);
      setCreatedAssetName(ingRes.asset_name || assetName.trim());
      showToast(
        `Profile "${cleanProfileName}" saved & ingested ${ingRes.rows_ingested} rows into ${ingRes.windows_created} operational windows (${ingRes.asset_id}).`
      );
      setStep(3);
      await onComplete();
    } catch (err) {
      if (processingTimer !== null) {
        window.clearInterval(processingTimer);
      }
      setIngestPhase('idle');
      setIngestProgress(0);
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="csvWizardTitle"
      onClick={(e) => {
        if (!busy && e.target === e.currentTarget) {
          onClose();
        }
      }}
      onKeyDown={(e) => {
        if (busy && e.key === 'Escape') {
          e.preventDefault();
          e.stopPropagation();
        }
      }}
    >
      <div className="modal-card wide" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <div>
            <h3 id="csvWizardTitle">Onboard New CSV Dataset &amp; Column Mapper</h3>
            <p className="small muted">
              Step {step} of 3 · Parse CSV telemetry headers, configure operational windowing, and persist to Supabase.
            </p>
          </div>
          <button type="button" className="btn sm" disabled={busy} onClick={onClose}>
            Close
          </button>
        </div>

        {busy && ingestPhase !== 'idle' ? (
          <div
            role="progressbar"
            aria-valuenow={ingestProgress}
            aria-valuemin={0}
            aria-valuemax={100}
            style={{
              padding: '12px 14px',
              borderRadius: 10,
              background: '#eff6ff',
              border: '1px solid #bfdbfe',
              display: 'grid',
              gap: 8,
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 13 }}>
              <strong style={{ color: '#1e3a8a' }}>{ingestStatusText || 'Ingesting dataset...'}</strong>
              <span className="mono" style={{ fontWeight: 700, color: '#1d4ed8' }}>
                {ingestProgress}%
              </span>
            </div>
            <div
              style={{
                width: '100%',
                height: 8,
                borderRadius: 999,
                background: '#dbeafe',
                overflow: 'hidden',
              }}
            >
              <div
                style={{
                  width: `${ingestProgress}%`,
                  height: '100%',
                  borderRadius: 999,
                  background: '#2563eb',
                  transition: 'width 240ms ease',
                }}
              />
            </div>
            <div className="small muted">
              Please wait — fields and modal close are locked until ingestion completes.
            </div>
          </div>
        ) : null}

        {error ? (
          <div className="auth-alert err" role="alert">
            {error}
          </div>
        ) : null}

        {step === 1 ? (
          <fieldset
            disabled={busy}
            style={{ border: 0, margin: 0, padding: 0, minWidth: 0, display: 'grid', gap: 12, opacity: busy ? 0.72 : 1 }}
          >
            <div className="field">
              <label htmlFor="csvTenantStep1Select">Target tenant workspace *</label>
              <SelectField
                id="csvTenantStep1Select"
                disabled={busy}
                value={tenantId}
                options={
                  tenants.length > 0
                    ? tenants.map((t) => ({
                        value: t.id,
                        label: `${t.name} (${t.id})`,
                      }))
                    : [{ value: tenantId, label: tenantId }]
                }
                onChange={(val) => {
                  setTenantId(val);
                  if (error) setError(null);
                }}
              />
            </div>
            <div className="field">
              <label htmlFor="csvFileInput">Industrial telemetry CSV file</label>
              <input
                id="csvFileInput"
                type="file"
                accept=".csv,text/csv"
                onChange={(e) => {
                  setFile(e.target.files?.[0] || null);
                  if (error) setError(null);
                }}
              />
            </div>
            <div className="small muted">
              Lotew auto-detects timestamp columns, sampling cadence (seconds), and numeric sensor channels without
              modifying any UI code.
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
              <button type="button" className="btn" disabled={busy} onClick={onClose}>
                Cancel
              </button>
              <button type="button" className="btn primary" disabled={busy || !file} onClick={handlePreview}>
                {busy ? 'Inspecting CSV...' : 'Inspect CSV Columns →'}
              </button>
            </div>
          </fieldset>
        ) : null}

        {step === 2 && preview ? (
          <fieldset
            disabled={busy}
            style={{ border: 0, margin: 0, padding: 0, minWidth: 0, display: 'grid', gap: 14, opacity: busy ? 0.72 : 1 }}
          >
            <div className="form-grid-2">
              <div className="field">
                <label htmlFor="profileDisplayName">Dataset profile name</label>
                <input
                  id="profileDisplayName"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="profileAssetClass">Equipment class</label>
                <input
                  id="profileAssetClass"
                  value={assetClass}
                  onChange={(e) => setAssetClass(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="csvTimestampCol">Timestamp column</label>
                <SelectField
                  id="csvTimestampCol"
                  disabled={busy}
                  value={timestampCol}
                  options={preview.columns.map((c) => ({
                    value: c,
                    label: `${c} (${preview.inferred_types[c]})`,
                  }))}
                  onChange={(val) => setTimestampCol(val)}
                />
              </div>
              <div className="field">
                <label htmlFor="csvWindowSec">
                  Aggregation window (seconds · detected dt{' '}
                  {preview.median_dt_seconds ? `${preview.median_dt_seconds}s` : 'n/a'})
                </label>
                <input
                  id="csvWindowSec"
                  type="number"
                  min={10}
                  step={10}
                  value={windowSeconds}
                  onChange={(e) => setWindowSeconds(Number(e.target.value) || 300)}
                />
              </div>
              <div className="field">
                <label htmlFor="csvTenantId">Target tenant ID</label>
                <SelectField
                  id="csvTenantId"
                  disabled={busy}
                  value={tenantId}
                  options={
                    tenants.length > 0
                      ? tenants.map((t) => ({
                          value: t.id,
                          label: `${t.name} (${t.id})`,
                        }))
                      : [{ value: tenantId, label: tenantId }]
                  }
                  onChange={(val) => setTenantId(val)}
                />
              </div>
              <div className="field">
                <label htmlFor="csvAssetName">Target asset name * (Asset ID auto-generated)</label>
                <input
                  id="csvAssetName"
                  placeholder="e.g. Chiller Compressor Unit 1"
                  value={assetName}
                  onChange={(e) => {
                    setAssetName(e.target.value);
                    if (error) setError(null);
                  }}
                />
              </div>
            </div>

            <div style={{ maxHeight: 230, overflowY: 'auto', border: '1px solid var(--line)', borderRadius: 8 }}>
              <table className="tbl">
                <thead>
                  <tr>
                    <th>Include</th>
                    <th>CSV Column</th>
                    <th>Canonical Name</th>
                    <th>Unit</th>
                    <th>Role</th>
                    <th>Safe Min</th>
                    <th>Safe Max</th>
                  </tr>
                </thead>
                <tbody>
                  {channelMaps.map((m, idx) => (
                    <tr key={m.csv_col}>
                      <td>
                        <input
                          aria-label={`Include ${m.csv_col}`}
                          type="checkbox"
                          checked={m.selected}
                          onChange={(e) =>
                            setChannelMaps((prev) =>
                              prev.map((row, i) => (i === idx ? { ...row, selected: e.target.checked } : row))
                            )
                          }
                        />
                      </td>
                      <td className="mono small">{m.csv_col}</td>
                      <td>
                        <input
                          aria-label={`Channel name for ${m.csv_col}`}
                          value={m.channel_name}
                          onChange={(e) =>
                            setChannelMaps((prev) =>
                              prev.map((row, i) => (i === idx ? { ...row, channel_name: e.target.value } : row))
                            )
                          }
                        />
                      </td>
                      <td>
                        <input
                          aria-label={`Unit for ${m.csv_col}`}
                          placeholder="bar / degC"
                          value={m.unit}
                          onChange={(e) =>
                            setChannelMaps((prev) =>
                              prev.map((row, i) => (i === idx ? { ...row, unit: e.target.value } : row))
                            )
                          }
                        />
                      </td>
                      <td>
                        <SelectField
                          ariaLabel={`Role for ${m.csv_col}`}
                          disabled={busy}
                          style={{ padding: '6px 28px 6px 8px', fontSize: '12px', minWidth: '105px' }}
                          value={m.role}
                          options={[
                            { value: 'primary', label: 'primary' },
                            { value: 'secondary', label: 'secondary' },
                            { value: 'state', label: 'state' },
                          ]}
                          onChange={(val) =>
                            setChannelMaps((prev) =>
                              prev.map((row, i) =>
                                i === idx ? { ...row, role: val as 'primary' | 'secondary' | 'state' } : row
                              )
                            )
                          }
                        />
                      </td>
                      <td>
                        <input
                          aria-label={`Safe min for ${m.csv_col}`}
                          type="number"
                          value={m.safe_min}
                          onChange={(e) =>
                            setChannelMaps((prev) =>
                              prev.map((row, i) => (i === idx ? { ...row, safe_min: e.target.value } : row))
                            )
                          }
                        />
                      </td>
                      <td>
                        <input
                          aria-label={`Safe max for ${m.csv_col}`}
                          type="number"
                          value={m.safe_max}
                          onChange={(e) =>
                            setChannelMaps((prev) =>
                              prev.map((row, i) => (i === idx ? { ...row, safe_max: e.target.value } : row))
                            )
                          }
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <label htmlFor="csvActivateCheck" style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13 }}>
              <input
                id="csvActivateCheck"
                type="checkbox"
                checked={activateProfile}
                onChange={(e) => setActivateProfile(e.target.checked)}
              />
              Set as active global pilot profile immediately after ingest
            </label>

            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <button type="button" className="btn" disabled={busy} onClick={() => setStep(1)}>
                ← Back
              </button>
              <button type="button" className="btn primary" disabled={busy} onClick={handleSaveAndIngest}>
                {busy ? 'Saving & Ingesting Windows...' : 'Save Profile & Ingest CSV →'}
              </button>
            </div>
          </fieldset>
        ) : null}

        {step === 3 ? (
          <div style={{ display: 'grid', gap: 12 }}>
            <div className="auth-alert ok">
              Custom dataset profile <b className="mono">{savedProfileId}</b> created and telemetry windows persisted
              under asset <b>{createdAssetName}</b> (<b className="mono">{createdAssetId}</b>).
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
              <button type="button" className="btn primary" onClick={onClose}>
                Done
              </button>
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
};
