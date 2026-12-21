import React, { useCallback, useEffect, useState } from 'react';
import type { AssetItem, TenantItem, UserItem } from '../../../core/models/workspace';
import { useUiStore } from '../../../core/store/useUiStore';
import { CreateTenantModal } from '../../../shared/components/CreateTenantModal';
import { DataTable } from '../../../shared/components/DataTable';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { SelectField } from '../../../shared/components/SelectField';
import { StatusTag } from '../../../shared/components/StatusTag';
import { adminRepository } from '../data/adminRepository';

export const TenantDirectoryPage: React.FC = () => {
  const showToast = useUiStore((s) => s.showToast);
  const registryVersion = useUiStore((s) => s.registryVersion);

  const [tenants, setTenants] = useState<TenantItem[]>([]);
  const [assets, setAssets] = useState<AssetItem[]>([]);
  const [users, setUsers] = useState<UserItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState<'ALL' | 'Active' | 'Read-only'>('ALL');
  const [isModalOpen, setModalOpen] = useState(false);

  const load = useCallback(() => {
    setLoading(true);
    void Promise.all([
      adminRepository.getTenants({ customerOnly: true }),
      adminRepository.getAssets(),
      adminRepository.getUsers(),
    ])
      .then(([ts, as, us]) => {
        setTenants(ts);
        setAssets(as);
        setUsers(us);
      })
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to load tenants.', 'alert');
      })
      .finally(() => setLoading(false));
  }, [showToast]);

  useEffect(() => {
    load();
  }, [load, registryVersion]);

  const accessTone = (lvl: string) =>
    lvl === 'Active' || lvl === 'ACTIVE' ? 'green' : lvl === 'Read-only' || lvl === 'READ_ONLY' ? 'blue' : 'amber';

  const filteredTenants = tenants.filter((t) => {
    if (statusFilter === 'ALL') return true;
    const acc = String(t.access || '').toUpperCase();
    if (statusFilter === 'Active') return acc === 'ACTIVE';
    return acc === 'READ-ONLY' || acc === 'READ_ONLY';
  });

  return (
    <>
      <PageHeader
        eyebrow="PLATFORM ADMIN"
        title="Tenant directory"
        subtitle="Create and supervise isolated customer fleet workspaces. User and insurer accounts are managed under User management."
        action={
          <button type="button" className="btn primary" onClick={() => setModalOpen(true)}>
            ＋ Create tenant
          </button>
        }
      />

      <SectionCard
        title={`Customer Fleet Tenants (${filteredTenants.length})`}
        extra={
          <div style={{ display: 'flex', gap: '12px', alignItems: 'center', flexWrap: 'wrap' }}>
            <label
              htmlFor="tenantStatusFilter"
              style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '12px', fontWeight: 500 }}
            >
              <span>Status</span>
              <SelectField
                id="tenantStatusFilter"
                style={{ width: 'auto', minWidth: '125px', padding: '5px 10px', fontSize: '12px' }}
                value={statusFilter}
                options={[
                  { value: 'ALL', label: 'All statuses' },
                  { value: 'Active', label: 'Active' },
                  { value: 'Read-only', label: 'Read-only' },
                ]}
                onChange={(val) => setStatusFilter(val as 'ALL' | 'Active' | 'Read-only')}
              />
            </label>
          </div>
        }
      >
        <DataTable
          headers={['Tenant', 'Tenant ID', 'Industry', 'Users', 'Assets', 'Access']}
          loading={loading}
          skeletonRows={3}
          rows={filteredTenants.map((t) => [
            <b key={`${t.id}-n`}>{t.name}</b>,
            <span key={`${t.id}-id`} className="hash-cell">
              {t.id}
            </span>,
            t.industry,
            users.filter(
              (u) =>
                (u.tenant_id === t.id || u.scope === t.id || u.scope === t.name) &&
                u.role !== 'admin' &&
                u.role !== 'insurer' &&
                u.role !== 'inspector'
            ).length,
            assets.filter((a) => a.tenant_id === t.id || a.tenant === t.name || a.tenant === t.id).length,
            <StatusTag key={t.id} label={t.access} tone={accessTone(t.access)} />,
          ])}
        />
      </SectionCard>

      <CreateTenantModal
        isOpen={isModalOpen}
        onClose={() => setModalOpen(false)}
        onCreated={load}
      />
    </>
  );
};
