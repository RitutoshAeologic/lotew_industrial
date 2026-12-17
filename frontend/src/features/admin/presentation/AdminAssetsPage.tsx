import React, { useCallback, useEffect, useMemo, useState } from 'react';
import type { AssetItem } from '../../../core/models/workspace';
import { useUiStore } from '../../../core/store/useUiStore';
import { DataTable } from '../../../shared/components/DataTable';
import { ModalDialog } from '../../../shared/components/ModalDialog';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { adminRepository } from '../data/adminRepository';

export const AdminAssetsPage: React.FC = () => {
  const showToast = useUiStore((s) => s.showToast);
  const setAddAssetModalOpen = useUiStore((s) => s.setAddAssetModalOpen);
  const registryVersion = useUiStore((s) => s.registryVersion);
  const bumpRegistryVersion = useUiStore((s) => s.bumpRegistryVersion);

  const [assets, setAssets] = useState<AssetItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [searchQuery, setSearchQuery] = useState('');

  const [componentTarget, setComponentTarget] = useState<AssetItem | null>(null);
  const [newComponentsInput, setNewComponentsInput] = useState('');
  const [componentError, setComponentError] = useState<string | null>(null);
  const [savingComponents, setSavingComponents] = useState(false);

  const load = useCallback(() => {
    setLoading(true);
    void adminRepository
      .getAssets()
      .then(setAssets)
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to load asset registry.', 'alert');
      })
      .finally(() => setLoading(false));
  }, [showToast]);

  useEffect(() => {
    load();
  }, [load, registryVersion]);

  const filteredAssets = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return assets;
    return assets.filter((a) => {
      const haystack = [
        a.asset_id,
        a.asset_name || '',
        a.tenant,
        a.type,
        a.status,
        ...(a.components || []),
      ]
        .join(' ')
        .toLowerCase();
      return haystack.includes(q);
    });
  }, [assets, searchQuery]);

  const openComponentModal = (asset: AssetItem) => {
    setComponentTarget(asset);
    setNewComponentsInput('');
    setComponentError(null);
  };

  const closeComponentModal = () => {
    if (!savingComponents) setComponentTarget(null);
  };

  const handleAppendComponents = async () => {
    if (!componentTarget) return;
    const rawItems = newComponentsInput
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
    if (rawItems.length === 0) {
      setComponentError('Enter at least one new component name.');
      return;
    }
    const existingLow = new Set(
      (componentTarget.components || []).map((c) => c.trim().toLowerCase())
    );
    const seenNew = new Set<string>();
    const uniqueNew: string[] = [];
    for (const item of rawItems) {
      const low = item.toLowerCase();
      if (!existingLow.has(low) && !seenNew.has(low)) {
        seenNew.add(low);
        uniqueNew.push(item);
      }
    }
    if (uniqueNew.length === 0) {
      setComponentError('Entered component(s) are already assigned to this asset.');
      return;
    }

    setSavingComponents(true);
    setComponentError(null);
    try {
      const updated = await adminRepository.appendAssetComponents(
        componentTarget.asset_id,
        uniqueNew
      );
      setAssets((prev) =>
        prev.map((row) => (row.asset_id === updated.asset_id ? updated : row))
      );
      setComponentTarget(null);
      bumpRegistryVersion();
      showToast(
        `Appended ${uniqueNew.join(', ')} to ${componentTarget.asset_id}.`,
        'success'
      );
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : 'Failed to append component(s).',
        'alert'
      );
    } finally {
      setSavingComponents(false);
    }
  };

  const statusTone = (status: string) =>
    status === 'Active' || status === 'OPERATIONAL'
      ? 'green'
      : status === 'In operation'
        ? 'blue'
        : 'amber';

  return (
    <>
      <PageHeader
        eyebrow="ASSET CONFIGURATION"
        title="Assets & components"
        subtitle="Create assets and maintain component hierarchies."
        action={
          <button
            type="button"
            className="btn primary"
            onClick={() => setAddAssetModalOpen(true)}
          >
            ＋ Add asset
          </button>
        }
      />

      <SectionCard
        title="Asset registry"
        extra={
          <div style={{ position: 'relative', width: 360, maxWidth: '100%' }}>
            <svg
              aria-hidden="true"
              width="14"
              height="14"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              style={{
                position: 'absolute',
                left: 10,
                top: '50%',
                transform: 'translateY(-50%)',
                color: '#65758a',
                pointerEvents: 'none',
              }}
            >
              <circle cx="11" cy="11" r="8" />
              <line x1="21" y1="21" x2="16.65" y2="16.65" />
            </svg>
            <input
              type="search"
              className="modal-input"
              aria-label="Search asset registry"
              placeholder="Search asset, name, tenant, or component..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              style={{ width: '100%', paddingLeft: 32 }}
            />
          </div>
        }
      >
        <DataTable
          headers={['Asset', 'Tenant', 'Type', 'Components', 'Last activity', 'Status', 'Actions']}
          columnAlign={['left', 'left', 'left', 'left', 'left', 'center', 'center']}
          loading={loading}
          emptyMessage={
            searchQuery.trim()
              ? `No assets match "${searchQuery.trim()}".`
              : 'No assets registered.'
          }
          rows={filteredAssets.map((a) => [
            <div key={`${a.asset_id}-id`}>
              <b>{a.asset_id}</b>
              {a.asset_name && a.asset_name !== a.asset_id ? (
                <div className="small muted">{a.asset_name}</div>
              ) : null}
            </div>,
            a.tenant,
            a.type,
            a.components.join(', '),
            <span key={`${a.asset_id}-last`} className="small muted">
              {a.last || 'Synced'}
            </span>,
            <StatusTag key={a.asset_id} label={a.status} tone={statusTone(a.status)} />,
            <button
              key={`${a.asset_id}-addcomp`}
              type="button"
              className="btn sm"
              style={{ whiteSpace: 'nowrap' }}
              onClick={() => openComponentModal(a)}
            >
              ＋ Add component
            </button>,
          ])}
        />
      </SectionCard>

      <ModalDialog
        isOpen={Boolean(componentTarget)}
        title={`Add Component(s) · ${componentTarget?.asset_id || ''}`}
        subtitle="Components are append-only — existing components assigned to this asset cannot be removed."
        onClose={closeComponentModal}
        footer={
          <>
            <button
              type="button"
              className="btn"
              onClick={closeComponentModal}
              disabled={savingComponents}
            >
              Cancel
            </button>
            <button
              type="button"
              className="btn primary"
              onClick={() => void handleAppendComponents()}
              disabled={savingComponents}
            >
              {savingComponents ? 'Adding...' : 'Add component(s)'}
            </button>
          </>
        }
      >
        {componentTarget ? (
          <div className="modal-grid">
            <div>
              <span className="plabel">Asset Name</span>
              <div className="small" style={{ fontWeight: 600 }}>
                {componentTarget.asset_name || componentTarget.asset_id}{' '}
                <span className="muted mono">({componentTarget.asset_id})</span>
              </div>
            </div>

            <div>
              <span className="plabel">Existing Components</span>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 4 }}>
                {(componentTarget.components || []).map((comp) => (
                  <span key={comp} className="tag" style={{ fontSize: 11, padding: '4px 10px' }}>
                    {comp}
                  </span>
                ))}
              </div>
            </div>

            <div>
              <label className="plabel" htmlFor="appendComponentInput">
                New Component(s) to Add *
              </label>
              <input
                id="appendComponentInput"
                type="text"
                className="modal-input"
                placeholder="e.g. Oil Cooler, Pressure Relief Valve"
                value={newComponentsInput}
                onChange={(e) => {
                  setNewComponentsInput(e.target.value);
                  if (componentError) setComponentError(null);
                }}
              />
              {componentError ? <div className="form-error">{componentError}</div> : null}
            </div>
          </div>
        ) : null}
      </ModalDialog>
    </>
  );
};
