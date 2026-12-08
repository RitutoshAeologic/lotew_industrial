import React, { useCallback, useEffect, useState } from 'react';
import type { AssetItem, TenantItem, UserItem } from '../../../core/models/workspace';
import { useUiStore } from '../../../core/store/useUiStore';
import { Callout } from '../../../shared/components/Callout';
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

  const [isModalOpen, setModalOpen] = useState(false);
  const [name, setName] = useState('');
  const [industry, setIndustry] = useState('Equipment rental');
  const [access, setAccess] = useState('Active');
  const [nameError, setNameError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const load = useCallback(() => {
    void Promise.all([
      adminRepository.getTenants(),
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
      });
  }, [showToast]);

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
    lvl === 'Active' || lvl === 'ACTIVE' ? 'green' : lvl === 'Read-only' ? 'blue' : 'amber';

  return (
    <>
      <PageHeader
        eyebrow="PLATFORM ADMIN"
        title="Tenant directory"
        subtitle="Create and supervise isolated customer workspaces."
        action={
          <button type="button" className="btn primary" onClick={openModal}>
            ＋ Create tenant
          </button>
        }
      />

      <SectionCard title="All tenants">
        <DataTable
          headers={['Tenant', 'Tenant ID', 'Industry', 'Users', 'Assets', 'Access']}
          rows={tenants.map((t) => [
            <b key={`${t.id}-n`}>{t.name}</b>,
            <span key={`${t.id}-id`} className="hash-cell">
              {t.id}
            </span>,
            t.industry,
            users.filter((u) => u.scope === t.name || u.scope === t.id).length,
            t.industry === 'Insurance'
              ? '—'
              : assets.filter((a) => a.tenant === t.name || a.tenant === t.id).length,
            <StatusTag key={t.id} label={t.access} tone={accessTone(t.access)} />,
          ])}
        />
      </SectionCard>

      <Callout>
        Each tenant has its own isolated users, assets, evidence and records. Cross-tenant data
        cannot enter an authority evaluation (enforced in backend causal isolation).
      </Callout>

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
              <option value="Equipment rental">Equipment rental</option>
              <option value="Fleet operator">Fleet operator</option>
              <option value="Insurance">Insurance</option>
              <option value="Dataset sandbox">Dataset sandbox</option>
              <option value="Manufacturing hydraulics">Manufacturing hydraulics</option>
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
              <option value="Sandbox">Sandbox</option>
            </select>
          </div>
        </div>
      </ModalDialog>
    </>
  );
};
