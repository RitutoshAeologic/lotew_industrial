import React, { useCallback, useEffect, useState } from 'react';
import { DEMO_IDENTITIES } from '../../../core/constants/appConstants';
import type { InsurerOrg, InviteCreateResponse, RoleId } from '../../../core/models/authority';
import type { TenantItem, UserItem } from '../../../core/models/workspace';
import { apiClient } from '../../../core/network/apiClient';
import { API_ENDPOINTS } from '../../../core/network/apiEndpoints';
import { getErrorMessage } from '../../../core/network/networkException';
import { useAuthStore } from '../../../core/store/useAuthStore';
import { useUiStore } from '../../../core/store/useUiStore';
import { DataTable } from '../../../shared/components/DataTable';
import { ModalDialog } from '../../../shared/components/ModalDialog';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { adminRepository } from '../data/adminRepository';

type UserTab = 'tenant' | 'insurer' | 'platform';

const TENANT_ROLE_OPTIONS: Array<{ value: RoleId; label: string }> = [
  { value: 'yard', label: 'Fleet Manager / Asset Owner (yard)' },
  { value: 'operator', label: 'Control Room Operator (operator)' },
  { value: 'inspector', label: 'Fleet Inspector / Independent QA (inspector)' },
];

const ALL_ROLE_OPTIONS: Array<{ value: RoleId; label: string }> = [
  ...TENANT_ROLE_OPTIONS,
  { value: 'insurer', label: 'Assigned Insurer Reviewer (insurer)' },
  { value: 'admin', label: 'Lotew Platform Admin (admin)' },
];

export const UserManagementPage: React.FC = () => {
  const currentUser = useAuthStore((s) => s.user);
  const showToast = useUiStore((s) => s.showToast);
  const registryVersion = useUiStore((s) => s.registryVersion);
  const bumpRegistryVersion = useUiStore((s) => s.bumpRegistryVersion);

  const isPlatformAdmin = currentUser?.role === 'admin';
  const [activeTab, setActiveTab] = useState<UserTab>('tenant');

  const [users, setUsers] = useState<UserItem[]>([]);
  const [tenants, setTenants] = useState<TenantItem[]>([]);
  const [insurers, setInsurers] = useState<InsurerOrg[]>([]);

  // Invite modal state (Invite-Only via Gmail SMTP)
  const [inviteOpen, setInviteOpen] = useState(false);
  const [inviteName, setInviteName] = useState('');
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteRole, setInviteRole] = useState<RoleId>('inspector');
  const [inviteTenantId, setInviteTenantId] = useState('metro_porto');
  const [inviteInsurerOrgId, setInviteInsurerOrgId] = useState('INS-METRO-01');
  const [inviteResult, setInviteResult] = useState<InviteCreateResponse | null>(null);
  const [inviteError, setInviteError] = useState<string | null>(null);

  // Add Insurer Org modal state
  const [insModalOpen, setInsModalOpen] = useState(false);
  const [insIdInput, setInsIdInput] = useState('');
  const [insNameInput, setInsNameInput] = useState('');
  const [insIndustryInput, setInsIndustryInput] = useState('Equipment Insurance');

  // Edit / Delete modal state
  const [editUser, setEditUser] = useState<UserItem | null>(null);
  const [editRole, setEditRole] = useState('');
  const [editScope, setEditScope] = useState('');
  const [editStatus, setEditStatus] = useState('ACTIVE');
  const [deleteTarget, setDeleteTarget] = useState<UserItem | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    void Promise.all([
      adminRepository.getUsers(),
      adminRepository.getTenants(),
      apiClient.get<InsurerOrg[]>(API_ENDPOINTS.insurers).then((r) => r.data).catch(() => []),
    ])
      .then(([us, ts, insList]) => {
        setUsers(us);
        setTenants(ts);
        setInsurers(insList);
      })
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to load user directory.', 'alert');
      });
  }, [showToast]);

  useEffect(() => {
    load();
  }, [load, registryVersion]);

  const tenantUsers = users.filter((u) => {
    const scope = u.user_scope || (u.role === 'admin' ? 'PLATFORM_INTERNAL' : 'TENANT_SCOPED');
    return scope !== 'PLATFORM_INTERNAL' && u.role !== 'insurer' && u.role !== 'admin';
  });

  const insurerUsers = users.filter((u) => u.role === 'insurer');
  const platformUsers = users.filter(
    (u) => u.user_scope === 'PLATFORM_INTERNAL' || u.role === 'admin'
  );

  const openInvite = (presetRole?: RoleId) => {
    setInviteName('');
    setInviteEmail('');
    const chosenRole = presetRole || (activeTab === 'insurer' ? 'insurer' : activeTab === 'platform' ? 'admin' : 'inspector');
    setInviteRole(isPlatformAdmin ? chosenRole : 'inspector');
    setInviteTenantId('metro_porto');
    setInviteInsurerOrgId(insurers[0]?.insurer_org_id || 'INS-METRO-01');
    setInviteResult(null);
    setInviteError(null);
    setInviteOpen(true);
  };

  const submitInvite = async () => {
    if (!inviteEmail.trim() || !inviteEmail.includes('@')) {
      setInviteError('Please enter a valid work email address.');
      return;
    }
    setBusy(true);
    setInviteError(null);
    try {
      const insObj = insurers.find((i) => i.insurer_org_id === inviteInsurerOrgId);
      const { data } = await apiClient.post<InviteCreateResponse>(API_ENDPOINTS.authInvites, {
        email: inviteEmail.trim(),
        full_name: inviteName.trim() || inviteEmail.trim().split('@')[0],
        role: inviteRole,
        tenant_id: inviteRole === 'admin' ? 'lotew_platform' : inviteRole === 'insurer' ? inviteInsurerOrgId : inviteTenantId,
        insurer_org_id: inviteRole === 'insurer' ? inviteInsurerOrgId : null,
        insurer_org_name: inviteRole === 'insurer' ? (insObj?.name || inviteInsurerOrgId) : null,
      });
      setInviteResult(data);
      bumpRegistryVersion();
      showToast(
        data.delivery_status === 'SENT'
          ? `Invitation email sent to ${data.email}.`
          : `Invite link created for ${data.email} (SMTP status: ${data.delivery_status}).`,
        'success'
      );
      load();
    } catch (err) {
      setInviteError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const handleAddInsurerOrg = async () => {
    if (!insNameInput.trim()) {
      showToast('Insurer organization name is required.', 'warning');
      return;
    }
    setBusy(true);
    try {
      await apiClient.post(API_ENDPOINTS.insurers, {
        insurer_org_id: insIdInput.trim() || undefined,
        name: insNameInput.trim(),
        industry: insIndustryInput.trim() || 'Equipment Insurance',
        status: 'ACTIVE',
      });
      setInsModalOpen(false);
      setInsIdInput('');
      setInsNameInput('');
      showToast('Insurer organization added.', 'success');
      load();
    } catch (err) {
      showToast(getErrorMessage(err), 'alert');
    } finally {
      setBusy(false);
    }
  };

  const openEdit = (u: UserItem) => {
    setEditUser(u);
    setEditRole(u.role);
    setEditScope(u.scope);
    setEditStatus(u.status || 'ACTIVE');
  };

  const submitEdit = async () => {
    if (!editUser) return;
    setBusy(true);
    try {
      await adminRepository.updateUser(editUser.id, {
        role: editRole.trim(),
        scope: editScope,
        status: editStatus,
      });
      setEditUser(null);
      bumpRegistryVersion();
      showToast(`Updated ${editUser.name} to ${editRole.trim()}.`, 'success');
      load();
    } catch (err) {
      showToast(getErrorMessage(err), 'alert');
    } finally {
      setBusy(false);
    }
  };

  const requestDelete = (u: UserItem) => {
    if (u.email === DEMO_IDENTITIES.PRIMARY_ADMIN_EMAIL) {
      showToast('Cannot delete primary Platform Administrator.', 'alert');
      return;
    }
    setDeleteTarget(u);
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setBusy(true);
    try {
      await adminRepository.deleteUser(deleteTarget.id);
      showToast(`User ${deleteTarget.name} deleted.`, 'success');
      setDeleteTarget(null);
      bumpRegistryVersion();
      load();
    } catch (err) {
      showToast(getErrorMessage(err), 'alert');
    } finally {
      setBusy(false);
    }
  };

  const displayedUsers =
    activeTab === 'tenant'
      ? tenantUsers
      : activeTab === 'insurer'
        ? insurerUsers
        : isPlatformAdmin
          ? platformUsers
          : [];

  const scopeOptions = [
    ...tenants.map((t) => t.id),
    ...insurers.map((i) => i.insurer_org_id),
    'lotew_platform',
  ];

  return (
    <>
      <PageHeader
        eyebrow="INVITE-ONLY ACCESS GOVERNANCE"
        title="User & Insurer management"
        subtitle="Tenant operators & inspectors, insurer organizations, and internal Lotew platform staff remain strictly separated."
        action={
          <div className="actions">
            {isPlatformAdmin ? (
              <button type="button" className="btn" onClick={() => setInsModalOpen(true)}>
                ＋ Add insurer org
              </button>
            ) : null}
            <button type="button" className="btn primary" onClick={() => openInvite()}>
              ＋ Send role invite
            </button>
          </div>
        }
      />

      <div className="tab-strip">
        <button
          type="button"
          className={`tab-btn ${activeTab === 'tenant' ? 'active' : ''}`}
          onClick={() => setActiveTab('tenant')}
        >
          Tenant Users ({tenantUsers.length})
        </button>
        {isPlatformAdmin ? (
          <button
            type="button"
            className={`tab-btn ${activeTab === 'insurer' ? 'active' : ''}`}
            onClick={() => setActiveTab('insurer')}
          >
            Insurer Orgs &amp; Reviewers ({insurerUsers.length})
          </button>
        ) : null}
        {isPlatformAdmin ? (
          <button
            type="button"
            className={`tab-btn ${activeTab === 'platform' ? 'active' : ''}`}
            onClick={() => setActiveTab('platform')}
          >
            Platform Staff ({platformUsers.length})
          </button>
        ) : null}
      </div>

      {activeTab === 'insurer' ? (
        <SectionCard
          title="Onboarded Insurer Organizations"
          extra={
            isPlatformAdmin ? (
              <button type="button" className="btn sm primary" onClick={() => openInvite('insurer')}>
                Invite insurer reviewer
              </button>
            ) : null
          }
        >
          <DataTable
            headers={['Org ID', 'Organization Name', 'Domain', 'Status']}
            rows={insurers.map((ins) => [
              <span key={`${ins.insurer_org_id}-id`} className="mono">
                {ins.insurer_org_id}
              </span>,
              <b key={`${ins.insurer_org_id}-n`}>{ins.name}</b>,
              ins.industry,
              <StatusTag key={`${ins.insurer_org_id}-s`} label={ins.status} tone="green" />,
            ])}
          />
        </SectionCard>
      ) : null}

      <SectionCard
        title={
          activeTab === 'tenant'
            ? 'Tenant Fleet Managers, Operators & Inspectors'
            : activeTab === 'insurer'
              ? 'Assigned Insurer Reviewer Accounts'
              : 'Lotew Internal Platform Staff (Hidden from Customer Tenants)'
        }
      >
        <DataTable
          headers={['User', 'Email', 'Role', 'Workspace / Org', 'Scope', 'Status', 'Actions']}
          rows={displayedUsers.map((u) => [
            <b key={`${u.id}-n`}>{u.name}</b>,
            u.email,
            <span key={`${u.id}-r`} className="mono">
              {u.role}
            </span>,
            u.insurer_org_id || u.tenant_id || u.scope,
            <StatusTag
              key={`${u.id}-sc`}
              label={u.user_scope || 'TENANT_SCOPED'}
              tone={u.user_scope === 'PLATFORM_INTERNAL' ? 'blue' : ''}
            />,
            <StatusTag
              key={`${u.id}-s`}
              label={u.status}
              tone={u.status.toUpperCase() === 'ACTIVE' ? 'green' : 'amber'}
            />,
            <div key={`${u.id}-acts`} className="actions">
              <button type="button" className="btn sm" onClick={() => openEdit(u)}>
                ✎ Edit
              </button>
              <button type="button" className="btn red sm" onClick={() => requestDelete(u)}>
                Delete
              </button>
            </div>,
          ])}
        />
      </SectionCard>

      {/* Send Role Invite Modal */}
      <ModalDialog
        isOpen={inviteOpen}
        title="Send Role-Formatted Invitation"
        subtitle="Dispatches a role-specific onboarding link via Gmail SMTP STARTTLS."
        onClose={() => !busy && setInviteOpen(false)}
        footer={
          inviteResult ? (
            <button type="button" className="btn primary" onClick={() => setInviteOpen(false)}>
              Done
            </button>
          ) : (
            <>
              <button type="button" className="btn" onClick={() => setInviteOpen(false)} disabled={busy}>
                Cancel
              </button>
              <button type="button" className="btn primary" onClick={() => void submitInvite()} disabled={busy}>
                {busy ? 'Sending Invite...' : 'Send Role Invite'}
              </button>
            </>
          )
        }
      >
        {inviteResult ? (
          <div style={{ display: 'grid', gap: 12 }}>
            <div className="auth-alert ok">
              Invite created for <b>{inviteResult.email}</b> ({inviteResult.role}) · SMTP Status:{' '}
              <b>{inviteResult.delivery_status}</b>
            </div>
            <div className="field">
              <label htmlFor="inviteUrlOutput">Direct Invitation Link (valid 72h)</label>
              <div style={{ display: 'flex', gap: 8 }}>
                <input id="inviteUrlOutput" readOnly value={inviteResult.invite_url} className="modal-input" />
                <button
                  type="button"
                  className="btn sm"
                  onClick={() => {
                    void navigator.clipboard?.writeText(inviteResult.invite_url);
                    showToast('Invite link copied to clipboard.', 'success');
                  }}
                >
                  Copy
                </button>
              </div>
            </div>
            <details>
              <summary className="small muted" style={{ cursor: 'pointer', marginBottom: 6 }}>
                Preview formatted invite email ({inviteResult.email_subject})
              </summary>
              <iframe
                title="Role Invite Email Preview"
                srcDoc={inviteResult.email_preview_html}
                style={{ width: '100%', height: 240, border: '1px solid var(--line)', borderRadius: 8, background: '#fff' }}
              />
            </details>
          </div>
        ) : (
          <div className="modal-grid">
            <div>
              <label className="plabel" htmlFor="inviteNameInput">
                Full Name
              </label>
              <input
                id="inviteNameInput"
                type="text"
                className="modal-input"
                placeholder="e.g. Beatriz Costa"
                value={inviteName}
                onChange={(e) => setInviteName(e.target.value)}
              />
            </div>
            <div>
              <label className="plabel" htmlFor="inviteEmailInput">
                Work Email Address *
              </label>
              <input
                id="inviteEmailInput"
                type="email"
                className="modal-input"
                placeholder="user@company.com"
                value={inviteEmail}
                onChange={(e) => {
                  setInviteEmail(e.target.value);
                  if (inviteError) setInviteError(null);
                }}
              />
              {inviteError ? <div className="form-error">{inviteError}</div> : null}
            </div>
            <div>
              <label className="plabel" htmlFor="inviteRoleSelect">
                Role *
              </label>
              <select
                id="inviteRoleSelect"
                className="modal-select"
                value={inviteRole}
                onChange={(e) => setInviteRole(e.target.value as RoleId)}
              >
                {(isPlatformAdmin ? ALL_ROLE_OPTIONS : TENANT_ROLE_OPTIONS).map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
            {inviteRole === 'insurer' ? (
              <div>
                <label className="plabel" htmlFor="inviteInsurerOrgSelect">
                  Insurer Organization *
                </label>
                <select
                  id="inviteInsurerOrgSelect"
                  className="modal-select"
                  value={inviteInsurerOrgId}
                  onChange={(e) => setInviteInsurerOrgId(e.target.value)}
                >
                  {insurers.map((ins) => (
                    <option key={ins.insurer_org_id} value={ins.insurer_org_id}>
                      {ins.name} ({ins.insurer_org_id})
                    </option>
                  ))}
                </select>
              </div>
            ) : inviteRole !== 'admin' ? (
              <div>
                <label className="plabel" htmlFor="inviteTenantSelect">
                  Tenant Workspace
                </label>
                <select
                  id="inviteTenantSelect"
                  className="modal-select"
                  value={inviteTenantId}
                  onChange={(e) => setInviteTenantId(e.target.value)}
                >
                  {tenants
                    .filter((t) => !t.id.startsWith('INS-') && t.id !== 'lotew_platform')
                    .map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.name} ({t.id})
                      </option>
                    ))}
                </select>
              </div>
            ) : null}
          </div>
        )}
      </ModalDialog>

      {/* Add Insurer Organization Modal */}
      <ModalDialog
        isOpen={insModalOpen}
        title="Register Insurer Organization"
        subtitle="Create a segregated underwriting entity before inviting insurer reviewers."
        onClose={() => !busy && setInsModalOpen(false)}
        footer={
          <>
            <button type="button" className="btn" onClick={() => setInsModalOpen(false)} disabled={busy}>
              Cancel
            </button>
            <button type="button" className="btn primary" onClick={() => void handleAddInsurerOrg()} disabled={busy}>
              {busy ? 'Saving...' : 'Create Insurer Org'}
            </button>
          </>
        }
      >
        <div className="modal-grid">
          <div>
            <label className="plabel" htmlFor="insIdInput">
              Organization Code (optional)
            </label>
            <input
              id="insIdInput"
              className="modal-input"
              placeholder="e.g. INS-ALLIANZ-04"
              value={insIdInput}
              onChange={(e) => setInsIdInput(e.target.value)}
            />
          </div>
          <div>
            <label className="plabel" htmlFor="insNameInput">
              Organization Name *
            </label>
            <input
              id="insNameInput"
              className="modal-input"
              placeholder="e.g. Continental Transit Underwriters"
              value={insNameInput}
              onChange={(e) => setInsNameInput(e.target.value)}
            />
          </div>
          <div>
            <label className="plabel" htmlFor="insIndustryInput">
              Underwriting Domain
            </label>
            <input
              id="insIndustryInput"
              className="modal-input"
              value={insIndustryInput}
              onChange={(e) => setInsIndustryInput(e.target.value)}
            />
          </div>
        </div>
      </ModalDialog>

      {/* Edit User Modal */}
      <ModalDialog
        isOpen={Boolean(editUser)}
        title={`Edit User · ${editUser?.name ?? ''}`}
        subtitle={editUser?.email}
        onClose={() => !busy && setEditUser(null)}
        footer={
          <>
            <button type="button" className="btn" onClick={() => setEditUser(null)} disabled={busy}>
              Cancel
            </button>
            <button type="button" className="btn primary" onClick={() => void submitEdit()} disabled={busy}>
              {busy ? 'Saving...' : 'Save changes'}
            </button>
          </>
        }
      >
        <div className="modal-grid">
          <div>
            <label className="plabel" htmlFor="editRoleSelect">
              Role
            </label>
            <select
              id="editRoleSelect"
              className="modal-select"
              value={editRole}
              onChange={(e) => setEditRole(e.target.value)}
            >
              {(isPlatformAdmin ? ALL_ROLE_OPTIONS : TENANT_ROLE_OPTIONS).map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="plabel" htmlFor="editScopeSelect">
              Workspace Scope
            </label>
            <select
              id="editScopeSelect"
              className="modal-select"
              value={editScope}
              onChange={(e) => setEditScope(e.target.value)}
            >
              {Array.from(new Set([...scopeOptions, editScope])).map((sc) => (
                <option key={sc} value={sc}>
                  {sc}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="plabel" htmlFor="editStatusSelect">
              Status
            </label>
            <select
              id="editStatusSelect"
              className="modal-select"
              value={editStatus}
              onChange={(e) => setEditStatus(e.target.value)}
            >
              <option value="ACTIVE">ACTIVE</option>
              <option value="SUSPENDED">SUSPENDED</option>
            </select>
          </div>
        </div>
      </ModalDialog>

      {/* Delete User Modal */}
      <ModalDialog
        isOpen={Boolean(deleteTarget)}
        title="Confirm User Removal"
        subtitle={`Remove ${deleteTarget?.name ?? ''} (${deleteTarget?.email ?? ''})?`}
        onClose={() => !busy && setDeleteTarget(null)}
        footer={
          <>
            <button type="button" className="btn" onClick={() => setDeleteTarget(null)} disabled={busy}>
              Cancel
            </button>
            <button type="button" className="btn red" onClick={() => void confirmDelete()} disabled={busy}>
              {busy ? 'Removing...' : 'Delete user'}
            </button>
          </>
        }
      >
        <p className="small muted">This revokes login access for this user across the workspace.</p>
      </ModalDialog>
    </>
  );
};
