import React, { useCallback, useEffect, useState } from 'react';
import type { AssetItem } from '../../../core/models/workspace';
import { useUiStore } from '../../../core/store/useUiStore';
import { DataTable } from '../../../shared/components/DataTable';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { adminRepository } from '../data/adminRepository';

export const AdminAssetsPage: React.FC = () => {
  const showToast = useUiStore((s) => s.showToast);
  const setAddAssetModalOpen = useUiStore((s) => s.setAddAssetModalOpen);
  const registryVersion = useUiStore((s) => s.registryVersion);

  const [assets, setAssets] = useState<AssetItem[]>([]);
  const [loading, setLoading] = useState(true);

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

      <SectionCard title="Asset registry">
        <DataTable
          headers={['Asset', 'Tenant', 'Type', 'Components', 'Last activity', 'Status']}
          loading={loading}
          rows={assets.map((a) => [
            <b key={`${a.asset_id}-id`}>{a.asset_id}</b>,
            a.tenant,
            a.type,
            a.components.join(', '),
            <span key={`${a.asset_id}-last`} className="small muted">
              {a.last || 'Synced'}
            </span>,
            <StatusTag key={a.asset_id} label={a.status} tone={statusTone(a.status)} />,
          ])}
        />
      </SectionCard>
    </>
  );
};
