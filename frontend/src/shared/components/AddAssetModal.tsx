import React, { useEffect, useMemo, useState } from 'react';
import type { AssetItem, DatasetItem, TenantItem } from '../../core/models/workspace';
import { useAuthStore } from '../../core/store/useAuthStore';
import { useUiStore } from '../../core/store/useUiStore';
import { adminRepository } from '../../features/admin/data/adminRepository';
import { ModalDialog } from './ModalDialog';
import { SelectField } from './SelectField';

const CUSTOM_OPTION = '__CUSTOM__';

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
  const [existingAssets, setExistingAssets] = useState<AssetItem[]>([]);
  const [tenantName, setTenantName] = useState('Metro do Porto — Fleet Engineering');
  const [assetNameSelection, setAssetNameSelection] = useState('AirCompressor');
  const [customAssetName, setCustomAssetName] = useState('');
  const [profileId, setProfileId] = useState('metropt3_air_compressor');
  const [assetType, setAssetType] = useState('');
  const [componentSelection, setComponentSelection] = useState('AirCompressor');
  const [customComponentsInput, setCustomComponentsInput] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [errors, setErrors] = useState<{ assetName?: string; assetType?: string; componentName?: string }>({});

  const predefinedAssetNames = useMemo(() => {
    const seen = new Set<string>();
    const out: string[] = [];
    for (const a of existingAssets) {
      const label = (a.asset_name || a.asset_id || '').trim();
      if (!label) continue;
      const key = label.replace(/\s+/g, '').toLowerCase();
      if (!seen.has(key)) {
        seen.add(key);
        out.push(label);
      }
    }
    return out.length > 0 ? out : ['AirCompressor'];
  }, [existingAssets]);

  const predefinedComponents = useMemo(() => {
    const seen = new Set<string>();
    const out: string[] = [];
    for (const a of existingAssets) {
      for (const raw of a.components || []) {
        const clean = raw.trim();
        if (!clean) continue;
        const key = clean.replace(/\s+/g, '').toLowerCase();
        if (!seen.has(key)) {
          seen.add(key);
          out.push(clean);
        }
      }
    }
    return out.length > 0 ? out : ['AirCompressor'];
  }, [existingAssets]);

  useEffect(() => {
    if (!isOpen) return;
    setAssetNameSelection('AirCompressor');
    setCustomAssetName('');
    setAssetType('');
    setComponentSelection('AirCompressor');
    setCustomComponentsInput('');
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
    void adminRepository
      .getAssets()
      .then((list) => {
        setExistingAssets(list);
        const firstAsset = list.map((a) => (a.asset_name || a.asset_id || '').trim()).find(Boolean);
        const firstComp = list.flatMap((a) => a.components || []).map((c) => c.trim()).find(Boolean);
        if (firstAsset) setAssetNameSelection(firstAsset);
        if (firstComp) setComponentSelection(firstComp);
      })
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen, defaultTenant]);

  const close = () => {
    if (!submitting) setOpen(false);
  };

  const handleSubmit = async () => {
    const resolvedAssetName =
      assetNameSelection === CUSTOM_OPTION ? customAssetName.trim() : assetNameSelection.trim();

    const finalComponents =
      componentSelection === CUSTOM_OPTION
        ? customComponentsInput
            .split(',')
            .map((s) => s.trim())
            .filter(Boolean)
        : [componentSelection.trim()].filter(Boolean);

    const nextErrors: { assetName?: string; assetType?: string; componentName?: string } = {};
    if (!resolvedAssetName) nextErrors.assetName = 'Asset Name is required.';
    if (!assetType.trim()) nextErrors.assetType = 'Equipment Type is required.';
    if (finalComponents.length === 0) nextErrors.componentName = 'Primary Component(s) is required.';
    if (Object.keys(nextErrors).length > 0) {
      setErrors(nextErrors);
      showToast('Please fill in all required asset fields.', 'warning');
      return;
    }

    setSubmitting(true);
    try {
      const created = await adminRepository.createAsset({
        asset_name: resolvedAssetName,
        tenant_name: tenantName,
        asset_type: assetType.trim(),
        profile_id: profileId,
        components: finalComponents,
      });
      setOpen(false);
      bumpRegistryVersion();
      showToast(
        `Asset ${created.asset_name || resolvedAssetName} (${created.asset_id}) saved to Supabase.`,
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
          <SelectField
            id="modalAssetName"
            value={assetNameSelection}
            options={[
              ...predefinedAssetNames.map((n) => ({ value: n, label: n })),
              { value: CUSTOM_OPTION, label: 'Custom (enter new asset name)' },
            ]}
            onChange={(val) => {
              setAssetNameSelection(val);
              if (errors.assetName) setErrors((prev) => ({ ...prev, assetName: undefined }));
            }}
          />
          {assetNameSelection === CUSTOM_OPTION ? (
            <input
              id="modalAssetNameCustom"
              type="text"
              className="modal-input"
              style={{ marginTop: 8 }}
              placeholder="e.g. Auxiliary Compressor Unit 5"
              value={customAssetName}
              onChange={(e) => {
                setCustomAssetName(e.target.value);
                if (errors.assetName) setErrors((prev) => ({ ...prev, assetName: undefined }));
              }}
            />
          ) : null}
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
          <SelectField
            id="modalComponentType"
            value={componentSelection}
            options={[
              ...predefinedComponents.map((c) => ({ value: c, label: c })),
              { value: CUSTOM_OPTION, label: 'Custom (enter new component(s))' },
            ]}
            onChange={(val) => {
              setComponentSelection(val);
              if (errors.componentName) setErrors((prev) => ({ ...prev, componentName: undefined }));
            }}
          />
          {componentSelection === CUSTOM_OPTION ? (
            <input
              id="modalComponentTypeCustom"
              type="text"
              className="modal-input"
              style={{ marginTop: 8 }}
              placeholder="e.g. Air Compressor, Dryer Towers, Oil Cooling Circuit"
              value={customComponentsInput}
              onChange={(e) => {
                setCustomComponentsInput(e.target.value);
                if (errors.componentName)
                  setErrors((prev) => ({ ...prev, componentName: undefined }));
              }}
            />
          ) : null}
          {errors.componentName ? <div className="form-error">{errors.componentName}</div> : null}
        </div>
      </div>
    </ModalDialog>
  );
};
