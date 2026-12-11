import React, { useEffect, useState } from 'react';
import type { AssetItem } from '../../../core/models/workspace';
import { useUiStore } from '../../../core/store/useUiStore';
import { DataTable } from '../../../shared/components/DataTable';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { yardRepository } from '../data/yardRepository';

export const YardAssetsPage: React.FC = () => {
  const showToast = useUiStore((s) => s.showToast);
  const setAddAssetModalOpen = useUiStore((s) => s.setAddAssetModalOpen);
  const registryVersion = useUiStore((s) => s.registryVersion);

  const [assets, setAssets] = useState<AssetItem[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    void yardRepository
      .getYardAssets()
      .then(setAssets)
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to load yard assets.', 'alert');
      })
      .finally(() => setLoading(false));
  }, [registryVersion, showToast]);

  const toneFor = (status: string) =>
    status.toLowerCase().includes('claim') || status.toLowerCase().includes('due')
      ? 'amber'
      : status.toLowerCase().includes('rent') || status.toLowerCase().includes('operation')
        ? 'blue'
        : 'green';

  return (
    <>
      <PageHeader
        eyebrow="METRO DO PORTO · FLEET ENGINEERING"
        title="My assets"
        subtitle="Manage registered compressor units (APU-TRN-01..04) and pneumatic subsystem components."
        action={
          <button
            type="button"
            className="btn primary"
            onClick={() => setAddAssetModalOpen(true, 'Metro do Porto — Fleet Engineering')}
          >
            ＋ Add asset
          </button>
        }
      />

      <SectionCard title="Asset register">
        <DataTable
          headers={['Asset ID', 'Tenant', 'Type', 'Components', 'Status']}
          loading={loading}
          rows={assets.map((a) => [
            <b key={`${a.asset_id}-id`}>{a.asset_id}</b>,
            a.tenant,
            a.type,
            a.components.join(', '),
            <StatusTag key={a.asset_id} label={a.status} tone={toneFor(a.status)} />,
          ])}
        />
      </SectionCard>
    </>
  );
};
