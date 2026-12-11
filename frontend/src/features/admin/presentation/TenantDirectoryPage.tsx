import React, { useCallback, useEffect, useState } from 'react';
import type { InviteCreateResponse } from '../../../core/models/authority';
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
  const [managerName, setManagerName] = useState('');
  const [managerEmail, setManagerEmail] = useState('');
  const [formError, setFormError] = useState<string | null>(null);
  const [createdTenantName, setCreatedTenantName] = useState<string | null>(null);
  const [managerInviteResult, setManagerInviteResult] = useState<InviteCreateResponse | null>(null);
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
    setManagerName('');
    setManagerEmail('');
    setFormError(null);
    setCreatedTenantName(null);
    setManagerInviteResult(null);
    setModalOpen(true);
  };

  const handleSubmit = async () => {
    if (!name.trim()) {
      setFormError('Organization name is required.');
      showToast('Please enter a tenant organization name.', 'warning');
      return;
    }
    if (!managerName.trim()) {
      setFormError('Tenant Manager Name is required.');
      showToast('Please enter the Rental Yard Manager name.', 'warning');
      return;
    }
    if (!managerEmail.trim() || !managerEmail.includes('@')) {
      setFormError('Please enter a valid Tenant Manager email address.');
      showToast('Please enter a valid Tenant Manager email address.', 'warning');
      return;
    }
    setSubmitting(true);
    setFormError(null);
    try {
      const created = await adminRepository.createTenant({
        name: name.trim(),
        industry,
        access: 'Active',
        manager_name: managerName.trim(),
        manager_email: managerEmail.trim(),
      });
      bumpRegistryVersion();
      if (created.manager_invite) {
        setCreatedTenantName(created.name);
        setManagerInviteResult(created.manager_invite);
        showToast(
          created.manager_invite.delivery_status === 'SENT'
            ? `Tenant "${created.name}" created and invite sent to ${created.manager_invite.email}.`
            : `Tenant "${created.name}" created and invite link prepared for ${created.manager_invite.email}.`,
          'success'
        );
      } else {
        setModalOpen(false);
        showToast(`Tenant "${created.name}" created and synced.`, 'success');
      }
      load();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to create tenant.';
      setFormError(msg);
      showToast(msg, 'alert');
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
                u.role !== 'insurer' &&
                u.role !== 'inspector'
            ).length,
            assets.filter((a) => a.tenant_id === t.id || a.tenant === t.name || a.tenant === t.id).length,
            <StatusTag key={t.id} label={t.access} tone={accessTone(t.access)} />,
          ])}
        />
      </SectionCard>

      <ModalDialog
        isOpen={isModalOpen}
        title="Create Tenant Workspace"
        subtitle="Create a customer organization and invite its Rental Yard / Fleet Manager."
        onClose={() => !submitting && setModalOpen(false)}
        footer={
          managerInviteResult ? (
            <button type="button" className="btn primary" onClick={() => setModalOpen(false)}>
              Done
            </button>
          ) : (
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
                {submitting ? 'Creating...' : 'Create tenant & invite manager'}
              </button>
            </>
          )
        }
      >
        {managerInviteResult ? (
          <div style={{ display: 'grid', gap: 12 }}>
            <div className="auth-alert ok">
              Workspace <b>{createdTenantName}</b> created and Rental Yard Manager invite dispatched to{' '}
              <b>{managerInviteResult.email}</b> · SMTP Status: <b>{managerInviteResult.delivery_status}</b>
            </div>
            <div className="field">
              <label htmlFor="tenantMgrInviteUrl">Direct Invitation Link (valid 72h)</label>
              <div style={{ display: 'flex', gap: 8 }}>
                <input
                  id="tenantMgrInviteUrl"
                  readOnly
                  value={managerInviteResult.invite_url}
                  className="modal-input"
                />
                <button
                  type="button"
                  className="btn sm"
                  onClick={() => {
                    void navigator.clipboard?.writeText(managerInviteResult.invite_url);
                    showToast('Invite link copied to clipboard.', 'success');
                  }}
                >
                  Copy
                </button>
              </div>
            </div>
            <details>
              <summary className="small muted" style={{ cursor: 'pointer', marginBottom: 6 }}>
                Preview formatted invite email ({managerInviteResult.email_subject})
              </summary>
              <iframe
                title="Tenant Manager Invite Email Preview"
                srcDoc={managerInviteResult.email_preview_html}
                style={{ width: '100%', height: 240, border: '1px solid var(--line)', borderRadius: 8, background: '#fff' }}
              />
            </details>
          </div>
        ) : (
          <div className="modal-grid">
            <div>
              <label className="plabel" htmlFor="tenantNameInput">
                Organization Name *
              </label>
              <input
                id="tenantNameInput"
                type="text"
                className="modal-input"
                placeholder="e.g. Northwind Heavy Rentals"
                value={name}
                onChange={(e) => {
                  setName(e.target.value);
                  if (formError) setFormError(null);
                }}
              />
            </div>

            <div>
              <label className="plabel" htmlFor="tenantIndustrySelect">
                Organization or Industrial Type *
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
              <label className="plabel" htmlFor="tenantManagerNameInput">
                Tenant Manager Name *
              </label>
              <input
                id="tenantManagerNameInput"
                type="text"
                className="modal-input"
                placeholder="e.g. Carlos Mendes"
                value={managerName}
                onChange={(e) => {
                  setManagerName(e.target.value);
                  if (formError) setFormError(null);
                }}
              />
            </div>

            <div>
              <label className="plabel" htmlFor="tenantManagerEmailInput">
                Tenant Manager Email *
              </label>
              <input
                id="tenantManagerEmailInput"
                type="email"
                className="modal-input"
                placeholder="manager@company.com"
                value={managerEmail}
                onChange={(e) => {
                  setManagerEmail(e.target.value);
                  if (formError) setFormError(null);
                }}
              />
            </div>

            {formError ? <div className="form-error">{formError}</div> : null}

            <div style={{ fontSize: '12px', color: 'var(--text-muted, #64748b)' }}>
              An invitation will be sent as <b>Rental Yard / Fleet Manager</b> so they can add assets,
              machines, components, and invite operators for this workspace.
            </div>
          </div>
        )}
      </ModalDialog>
    </>
  );
};
