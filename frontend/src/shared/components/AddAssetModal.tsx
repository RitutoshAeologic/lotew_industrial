import React, { useEffect, useRef, useState } from 'react';
import type { DatasetItem, TenantItem } from '../../core/models/workspace';
import { useAuthStore } from '../../core/store/useAuthStore';
import { useUiStore } from '../../core/store/useUiStore';
import { adminRepository } from '../../features/admin/data/adminRepository';
import { ModalDialog } from './ModalDialog';
import { SelectField } from './SelectField';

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
  const [assetName, setAssetName] = useState('');
  const [profileId, setProfileId] = useState('metropt3_air_compressor');
  const [assetType, setAssetType] = useState('');
  const [componentName, setComponentName] = useState('');
  const [zipFile, setZipFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [errors, setErrors] = useState<{ assetName?: string; assetType?: string; componentName?: string }>({});
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!isOpen) return;
    setAssetName('');
    setAssetType('');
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
        const activeOnly = (res.datasets || []).filter(
          (d) => d.status === 'PILOT_ENABLED' || d.status === 'ACTIVE'
        );
        setDatasets(activeOnly);
        const preferred =
          res.active_profile_id && activeOnly.some((d) => d.profile_id === res.active_profile_id)
            ? res.active_profile_id
            : activeOnly[0]?.profile_id || 'metropt3_air_compressor';
        setProfileId(preferred);
      })
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen, defaultTenant]);

  const close = () => {
    if (!submitting) setOpen(false);
  };

  const handleSubmit = async () => {
    const nextErrors: { assetName?: string; assetType?: string; componentName?: string } = {};
    if (!assetName.trim()) nextErrors.assetName = 'Asset Name is required.';
    if (!assetType.trim()) nextErrors.assetType = 'Equipment Type is required.';
    if (!componentName.trim()) nextErrors.componentName = 'Primary Component Name is required.';
    if (Object.keys(nextErrors).length > 0) {
      setErrors(nextErrors);
      showToast('Please fill in all required asset fields.', 'warning');
      return;
    }

    setSubmitting(true);
    try {
      const created = await adminRepository.createAsset(
        {
          asset_name: assetName.trim(),
          tenant_name: tenantName,
          asset_type: assetType.trim(),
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
        `Asset ${created.asset_name || assetName.trim()} (${created.asset_id}) saved to Supabase${zipFile ? ` with ${zipFile.name}` : ''}.`,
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
            <SelectField
              id="modalTenantName"
              value={tenantName}
              options={tenants.map((t) => ({
                value: t.name,
                label: `${t.name} (${t.industry})`,
              }))}
              onChange={(val) => setTenantName(val)}
              placeholder="Select a tenant organisation"
            />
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
            2. Asset Name *
          </label>
          <input
            id="modalAssetName"
            type="text"
            className="modal-input"
            placeholder="e.g. Auxiliary Compressor Unit 5"
            value={assetName}
            onChange={(e) => {
              setAssetName(e.target.value);
              if (errors.assetName) setErrors((prev) => ({ ...prev, assetName: undefined }));
            }}
          />
          {errors.assetName ? <div className="form-error">{errors.assetName}</div> : null}
        </div>

        <div>
          <label className="plabel" htmlFor="modalAssetType">
            3. Equipment Type *
          </label>
          <input
            id="modalAssetType"
            type="text"
            className="modal-input"
            placeholder="e.g. Rotary Screw Air Compressor (APU)"
            value={assetType}
            onChange={(e) => {
              setAssetType(e.target.value);
              if (errors.assetType) setErrors((prev) => ({ ...prev, assetType: undefined }));
            }}
          />
          {errors.assetType ? <div className="form-error">{errors.assetType}</div> : null}
        </div>

        <div>
          <label className="plabel" htmlFor="modalProfileId">
            3b. Dataset Profile *
          </label>
          <SelectField
            id="modalProfileId"
            value={profileId}
            options={
              datasets.length > 0
                ? datasets.map((d) => ({
                    value: d.profile_id || 'metropt3_air_compressor',
                    label: `${d.name} (${d.status})`,
                  }))
                : [
                    {
                      value: 'metropt3_air_compressor',
                      label: 'MetroPT-3 Air Production Unit (PILOT_ENABLED)',
                    },
                  ]
            }
            onChange={(val) => setProfileId(val)}
          />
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
