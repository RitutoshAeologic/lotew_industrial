import React, { useEffect, useState } from 'react';
import type { AssetItem } from '../../../core/models/workspace';
import { useOperatorStore } from '../../../core/store/useOperatorStore';
import { useUiStore } from '../../../core/store/useUiStore';
import { Callout } from '../../../shared/components/Callout';
import { DataTable } from '../../../shared/components/DataTable';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { adminRepository } from '../../admin/data/adminRepository';

export const OperatorAssetsPage: React.FC = () => {
  const opState = useOperatorStore((s) => s.opState);
  const showToast = useUiStore((s) => s.showToast);
  const setAddAssetModalOpen = useUiStore((s) => s.setAddAssetModalOpen);
  const registryVersion = useUiStore((s) => s.registryVersion);

  const [assets, setAssets] = useState<AssetItem[]>([]);

  useEffect(() => {
    void adminRepository
      .getAssets()
      .then(setAssets)
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to load operator assets.', 'alert');
      });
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

  return (
    <>
      <PageHeader
        eyebrow="METRO OPERATIONS CONTROL"
        title="Assets & components"
        subtitle="View assigned rail compressor units, operating context, and subsystem telemetry."
        action={
          <button
            type="button"
            className="btn primary"
            onClick={() => setAddAssetModalOpen(true, 'Metro Operations Control')}
          >
            ＋ Add asset
          </button>
        }
      />

      <SectionCard title="Assigned & registered assets">
        <DataTable
          headers={['Asset ID', 'Tenant', 'Type', 'Component(s) monitored', 'Current status']}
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
          ])}
        />
      </SectionCard>

      <Callout>
        Asset and sensor changes are tenant-scoped and audited. Corrections are linked amendments,
        not silent edits.
      </Callout>
    </>
  );
};
