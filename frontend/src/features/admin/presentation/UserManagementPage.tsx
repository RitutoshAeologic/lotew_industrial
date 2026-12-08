import React, { useCallback, useEffect, useState } from 'react';
import { DEMO_IDENTITIES } from '../../../core/constants/appConstants';
import type { TenantItem, UserItem } from '../../../core/models/workspace';
import { useUiStore } from '../../../core/store/useUiStore';
import { DataTable } from '../../../shared/components/DataTable';
import { ModalDialog } from '../../../shared/components/ModalDialog';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { adminRepository } from '../data/adminRepository';

const ROLE_OPTIONS = [
  'Platform admin',
  'Asset owner',
  'Operator',
  'Fleet Inspector',
  'Insurer read-only',
];

export const UserManagementPage: React.FC = () => {
  const showToast = useUiStore((s) => s.showToast);
  const registryVersion = useUiStore((s) => s.registryVersion);
  const bumpRegistryVersion = useUiStore((s) => s.bumpRegistryVersion);

  const [users, setUsers] = useState<UserItem[]>([]);
  const [tenants, setTenants] = useState<TenantItem[]>([]);

  // Invite modal state
  const [inviteOpen, setInviteOpen] = useState(false);
  const [inviteName, setInviteName] = useState('');
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteRole, setInviteRole] = useState('Fleet Inspector');
  const [inviteScope, setInviteScope] = useState('Demo Rental Yard');
  const [inviteError, setInviteError] = useState<string | null>(null);

  // Edit modal state
  const [editUser, setEditUser] = useState<UserItem | null>(null);
  const [editRole, setEditRole] = useState('');
  const [editScope, setEditScope] = useState('');
  const [editStatus, setEditStatus] = useState('Active');

  // Delete confirmation modal state
  const [deleteTarget, setDeleteTarget] = useState<UserItem | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    void Promise.all([adminRepository.getUsers(), adminRepository.getTenants()])
      .then(([us, ts]) => {
        setUsers(us);
        setTenants(ts);
      })
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to load users directory.', 'alert');
      });
  }, [showToast]);

  useEffect(() => {
    load();
  }, [load, registryVersion]);

  const openInvite = () => {
    setInviteName('');
    setInviteEmail('');
    setInviteRole('Fleet Inspector');
    setInviteScope(tenants[0]?.name || 'Demo Rental Yard');
    setInviteError(null);
    setInviteOpen(true);
  };

  const submitInvite = async () => {
    if (!inviteEmail.trim() || !inviteEmail.includes('@')) {
      setInviteError('Please enter a valid email address.');
      showToast('Invalid email address.', 'warning');
      return;
    }
    setBusy(true);
    try {
      await adminRepository.createUser({
        name: inviteName.trim() || inviteEmail.trim().split('@')[0],
        email: inviteEmail.trim(),
        role: inviteRole,
        scope: inviteScope,
      });
      setInviteOpen(false);
      bumpRegistryVersion();
      showToast(`User added for ${inviteEmail.trim()}.`, 'success');
      load();
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Unable to invite user.', 'alert');
    } finally {
      setBusy(false);
    }
  };

  const openEdit = (u: UserItem) => {
    setEditUser(u);
    setEditRole(u.role);
    setEditScope(u.scope);
    setEditStatus(u.status || 'Active');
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
      showToast(`Updated role for ${editUser.name} to: ${editRole.trim()}.`, 'success');
      load();
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Unable to update user.', 'alert');
    } finally {
      setBusy(false);
    }
  };

  const requestDelete = (u: UserItem) => {
    if (u.email === DEMO_IDENTITIES.PRIMARY_ADMIN_EMAIL) {
      showToast('Cannot delete the primary Platform Administrator.', 'alert');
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
      showToast(err instanceof Error ? err.message : 'Unable to delete user.', 'alert');
    } finally {
      setBusy(false);
    }
  };

  const scopeOptions = ['All tenants', ...tenants.map((t) => t.name)];

  return (
    <>
      <PageHeader
        eyebrow="ACCESS MANAGEMENT"
        title="User management"
        subtitle="Invite users, update permissions and assign tenant-scoped roles."
        action={
          <button type="button" className="btn primary" onClick={openInvite}>
            ＋ Invite user
          </button>
        }
      />

      <SectionCard title="Users directory">
        <DataTable
          headers={['User', 'Email', 'Role', 'Tenant scope', 'Last active', 'Status', 'Actions']}
          rows={users.map((u) => [
            <b key={`${u.id}-n`}>{u.name}</b>,
            u.email,
            u.role,
            u.scope,
            <span key={`${u.id}-a`} className="small muted">
              {u.active || 'Synced'}
            </span>,
            <StatusTag
              key={`${u.id}-s`}
              label={u.status}
              tone={u.status === 'Active' ? 'green' : 'amber'}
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

      {/* Invite User Modal */}
      <ModalDialog
        isOpen={inviteOpen}
        title="Invite User"
        subtitle="Create a tenant-scoped workspace account in Supabase."
        onClose={() => !busy && setInviteOpen(false)}
        footer={
          <>
            <button
              type="button"
              className="btn"
              onClick={() => setInviteOpen(false)}
              disabled={busy}
            >
              Cancel
            </button>
            <button
              type="button"
              className="btn primary"
              onClick={() => void submitInvite()}
              disabled={busy}
            >
              {busy ? 'Inviting...' : 'Send invite & save'}
            </button>
          </>
        }
      >
        <div className="modal-grid">
          <div>
            <label className="plabel" htmlFor="inviteNameInput">
              Full Name
            </label>
            <input
              id="inviteNameInput"
              type="text"
              className="modal-input"
              placeholder="e.g. Jordan Hayes"
              value={inviteName}
              onChange={(e) => setInviteName(e.target.value)}
            />
          </div>
          <div>
            <label className="plabel" htmlFor="inviteEmailInput">
              Email Address *
            </label>
            <input
              id="inviteEmailInput"
              type="email"
              className="modal-input"
              placeholder="inspector@yard.example.test"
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
              Role
            </label>
            <select
              id="inviteRoleSelect"
              className="modal-select"
              value={inviteRole}
              onChange={(e) => setInviteRole(e.target.value)}
            >
              {ROLE_OPTIONS.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="plabel" htmlFor="inviteScopeSelect">
              Tenant Scope
            </label>
            <select
              id="inviteScopeSelect"
              className="modal-select"
              value={inviteScope}
              onChange={(e) => setInviteScope(e.target.value)}
            >
              {scopeOptions.map((sc) => (
                <option key={sc} value={sc}>
                  {sc}
                </option>
              ))}
            </select>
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
            <button
              type="button"
              className="btn primary"
              onClick={() => void submitEdit()}
              disabled={busy}
            >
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
              {Array.from(new Set([...ROLE_OPTIONS, editRole])).map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="plabel" htmlFor="editScopeSelect">
              Tenant Scope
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
              <option value="Active">Active</option>
              <option value="Suspended">Suspended</option>
              <option value="Read-only">Read-only</option>
            </select>
          </div>
        </div>
      </ModalDialog>

      {/* Delete Confirmation Modal */}
      <ModalDialog
        isOpen={Boolean(deleteTarget)}
        title="Confirm User Deletion"
        subtitle="This removes access immediately."
        onClose={() => !busy && setDeleteTarget(null)}
        footer={
          <>
            <button
              type="button"
              className="btn"
              onClick={() => setDeleteTarget(null)}
              disabled={busy}
            >
              Cancel
            </button>
            <button
              type="button"
              className="btn red"
              onClick={() => void confirmDelete()}
              disabled={busy}
            >
              {busy ? 'Deleting...' : 'Delete user'}
            </button>
          </>
        }
      >
        <p style={{ margin: 0, fontSize: '13px', lineHeight: 1.5 }}>
          Are you sure you want to delete <b>{deleteTarget?.name}</b> ({deleteTarget?.email}) from{' '}
          <b>{deleteTarget?.scope}</b>?
        </p>
      </ModalDialog>
    </>
  );
};
