import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import type { AdminOverviewResponse, AssetItem, TenantItem } from '../../../core/models/workspace';
import { useUiStore } from '../../../core/store/useUiStore';
import { DataTable } from '../../../shared/components/DataTable';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatCard } from '../../../shared/components/StatCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { adminRepository } from '../data/adminRepository';

export const AdminOverviewPage: React.FC = () => {
  const navigate = useNavigate();
  const showToast = useUiStore((s) => s.showToast);
  const registryVersion = useUiStore((s) => s.registryVersion);

  const [overview, setOverview] = useState<AdminOverviewResponse | null>(null);
  const [tenants, setTenants] = useState<TenantItem[]>([]);
  const [assets, setAssets] = useState<AssetItem[]>([]);
  const [storageMode, setStorageMode] = useState<string>('Checking...');
  const [loading, setLoading] = useState<boolean>(true);

  useEffect(() => {
    setLoading(true);
    void Promise.all([
      adminRepository.getOverview(),
      adminRepository.getTenants(),
      adminRepository.getAssets(),
      adminRepository.getHealth(),
    ])
      .then(([ov, ts, as, health]) => {
        setOverview(ov);
        setTenants(ts);
        setAssets(as);
        setStorageMode(health.storage_mode);
      })
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to load platform overview.', 'alert');
      })
      .finally(() => setLoading(false));
  }, [registryVersion, showToast]);

  const tenantAccessTone = (access: string) =>
    access === 'Active' ? 'green' : access === 'Read-only' ? 'blue' : 'amber';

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

      <SectionCard
        title="Tenant activity"
        extra={
          <button
            type="button"
            className="btn"
            onClick={() => navigate('/admin/tenants')}
          >
            View tenants
          </button>
        }
      >
        <DataTable
          headers={['Tenant', 'Domain', 'Assets', 'Status']}
          loading={loading}
          skeletonRows={3}
          rows={tenants.map((t) => [
            t.name,
            t.industry,
            t.industry.toLowerCase().includes('insurance') || t.id.startsWith('INS-')
              ? '—'
              : assets.filter((a) => a.tenant === t.name || a.tenant_id === t.id).length,
            <StatusTag key={t.id} label={t.access} tone={tenantAccessTone(t.access)} />,
          ])}
        />
      </SectionCard>
    </>
  );
};
