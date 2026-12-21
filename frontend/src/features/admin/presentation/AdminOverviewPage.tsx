import React, { useCallback, useEffect, useState } from 'react';
import type { AdminOverviewResponse, AssetItem, TenantItem, UserItem } from '../../../core/models/workspace';
import { useUiStore } from '../../../core/store/useUiStore';
import { CreateTenantModal } from '../../../shared/components/CreateTenantModal';
import { DataTable } from '../../../shared/components/DataTable';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { SelectField } from '../../../shared/components/SelectField';
import { StatCard } from '../../../shared/components/StatCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { adminRepository } from '../data/adminRepository';

export const AdminOverviewPage: React.FC = () => {
  const showToast = useUiStore((s) => s.showToast);
  const registryVersion = useUiStore((s) => s.registryVersion);

  const [overview, setOverview] = useState<AdminOverviewResponse | null>(null);
  const [tenants, setTenants] = useState<TenantItem[]>([]);
  const [assets, setAssets] = useState<AssetItem[]>([]);
  const [users, setUsers] = useState<UserItem[]>([]);
  const [selectedTenantId, setSelectedTenantId] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<'ALL' | 'Active' | 'Read-only'>('ALL');
  const [isCreateModalOpen, setCreateModalOpen] = useState(false);
  const [storageMode, setStorageMode] = useState<string>('Checking...');
  const [loading, setLoading] = useState<boolean>(true);

  const load = useCallback(() => {
    setLoading(true);
    void Promise.all([
      adminRepository.getOverview(),
      adminRepository.getTenants({ customerOnly: true }),
      adminRepository.getAssets(),
      adminRepository.getUsers(),
      adminRepository.getHealth(),
    ])
      .then(([ov, ts, as, us, health]) => {
        setOverview(ov);
        setTenants(ts);
        setAssets(as);
        setUsers(us);
        setStorageMode(health.storage_mode);
      })
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to load platform overview.', 'alert');
      })
      .finally(() => setLoading(false));
  }, [showToast]);

  useEffect(() => {
    load();
  }, [load, registryVersion]);

  const tenantAccessTone = (access: string) =>
    access === 'Active' || access === 'ACTIVE'
      ? 'green'
      : access === 'Read-only' || access === 'READ_ONLY'
        ? 'blue'
        : 'amber';

  const filteredTenants = tenants.filter((t) => {
    if (statusFilter === 'ALL') return true;
    const acc = String(t.access || '').toUpperCase();
    if (statusFilter === 'Active') return acc === 'ACTIVE';
    return acc === 'READ-ONLY' || acc === 'READ_ONLY';
  });

  const effectiveSelectedId =
    selectedTenantId && filteredTenants.some((t) => t.id === selectedTenantId)
      ? selectedTenantId
      : filteredTenants[0]?.id || null;
  const selectedTenant =
    filteredTenants.find((t) => t.id === effectiveSelectedId) || filteredTenants[0] || null;

  return (
    <>
      <PageHeader
        eyebrow="PLATFORM ADMIN"
        title="Platform overview"
        subtitle="Supervise tenants, datasets, assets, standards and platform configuration."
      />

      <div className="stats">
        <StatCard
          label="Registered tenants"
          value={overview?.tenants_count ?? tenants.length}
          subtext="Isolated workspaces"
          loading={loading}
        />
        <StatCard
          label="Registered assets"
          value={overview?.assets_count ?? assets.length}
          subtext="Live asset registry"
          loading={loading}
        />
        <StatCard
          label="Decision records"
          value={overview?.sealed_records_count ?? 0}
          subtext="Sealed in ledger"
          loading={loading}
        />
        <StatCard
          label="Evidence streams"
          value={
            overview?.evidence_streams_count !== undefined
              ? overview.evidence_streams_count.toLocaleString()
              : '—'
          }
          subtext={overview?.supabase_connected ? 'Supabase persisted' : storageMode}
          loading={loading}
        />
      </div>

      <div className="overview-split">
        <SectionCard
          title="Tenant activity"
          extra={
            <button
              type="button"
              className="btn sm primary"
              onClick={() => setCreateModalOpen(true)}
            >
              ＋ Create tenant
            </button>
          }
        >
          <div className="tbl-wrap">
            <table className="tbl entity-list-tbl">
              <thead>
                <tr>
                  <th>Tenant</th>
                  <th>Domain</th>
                  <th>Assets</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {loading ? (
                  [0, 1].map((i) => (
                    <tr key={`ta-sk-${i}`}>
                      {[0, 1, 2, 3].map((c) => (
                        <td key={c}>
                          <span className="shimmer-bar shimmer-cell" />
                        </td>
                      ))}
                    </tr>
                  ))
                ) : filteredTenants.length === 0 ? (
                  <tr>
                    <td colSpan={4} className="small muted" style={{ padding: '18px 12px', textAlign: 'center' }}>
                      No customer fleet tenants match the selected status.
                    </td>
                  </tr>
                ) : (
                  filteredTenants.map((t) => {
                    const isSelected = t.id === effectiveSelectedId;
                    const assetCount =
                      t.industry.toLowerCase().includes('insurance') || t.id.startsWith('INS-')
                        ? '—'
                        : assets.filter((a) => a.tenant === t.name || a.tenant_id === t.id).length;
                    return (
                      <tr
                        key={t.id}
                        className={isSelected ? 'entity-row-selected' : 'entity-row-dimmed'}
                        aria-selected={isSelected}
                        onClick={() => setSelectedTenantId(t.id)}
                      >
                        <td>{t.name}</td>
                        <td>{t.industry}</td>
                        <td>{assetCount}</td>
                        <td>
                          <StatusTag label={t.access} tone={tenantAccessTone(t.access)} />
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </SectionCard>

        <SectionCard
          title={`Customer Fleet Tenants (${filteredTenants.length})`}
          extra={
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 12 }}>
              <span className="muted">Status</span>
              <SelectField
                id="overviewTenantStatusFilter"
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
          }
        >
          {loading || selectedTenant ? (
            <DataTable
              headers={['Tenant', 'Tenant ID', 'Industry', 'Users', 'Assets', 'Access']}
              loading={loading}
              skeletonRows={2}
              rows={
                selectedTenant
                  ? [
                      [
                        <b key={`${selectedTenant.id}-name`}>{selectedTenant.name}</b>,
                        <span key={`${selectedTenant.id}-id`} className="mono small">
                          {selectedTenant.id}
                        </span>,
                        selectedTenant.industry,
                        users.filter((u) => u.tenant_id === selectedTenant.id).length,
                        assets.filter(
                          (a) => a.tenant_id === selectedTenant.id || a.tenant === selectedTenant.name
                        ).length,
                        <StatusTag
                          key={selectedTenant.id}
                          label={selectedTenant.access}
                          tone={tenantAccessTone(selectedTenant.access)}
                        />,
                      ],
                    ]
                  : []
              }
            />
          ) : (
            <div className="small muted" style={{ padding: '18px 12px', textAlign: 'center' }}>
              No tenants match the selected status filter.
            </div>
          )}
        </SectionCard>
      </div>

      <CreateTenantModal
        isOpen={isCreateModalOpen}
        onClose={() => setCreateModalOpen(false)}
        onCreated={load}
      />
    </>
  );
};
