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

const YARD_INVITABLE_ROLE_OPTIONS: Array<{ value: RoleId; label: string }> = [
  { value: 'operator', label: 'Control Room Operator (operator)' },
  { value: 'insurer', label: 'Assigned Insurer Reviewer (insurer)' },
  // Inspector role commented out until client requests it
  // { value: 'inspector', label: 'Fleet Inspector / Independent QA (inspector)' },
];

const ADMIN_INVITABLE_ROLE_OPTIONS: Array<{ value: RoleId; label: string }> = [
  { value: 'yard', label: 'Tenant Fleet Manager (yard)' },
  { value: 'insurer', label: 'Assigned Insurer Reviewer (insurer)' },
  // { value: 'admin', label: 'Lotew Platform Admin (admin)' },
];

const ROLE_LABELS: Record<string, string> = {
  yard: 'Fleet Manager',
  insurer: 'Assigned Insurer',
  operator: 'Control Room Operator',
  admin: 'Platform Admin',
};

const formatRoleLabel = (role: string): string => ROLE_LABELS[role.trim().toLowerCase()] ?? role;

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
  const [inviteRole, setInviteRole] = useState<RoleId>(isPlatformAdmin ? 'yard' : 'operator');
  const [inviteTenantId, setInviteTenantId] = useState('metro_porto');
  const [inviteInsurerOrgId, setInviteInsurerOrgId] = useState('INS-METRO-01');
  const [inviteResult, setInviteResult] = useState<InviteCreateResponse | null>(null);
  const [inviteError, setInviteError] = useState<string | null>(null);

  // Add Insurer Org modal state (commented out while Insurer Org tab & button are hidden)
  // const [insModalOpen, setInsModalOpen] = useState(false);
  // const [insIdInput, setInsIdInput] = useState('');
  // const [insNameInput, setInsNameInput] = useState('');
  // const [insIndustryInput, setInsIndustryInput] = useState('Equipment Insurance');

  // Table filters
  const [filterTenantId, setFilterTenantId] = useState('ALL');
  const [filterRole, setFilterRole] = useState('ALL');
  const [filterStatus, setFilterStatus] = useState('ALL');

  // Edit / Delete modal state
  const [editUser, setEditUser] = useState<UserItem | null>(null);
  const [editRole, setEditRole] = useState('');
  const [editScope, setEditScope] = useState('');
  const [editStatus, setEditStatus] = useState('ACTIVE');
  const [deleteTarget, setDeleteTarget] = useState<UserItem | null>(null);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);

  const load = useCallback(() => {
    setLoading(true);
    void Promise.all([
      adminRepository.getUsers(),
      adminRepository.getTenants({ customerOnly: true }),
      apiClient.get<InsurerOrg[]>(API_ENDPOINTS.insurers).then((r) => r.data).catch(() => []),
    ])
      .then(([us, ts, insList]) => {
        setUsers(us);
        setTenants(ts);
        setInsurers(insList);
      })
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to load user directory.', 'alert');
      })
      .finally(() => setLoading(false));
  }, [showToast]);

  useEffect(() => {
    load();
  }, [load, registryVersion]);

  // Exclude the currently signed-in user so users never view/edit/delete their own active row
  const manageableUsers = users.filter(
    (u) => !currentUser?.email || u.email.toLowerCase() !== currentUser.email.toLowerCase()
  );

  const tenantUsers = manageableUsers.filter((u) => {
    const scope = u.user_scope || (u.role === 'admin' ? 'PLATFORM_INTERNAL' : 'TENANT_SCOPED');
    if (scope === 'PLATFORM_INTERNAL' || u.role === 'admin' || u.role === 'inspector') {
      return false;
    }
    // Admin sees Tenant Fleet Managers (yard) & Assigned Insurers (insurer); Yard sees Operators & Assigned Insurers
    return isPlatformAdmin
      ? u.role === 'yard' || u.role === 'insurer'
      : u.role === 'operator' || u.role === 'insurer';
  });

  // Temporarily hidden while Insurer Orgs & Reviewers tab is commented out
  // const insurerUsers = manageableUsers.filter((u) => u.role === 'insurer');
  const platformUsers = manageableUsers.filter(
    (u) => u.user_scope === 'PLATFORM_INTERNAL' || u.role === 'admin'
  );

  const openInvite = (presetRole?: RoleId) => {
    setInviteName('');
    setInviteEmail('');
    const chosenRole: RoleId = presetRole || (isPlatformAdmin ? 'yard' : 'operator');
    setInviteRole(
      isPlatformAdmin
        ? chosenRole === 'operator' || chosenRole === 'inspector'
          ? 'yard'
          : chosenRole
        : chosenRole === 'insurer'
          ? 'insurer'
          : 'operator'
    );
    setInviteTenantId(
      (!isPlatformAdmin && currentUser?.tenant_id) || tenants[0]?.id || 'metro_porto'
    );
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
      const resolvedTenantId = !isPlatformAdmin
        ? currentUser?.tenant_id || inviteTenantId
        : inviteTenantId;
      const { data } = await apiClient.post<InviteCreateResponse>(API_ENDPOINTS.authInvites, {
        email: inviteEmail.trim(),
        full_name: inviteName.trim() || inviteEmail.trim().split('@')[0],
        role: inviteRole,
        tenant_id:
          inviteRole === 'admin'
            ? 'lotew_platform'
            : inviteRole === 'insurer'
              ? isPlatformAdmin
                ? inviteInsurerOrgId
                : resolvedTenantId
              : resolvedTenantId,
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

  const handleResendInvite = async (u: UserItem) => {
    setBusy(true);
    try {
      const insObj = insurers.find((i) => i.insurer_org_id === u.insurer_org_id);
      const { data } = await apiClient.post<InviteCreateResponse>(API_ENDPOINTS.authInvites, {
        email: u.email,
        full_name: u.name || u.email.split('@')[0],
        role: u.role,
        tenant_id: u.tenant_id || u.scope || 'metro_porto',
        insurer_org_id: u.role === 'insurer' ? u.insurer_org_id || 'INS-METRO-01' : null,
        insurer_org_name: u.role === 'insurer' ? insObj?.name || u.insurer_org_id || 'INS-METRO-01' : null,
      });
      setInviteName(u.name);
      setInviteEmail(u.email);
      setInviteRole(u.role as RoleId);
      setInviteResult(data);
      setInviteError(null);
      setInviteOpen(true);
      showToast(
        data.delivery_status === 'SENT'
          ? `Invitation resent to ${data.email}.`
          : `Fresh invite link generated for ${data.email} (SMTP status: ${data.delivery_status}).`,
        'success'
      );
      load();
    } catch (err) {
      showToast(getErrorMessage(err), 'alert');
    } finally {
      setBusy(false);
    }
  };

  /* Commented out while Insurer Org creation button/modal is hidden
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

  const handleResendInvite = async (u: UserItem) => {
    setBusy(true);
    try {
      const insObj = insurers.find((i) => i.insurer_org_id === u.insurer_org_id);
      const { data } = await apiClient.post<InviteCreateResponse>(API_ENDPOINTS.authInvites, {
        email: u.email,
        full_name: u.name || u.email.split('@')[0],
        role: u.role,
        tenant_id: u.tenant_id || u.scope || 'metro_porto',
        insurer_org_id: u.role === 'insurer' ? u.insurer_org_id || 'INS-METRO-01' : null,
        insurer_org_name: u.role === 'insurer' ? insObj?.name || u.insurer_org_id || 'INS-METRO-01' : null,
      });
      setInviteName(u.name);
      setInviteEmail(u.email);
      setInviteRole(u.role as RoleId);
      setInviteResult(data);
      setInviteError(null);
      setInviteOpen(true);
      showToast(
        data.delivery_status === 'SENT'
          ? `Invitation resent to ${data.email}.`
          : `Fresh invite link generated for ${data.email} (SMTP status: ${data.delivery_status}).`,
        'success'
      );
      load();
    } catch (err) {
      showToast(getErrorMessage(err), 'alert');
    } finally {
      setBusy(false);
    }
  };
  */

  const getValidScopeOptionsForRole = (roleValue: string): Array<{ value: string; label: string }> => {
    const r = roleValue.trim().toLowerCase();
    if (r === 'admin') {
      return [{ value: 'All Tenants', label: 'All Tenants (lotew_platform)' }];
    }
    if (r === 'insurer') {
      return insurers.map((i) => ({
        value: i.insurer_org_id,
        label: `${i.name} (${i.insurer_org_id})`,
      }));
    }
    return tenants.map((t) => ({
      value: t.id,
      label: `${t.name} (${t.id})`,
    }));
  };

  const openEdit = (u: UserItem) => {
    setEditUser(u);
    setEditRole(u.role);
    const valid = getValidScopeOptionsForRole(u.role);
    const preferredScope =
      u.role === 'admin'
        ? 'All Tenants'
        : u.role === 'insurer'
          ? u.insurer_org_id || u.tenant_id || u.scope
          : u.tenant_id || u.scope;
    const match = valid.find((o) => o.value === preferredScope);
    setEditScope(match ? match.value : valid[0]?.value || preferredScope);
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

  const filteredTenantUsers = tenantUsers.filter((u) => {
    if (
      filterTenantId !== 'ALL' &&
      u.tenant_id !== filterTenantId &&
      u.scope !== filterTenantId
    ) {
      return false;
    }
    if (filterRole !== 'ALL' && u.role !== filterRole) return false;
    if (filterStatus !== 'ALL' && u.status.toUpperCase() !== filterStatus) return false;
    return true;
  });

  const displayedUsers =
    activeTab === 'tenant'
      ? filteredTenantUsers
      : isPlatformAdmin && activeTab === 'platform'
        ? platformUsers
        : [];

  const editScopeOptions = getValidScopeOptionsForRole(editRole);
  const isProtectedSelfOrPrimaryAdmin = Boolean(
    editUser &&
      (editUser.email === DEMO_IDENTITIES.PRIMARY_ADMIN_EMAIL ||
        (currentUser?.email && editUser.email.toLowerCase() === currentUser.email.toLowerCase()))
  );

  return (
    <>
      <PageHeader
        eyebrow="INVITE-ONLY ACCESS GOVERNANCE"
        title="User management"
        subtitle={
          isPlatformAdmin
            ? 'Manage Tenant Fleet Managers across customer workspaces. Fleet Managers manage their own assets, operators, and insurer invitations.'
            : 'Invite and manage Control Room Operators and Assigned Insurers for your fleet workspace.'
        }
        action={
          !isPlatformAdmin ? (
            <div className="actions">
              <button type="button" className="btn primary" onClick={() => openInvite()}>
                ＋ Send role invite
              </button>
            </div>
          ) : (
            /* Commented out Add insurer org & Send role invite on Admin User management per requirements
            <div className="actions">
              <button type="button" className="btn" onClick={() => setInsModalOpen(true)}>
                ＋ Add insurer org
              </button>
              <button type="button" className="btn primary" onClick={() => openInvite()}>
                ＋ Send role invite
              </button>
            </div>
            */
            undefined
          )
        }
      />

      <div className="tab-strip">
        <button
          type="button"
          className={`tab-btn ${activeTab === 'tenant' ? 'active' : ''}`}
          onClick={() => setActiveTab('tenant')}
        >
          {isPlatformAdmin ? `Fleet Managers & Insurers (${tenantUsers.length})` : `Operators & Insurers (${tenantUsers.length})`}
        </button>
        {/* Commented out Insurer Orgs & Reviewers tab per requirements
        {isPlatformAdmin ? (
          <button
            type="button"
            className={`tab-btn ${activeTab === 'insurer' ? 'active' : ''}`}
            onClick={() => setActiveTab('insurer')}
          >
            Insurer Orgs &amp; Reviewers ({insurerUsers.length})
          </button>
        ) : null}
        */}
        {/* TODO: Temporarily hidden pending client/TL confirmation on whether to build a separate SuperAdmin platform or show Platform Staff here.
        {isPlatformAdmin ? (
          <button
            type="button"
            className={`tab-btn ${activeTab === 'platform' ? 'active' : ''}`}
            onClick={() => setActiveTab('platform')}
          >
            Platform Staff ({platformUsers.length})
          </button>
        ) : null}
        */}
      </div>

      {/* Commented out Insurer Orgs & Reviewers card per requirements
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
            loading={loading}
            skeletonRows={3}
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
      */}

      <SectionCard
        title={
          activeTab === 'tenant'
            ? isPlatformAdmin
              ? `Fleet Managers & Insurers (${displayedUsers.length})`
              : `Operators & Assigned Insurers (${displayedUsers.length})`
            : activeTab === 'insurer'
              ? `Assigned Insurer Reviewer Accounts (${displayedUsers.length})`
              : 'Lotew Internal Platform Staff (Hidden from Customer Tenants)'
        }
        extra={
          activeTab === 'tenant' ? (
            <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
              {isPlatformAdmin ? (
                <>
                  <select
                    aria-label="Filter by tenant workspace"
                    className="modal-select"
                    style={{ width: 'auto', minWidth: '150px', padding: '5px 10px', fontSize: '12px' }}
                    value={filterTenantId}
                    onChange={(e) => setFilterTenantId(e.target.value)}
                  >
                    <option value="ALL">All tenants</option>
                    {tenants.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.name}
                      </option>
                    ))}
                  </select>
                  <select
                    aria-label="Filter by role"
                    className="modal-select"
                    style={{ width: 'auto', minWidth: '115px', padding: '5px 10px', fontSize: '12px' }}
                    value={filterRole}
                    onChange={(e) => setFilterRole(e.target.value)}
                  >
                    <option value="ALL">All roles</option>
                    <option value="yard">{formatRoleLabel('yard')}</option>
                    <option value="insurer">{formatRoleLabel('insurer')}</option>
                  </select>
                </>
              ) : (
                <select
                  aria-label="Filter by role"
                  className="modal-select"
                  style={{ width: 'auto', minWidth: '120px', padding: '5px 10px', fontSize: '12px' }}
                  value={filterRole}
                  onChange={(e) => setFilterRole(e.target.value)}
                >
                  <option value="ALL">All roles</option>
                  <option value="operator">{formatRoleLabel('operator')}</option>
                  <option value="insurer">{formatRoleLabel('insurer')}</option>
                </select>
              )}
              <select
                aria-label="Filter by user status"
                className="modal-select"
                style={{ width: 'auto', minWidth: '115px', padding: '5px 10px', fontSize: '12px' }}
                value={filterStatus}
                onChange={(e) => setFilterStatus(e.target.value)}
              >
                <option value="ALL">All statuses</option>
                <option value="ACTIVE">ACTIVE</option>
                <option value="PENDING">PENDING</option>
                <option value="SUSPENDED">SUSPENDED</option>
              </select>
            </div>
          ) : undefined
        }
      >
        <DataTable
          headers={['User', 'Email', 'Role', 'Workspace / Org', 'Scope', 'Status', 'Actions']}
          loading={loading}
          rows={displayedUsers.map((u) => [
            <b key={`${u.id}-n`}>{u.name}</b>,
            u.email,
            <span key={`${u.id}-r`}>{formatRoleLabel(u.role)}</span>,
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
              {u.status.toUpperCase() === 'PENDING' ? (
                <button
                  type="button"
                  className="btn sm primary"
                  disabled={busy}
                  onClick={() => void handleResendInvite(u)}
                >
                  Resend invite
                </button>
              ) : null}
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
                {(isPlatformAdmin ? ADMIN_INVITABLE_ROLE_OPTIONS : YARD_INVITABLE_ROLE_OPTIONS).map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
            {!isPlatformAdmin ? (
              <div>
                <label className="plabel" htmlFor="inviteTenantSelect">
                  Tenant Workspace
                </label>
                <input
                  id="inviteTenantSelect"
                  type="text"
                  className="modal-input"
                  readOnly
                  value={
                    (() => {
                      const tid = currentUser?.tenant_id || inviteTenantId;
                      const matched = tenants.find((t) => t.id === tid);
                      return matched ? `${matched.name} (${matched.id})` : tid;
                    })()
                  }
                />
              </div>
            ) : null}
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
            ) : !isPlatformAdmin ? null : inviteRole === 'admin' ? (
              <div>
                <label className="plabel" htmlFor="invitePlatformScopeReadonly">
                  Platform Scope
                </label>
                <input
                  id="invitePlatformScopeReadonly"
                  type="text"
                  className="modal-input"
                  readOnly
                  value="Lotew Platform Administration (lotew_platform)"
                />
              </div>
            ) : (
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
            )}
          </div>
        )}
      </ModalDialog>

      {/* Add Insurer Organization Modal commented out per requirements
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
      */}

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
            <input
              id="editRoleSelect"
              type="text"
              className="modal-input"
              readOnly
              value={
                editRole === 'yard'
                  ? 'Tenant Fleet Manager (yard)'
                  : editRole === 'insurer'
                    ? 'Assigned Insurer Reviewer (insurer)'
                    : editRole === 'operator'
                      ? 'Control Room Operator (operator)'
                      : editRole === 'admin'
                        ? 'Lotew Platform Admin (admin)'
                        : editRole
              }
            />
          </div>
          <div>
            <label className="plabel" htmlFor="editScopeSelect">
              Workspace Scope
            </label>
            {!isPlatformAdmin || editRole === 'admin' ? (
              <input
                id="editScopeSelect"
                type="text"
                className="modal-input"
                readOnly
                value={
                  editRole === 'admin'
                    ? 'All Tenants (lotew_platform)'
                    : editRole === 'insurer'
                      ? editUser?.insurer_org_id || editScope
                      : (() => {
                          const tid = currentUser?.tenant_id || editScope;
                          const matched = tenants.find((t) => t.id === tid);
                          return matched ? `${matched.name} (${matched.id})` : tid;
                        })()
                }
              />
            ) : (
              <select
                id="editScopeSelect"
                className="modal-select"
                value={editScope}
                onChange={(e) => setEditScope(e.target.value)}
              >
                {editScopeOptions.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            )}
          </div>
          <div>
            <label className="plabel" htmlFor="editStatusSelect">
              Status
            </label>
            <select
              id="editStatusSelect"
              className="modal-select"
              value={editStatus}
              disabled={isProtectedSelfOrPrimaryAdmin}
              onChange={(e) => setEditStatus(e.target.value)}
            >
              <option value="ACTIVE">ACTIVE</option>
              <option value="SUSPENDED">SUSPENDED</option>
            </select>
            {isProtectedSelfOrPrimaryAdmin ? (
              <div style={{ fontSize: '12px', color: 'var(--text-muted, #64748b)', marginTop: '4px' }}>
                Primary/active administrator role and status cannot be downgraded here.
              </div>
            ) : null}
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
