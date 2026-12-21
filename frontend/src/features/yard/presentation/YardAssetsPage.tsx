import React, { useCallback, useEffect, useState } from 'react';
import type { AssetItem, UserItem } from '../../../core/models/workspace';
import { useUiStore } from '../../../core/store/useUiStore';
import { AssignOperatorsModal } from '../../../shared/components/AssignOperatorsModal';
import { DataTable } from '../../../shared/components/DataTable';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { adminRepository } from '../../admin/data/adminRepository';
import { yardRepository } from '../data/yardRepository';

export const YardAssetsPage: React.FC = () => {
  const showToast = useUiStore((s) => s.showToast);
  const registryVersion = useUiStore((s) => s.registryVersion);

  const [assets, setAssets] = useState<AssetItem[]>([]);
  const [operators, setOperators] = useState<UserItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [assignTarget, setAssignTarget] = useState<AssetItem | null>(null);

  const load = useCallback(() => {
    setLoading(true);
    void Promise.all([yardRepository.getYardAssets(), adminRepository.getUsers()])
      .then(([assetList, userList]) => {
        setAssets(assetList);
        setOperators(
          userList.filter(
            (u) =>
              u.role.toLowerCase() === 'operator' &&
              u.status.toUpperCase() === 'ACTIVE'
          )
        );
      })
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to load yard assets.', 'alert');
      })
      .finally(() => setLoading(false));
  }, [showToast]);

  useEffect(() => {
    load();
  }, [load, registryVersion]);

  const toneFor = (status: string) =>
    status.toLowerCase().includes('claim') || status.toLowerCase().includes('due')
      ? 'amber'
      : status.toLowerCase().includes('rent') || status.toLowerCase().includes('operation')
        ? 'blue'
        : 'green';

  return (
    <>
      <PageHeader
        eyebrow="FLEET ENGINEERING · ASSET ASSIGNMENTS"
        title="My assets"
        subtitle="View tenant compressor assets and assign them to Fleet Operators within your tenant."
      />

      <SectionCard title="Asset register & operator assignments">
        <DataTable
          headers={['Asset ID', 'Tenant', 'Type', 'Components', 'Assigned Operators', 'Status', 'Actions']}
          loading={loading}
          rows={assets.map((a) => {
            const assigned = a.assigned_operators || [];
            return [
              <b key={`${a.asset_id}-id`}>{a.asset_id}</b>,
              a.tenant,
              a.type,
              a.components.join(', '),
              assigned.length > 0 ? (
                <span key={`${a.asset_id}-ops`} className="small mono">
                  {assigned.join(', ')}
                </span>
              ) : (
                <span key={`${a.asset_id}-ops`} className="small muted">
                  Unassigned
                </span>
              ),
              <StatusTag key={a.asset_id} label={a.status} tone={toneFor(a.status)} />,
              <button
                key={`${a.asset_id}-btn`}
                type="button"
                className="btn sm"
                onClick={() => setAssignTarget(a)}
              >
                Assign operators
              </button>,
            ];
          })}
        />
      </SectionCard>

      <AssignOperatorsModal
        targetAsset={assignTarget}
        operators={operators}
        onClose={() => setAssignTarget(null)}
        onSaved={load}
      />
    </>
  );
};
