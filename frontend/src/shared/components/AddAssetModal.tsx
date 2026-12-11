import React, { useEffect, useRef, useState } from 'react';
import type { DatasetItem, TenantItem } from '../../core/models/workspace';
import { useAuthStore } from '../../core/store/useAuthStore';
import { useUiStore } from '../../core/store/useUiStore';
import { adminRepository } from '../../features/admin/data/adminRepository';
import { ModalDialog } from './ModalDialog';

const ASSET_TYPES = [
  'Rotary Screw Air Compressor (APU)',
  'Pneumatic Dryer Unit',
  'Industrial compressor',
  'Hydraulic test bench (Deferred)',
];

export const AddAssetModal: React.FC = () => {
  const currentUser = useAuthStore((s) => s.user);
  const isPlatformAdmin = currentUser?.role === 'admin';
  const isOpen = useUiStore((s) => s.isAddAssetModalOpen);
  const defaultTenant = useUiStore((s) => s.addAssetDefaultTenant);
  const setOpen = useUiStore((s) => s.setAddAssetModalOpen);
  const showToast = useUiStore((s) => s.showToast);
  const bumpRegistryVersion = useUiStore((s) => s.bumpRegistryVersion);

  const [tenants, setTenants] = useState<TenantItem[]>([]);
  const [datasets, setDatasets] = useState<DatasetItem[]>([]);
  const [tenantName, setTenantName] = useState('Metro do Porto — Fleet Engineering');
  const [assetId, setAssetId] = useState('');
  const [profileId, setProfileId] = useState('metropt3_air_compressor');
  const [assetType, setAssetType] = useState('Rotary Screw Air Compressor (APU)');
  const [componentName, setComponentName] = useState('');
  const [zipFile, setZipFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [errors, setErrors] = useState<{ assetId?: string; componentName?: string }>({});
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!isOpen) return;
    setAssetId('');
    setComponentName('');
    setZipFile(null);
    setErrors({});
    void adminRepository
      .getTenants()
      .then((list) => {
        setTenants(list);
        if (defaultTenant && list.some((t) => t.name === defaultTenant)) {
          setTenantName(defaultTenant);
        } else if (list.length > 0 && !list.some((t) => t.name === tenantName)) {
          setTenantName(list[0].name);
        }
      })
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to load tenant list.', 'alert');
      });
    void adminRepository
      .getDatasets()
      .then((res) => {
        setDatasets(res.datasets || []);
        if (res.active_profile_id) {
          setProfileId(res.active_profile_id);
        }
      })
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen, defaultTenant]);

  const close = () => {
    if (!submitting) setOpen(false);
  };

  const handleSubmit = async () => {
    const nextErrors: { assetId?: string; componentName?: string } = {};
    if (!assetId.trim()) nextErrors.assetId = 'Asset Name / Identifier is required.';
    if (!componentName.trim()) nextErrors.componentName = 'Primary Component Name is required.';
    if (Object.keys(nextErrors).length > 0) {
      setErrors(nextErrors);
      showToast('Please fill in all required asset fields.', 'warning');
      return;
    }

    setSubmitting(true);
    try {
      await adminRepository.createAsset(
        {
          asset_id: assetId.trim(),
          tenant_name: tenantName,
          asset_type: assetType,
          profile_id: profileId,
          components: componentName
            .split(',')
            .map((s) => s.trim())
            .filter(Boolean),
        },
        zipFile
      );
      setOpen(false);
      bumpRegistryVersion();
      showToast(
        `Asset ${assetId.trim()} saved to Supabase${zipFile ? ` with ${zipFile.name}` : ''}.`,
        'success'
      );
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to register asset.', 'alert');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <ModalDialog
      isOpen={isOpen}
      title="Add New Asset"
      subtitle="Register an industrial asset in Supabase under a configured dataset profile."
      onClose={close}
      footer={
        <>
          <button type="button" className="btn" onClick={close} disabled={submitting}>
            Cancel
          </button>
          <button
            type="button"
            className="btn primary"
            onClick={() => void handleSubmit()}
            disabled={submitting}
          >
            {submitting ? 'Saving...' : 'Register asset'}
          </button>
        </>
      }
    >
      <div className="modal-grid">
        <div>
          <label className="plabel" htmlFor="modalTenantName">
            1. Tenant Organisation *
          </label>
          {isPlatformAdmin ? (
            <select
              id="modalTenantName"
              className="modal-select"
              value={tenantName}
              onChange={(e) => setTenantName(e.target.value)}
            >
              {tenants.map((t) => (
                <option key={t.id} value={t.name}>
                  {t.name} ({t.industry})
                </option>
              ))}
            </select>
          ) : (
            <input
              id="modalTenantName"
              type="text"
              className="modal-input"
              readOnly
              value={tenantName}
            />
          )}
        </div>

        <div>
          <label className="plabel" htmlFor="modalAssetName">
            2. Asset ID / Identifier *
          </label>
          <input
            id="modalAssetName"
            type="text"
            className="modal-input"
            placeholder="e.g. APU-TRN-05"
            value={assetId}
            onChange={(e) => {
              setAssetId(e.target.value);
              if (errors.assetId) setErrors((prev) => ({ ...prev, assetId: undefined }));
            }}
          />
          {errors.assetId ? <div className="form-error">{errors.assetId}</div> : null}
        </div>

        <div>
          <label className="plabel" htmlFor="modalAssetType">
            3. Equipment Type *
          </label>
          <select
            id="modalAssetType"
            className="modal-select"
            value={assetType}
            onChange={(e) => setAssetType(e.target.value)}
          >
            {ASSET_TYPES.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="plabel" htmlFor="modalProfileId">
            3b. Dataset Profile *
          </label>
          <select
            id="modalProfileId"
            className="modal-select"
            value={profileId}
            onChange={(e) => setProfileId(e.target.value)}
          >
            {datasets.length > 0 ? (
              datasets.map((d) => (
                <option key={d.profile_id || d.name} value={d.profile_id || 'metropt3_air_compressor'}>
                  {d.name} ({d.status})
                </option>
              ))
            ) : (
              <>
                <option value="metropt3_air_compressor">MetroPT-3 Air Production Unit (PILOT_ENABLED)</option>
                <option value="uci_hydraulic_test_bench">UCI Hydraulic Test Bench (DEFERRED)</option>
                <option value="scania_fleet">SCANIA Component X Fleet (DEFERRED)</option>
                <option value="petrobras_3w">Petrobras 3W Oil Well (DEFERRED)</option>
              </>
            )}
          </select>
        </div>

        <div>
          <label className="plabel" htmlFor="modalComponentType">
            4. Primary Component(s) *
          </label>
          <input
            id="modalComponentType"
            type="text"
            className="modal-input"
            placeholder="e.g. Air Compressor, Dryer Towers, Oil Cooling Circuit"
            value={componentName}
            onChange={(e) => {
              setComponentName(e.target.value);
              if (errors.componentName)
                setErrors((prev) => ({ ...prev, componentName: undefined }));
            }}
          />
          {errors.componentName ? <div className="form-error">{errors.componentName}</div> : null}
        </div>

        <div>
          <label className="plabel" htmlFor="modalZipUpload">5. Telemetry Calibration Container (.ZIP, optional)</label>
          <div
            className="dropzone"
            onClick={() => fileInputRef.current?.click()}
            role="button"
            tabIndex={0}
            onKeyDown={(e) => {
              if (e.key === 'Enter' || e.key === ' ') fileInputRef.current?.click();
            }}
          >
            <div style={{ fontSize: '12.5px', fontWeight: 600 }}>
              {zipFile
                ? `✓ Selected: ${zipFile.name} (${(zipFile.size / 1024).toFixed(1)} KB)`
                : 'Click to choose a .zip sensor package'}
            </div>
            <input
              id="modalZipUpload"
              ref={fileInputRef}
              type="file"
              accept=".zip"
              style={{ display: 'none' }}
              onChange={(e) => setZipFile(e.target.files?.[0] ?? null)}
            />
          </div>
        </div>
      </div>
    </ModalDialog>
  );
};
