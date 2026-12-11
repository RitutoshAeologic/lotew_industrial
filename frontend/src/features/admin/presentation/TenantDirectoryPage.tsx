import React, { useCallback, useEffect, useState } from 'react';
import type { AssetItem, TenantItem, UserItem } from '../../../core/models/workspace';
import { useUiStore } from '../../../core/store/useUiStore';
import { DataTable } from '../../../shared/components/DataTable';
import { ModalDialog } from '../../../shared/components/ModalDialog';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { adminRepository } from '../data/adminRepository';

export const TenantDirectoryPage: React.FC = () => {
  const showToast = useUiStore((s) => s.showToast);
  const registryVersion = useUiStore((s) => s.registryVersion);
  const bumpRegistryVersion = useUiStore((s) => s.bumpRegistryVersion);

  const [tenants, setTenants] = useState<TenantItem[]>([]);
  const [assets, setAssets] = useState<AssetItem[]>([]);
  const [users, setUsers] = useState<UserItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState<'ALL' | 'Active' | 'Read-only'>('ALL');
  const [includeStandby, setIncludeStandby] = useState(false);

  const [isModalOpen, setModalOpen] = useState(false);
  const [name, setName] = useState('');
  const [industry, setIndustry] = useState('Equipment rental');
  const [access, setAccess] = useState('Active');
  const [nameError, setNameError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const load = useCallback(() => {
    setLoading(true);
    void Promise.all([
      adminRepository.getTenants({ customerOnly: true, includeDeferred: includeStandby }),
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
  }, [includeStandby, showToast]);

  useEffect(() => {
    load();
  }, [load, registryVersion]);

  const openModal = () => {
    setName('');
    setIndustry('Equipment rental');
    setAccess('Active');
    setNameError(null);
    setModalOpen(true);
  };

  const handleSubmit = async () => {
    if (!name.trim()) {
      setNameError('Organisation name is required.');
      showToast('Please enter a tenant organisation name.', 'warning');
      return;
    }
    setSubmitting(true);
    try {
      const created = await adminRepository.createTenant({
        name: name.trim(),
        industry,
        access,
      });
      setModalOpen(false);
      bumpRegistryVersion();
      showToast(`Tenant "${created.name}" created and synced.`, 'success');
      load();
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Unable to create tenant.', 'alert');
    } finally {
      setSubmitting(false);
    }
  };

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
        subtitle="Create and supervise isolated customer fleet workspaces. Insurer organizations are managed under User & Insurer management."
        action={
          <button type="button" className="btn primary" onClick={openModal}>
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
              <select
                id="tenantStatusFilter"
                className="modal-select"
                style={{ width: 'auto', minWidth: '120px', padding: '5px 10px', fontSize: '12px' }}
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value as 'ALL' | 'Active' | 'Read-only')}
              >
                <option value="ALL">All statuses</option>
                <option value="Active">Active</option>
                <option value="Read-only">Read-only</option>
              </select>
            </label>
            <label
              htmlFor="includeStandbyToggle"
              style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '12px', cursor: 'pointer' }}
            >
              <input
                id="includeStandbyToggle"
                type="checkbox"
                checked={includeStandby}
                onChange={(e) => setIncludeStandby(e.target.checked)}
              />
              <span>Show standby dataset workspaces</span>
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
                u.role !== 'insurer'
            ).length,
            assets.filter((a) => a.tenant_id === t.id || a.tenant === t.name || a.tenant === t.id).length,
            <StatusTag key={t.id} label={t.access} tone={accessTone(t.access)} />,
          ])}
        />
      </SectionCard>

      <ModalDialog
        isOpen={isModalOpen}
        title="Create Tenant Workspace"
        subtitle="Register an isolated customer organisation in Supabase."
        onClose={() => !submitting && setModalOpen(false)}
        footer={
          <>
            <button
              type="button"
              className="btn"
              onClick={() => setModalOpen(false)}
              disabled={submitting}
            >
              Cancel
            </button>
            <button
              type="button"
              className="btn primary"
              onClick={() => void handleSubmit()}
              disabled={submitting}
            >
              {submitting ? 'Creating...' : 'Create tenant'}
            </button>
          </>
        }
      >
        <div className="modal-grid">
          <div>
            <label className="plabel" htmlFor="tenantNameInput">
              Organisation Name *
            </label>
            <input
              id="tenantNameInput"
              type="text"
              className="modal-input"
              placeholder="e.g. Northwind Heavy Rentals"
              value={name}
              onChange={(e) => {
                setName(e.target.value);
                if (nameError) setNameError(null);
              }}
            />
            {nameError ? <div className="form-error">{nameError}</div> : null}
          </div>

          <div>
            <label className="plabel" htmlFor="tenantIndustrySelect">
              Industry / Workspace Type
            </label>
            <select
              id="tenantIndustrySelect"
              className="modal-select"
              value={industry}
              onChange={(e) => setIndustry(e.target.value)}
            >
              <option value="Rail Pneumatic Fleet">Rail Pneumatic Fleet</option>
              <option value="Equipment rental">Equipment rental</option>
              <option value="Fleet operator">Fleet operator</option>
              <option value="Industrial Manufacturing">Industrial Manufacturing</option>
            </select>
          </div>

          <div>
            <label className="plabel" htmlFor="tenantAccessSelect">
              Access Mode
            </label>
            <select
              id="tenantAccessSelect"
              className="modal-select"
              value={access}
              onChange={(e) => setAccess(e.target.value)}
            >
              <option value="Active">Active</option>
              <option value="Read-only">Read-only</option>
            </select>
          </div>

          <div style={{ fontSize: '12px', color: 'var(--text-muted, #64748b)' }}>
            To onboard an insurance reviewer organisation, use <b>User management → ＋ Add insurer org</b>.
          </div>
        </div>
      </ModalDialog>
    </>
  );
};
