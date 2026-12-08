import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import type { AdminOverviewResponse, AssetItem, TenantItem } from '../../../core/models/workspace';
import { useUiStore } from '../../../core/store/useUiStore';
import { Callout } from '../../../shared/components/Callout';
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

  useEffect(() => {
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
      });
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
        />
        <StatCard
          label="Registered assets"
          value={overview?.assets_count ?? assets.length}
          subtext="Live asset registry"
        />
        <StatCard
          label="Decision records"
          value={overview?.sealed_records_count ?? 0}
          subtext="Sealed in ledger"
        />
        <StatCard
          label="Evidence streams"
          value={
            overview?.evidence_streams_count !== undefined
              ? overview.evidence_streams_count.toLocaleString()
              : '—'
          }
          subtext={overview?.supabase_connected ? 'Supabase persisted' : storageMode}
        />
      </div>

      <div className="grid">
        <div>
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
              headers={['Tenant', 'Industry', 'Assets', 'Status']}
              rows={tenants.map((t) => [
                t.name,
                t.industry,
                t.industry === 'Insurance'
                  ? '—'
                  : assets.filter((a) => a.tenant === t.name || a.tenant === t.id).length,
                <StatusTag key={t.id} label={t.access} tone={tenantAccessTone(t.access)} />,
              ])}
            />
          </SectionCard>

          <SectionCard title="Platform transparency & scope">
            <DataTable
              headers={['Area', 'Status']}
              rows={[
                [
                  'Users, roles, assets, tenants, claims',
                  <StatusTag
                    key="1"
                    label={
                      overview?.supabase_connected
                        ? 'Supabase PostgreSQL synced'
                        : `Workspace (${storageMode})`
                    }
                    tone={overview?.supabase_connected ? 'green' : 'amber'}
                  />,
                ],
                [
                  'Sensor readings and waveform',
                  <StatusTag key="2" label={overview?.active_dataset || 'MetroPT-3 APU telemetry'} tone="blue" />,
                ],
                [
                  'Verdicts (ACT / WAIT / GET MORE EVIDENCE)',
                  <StatusTag key="3" label="Evaluated per ActionStandard" tone="green" />,
                ],
                [
                  'Decision records, hash chain, verification',
                  <StatusTag key="4" label="SHA-256 RFC 8785 computed" tone="blue" />,
                ],
                [
                  'Machine control',
                  <StatusTag key="5" label="None, and none requested" tone="" />,
                ],
              ]}
            />
          </SectionCard>
        </div>

        <div>
          <SectionCard title="Platform controls">
            <div className="row">
              <b>Per-role data views</b>
              <StatusTag label="Enforced by RoleGuard" tone="blue" />
            </div>
            <div className="row">
              <b>Append-only evidence</b>
              <StatusTag label="Enabled" tone="green" />
            </div>
            <div className="row">
              <b>Record corrections</b>
              <StatusTag label="Linked follow-up events" tone="blue" />
            </div>
            <div className="row">
              <b>Hash chain</b>
              <StatusTag label="SHA-256 canonical JSON" tone="green" />
            </div>
          </SectionCard>

          <SectionCard title="Record integrity">
            <Callout>
              Issued evaluations are never edited. Later facts (decision, execution, outcome) are
              added as new linked entries. A matching hash shows a record is unchanged. It does not
              prove the evidence is true, the source is authentic, or any party is responsible.
            </Callout>
          </SectionCard>
        </div>
      </div>
    </>
  );
};
