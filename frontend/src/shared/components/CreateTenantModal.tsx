import React, { useEffect, useState } from 'react';
import type { InviteCreateResponse } from '../../core/models/authority';
import { useUiStore } from '../../core/store/useUiStore';
import { adminRepository } from '../../features/admin/data/adminRepository';
import { ModalDialog } from './ModalDialog';

interface CreateTenantModalProps {
  isOpen: boolean;
  onClose: () => void;
  onCreated?: () => void;
}

export const CreateTenantModal: React.FC<CreateTenantModalProps> = ({
  isOpen,
  onClose,
  onCreated,
}) => {
  const showToast = useUiStore((s) => s.showToast);
  const bumpRegistryVersion = useUiStore((s) => s.bumpRegistryVersion);

  const [name, setName] = useState('');
  const [industry, setIndustry] = useState('');
  const [managerName, setManagerName] = useState('');
  const [managerEmail, setManagerEmail] = useState('');
  const [formError, setFormError] = useState<string | null>(null);
  const [createdTenantName, setCreatedTenantName] = useState<string | null>(null);
  const [managerInviteResult, setManagerInviteResult] = useState<InviteCreateResponse | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!isOpen) return;
    setName('');
    setIndustry('');
    setManagerName('');
    setManagerEmail('');
    setFormError(null);
    setCreatedTenantName(null);
    setManagerInviteResult(null);
  }, [isOpen]);

  const handleSubmit = async () => {
    if (!name.trim()) {
      setFormError('Organization name is required.');
      showToast('Please enter a tenant organization name.', 'warning');
      return;
    }
    if (!industry.trim()) {
      setFormError('Organization or Industrial Type is required.');
      showToast('Please enter the organization or industrial type.', 'warning');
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
        industry: industry.trim(),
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
        onClose();
        showToast(`Tenant "${created.name}" created and synced.`, 'success');
      }
      onCreated?.();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to create tenant.';
      setFormError(msg);
      showToast(msg, 'alert');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <ModalDialog
      isOpen={isOpen}
      title="Create Tenant Workspace"
      subtitle="Create a customer organization and invite its Rental Yard / Fleet Manager."
      onClose={() => !submitting && onClose()}
      footer={
        managerInviteResult ? (
          <button type="button" className="btn primary" onClick={onClose}>
            Done
          </button>
        ) : (
          <>
            <button
              type="button"
              className="btn"
              onClick={onClose}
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
            <label className="plabel" htmlFor="tenantIndustryInput">
              Organization or Industrial Type *
            </label>
            <input
              id="tenantIndustryInput"
              type="text"
              className="modal-input"
              placeholder="e.g. Rail Pneumatic Fleet, Equipment Rental"
              value={industry}
              onChange={(e) => {
                setIndustry(e.target.value);
                if (formError) setFormError(null);
              }}
            />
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
            An invitation will be sent as <b>Rental Tenant Manager</b> so they can invite Fleet Operators,
            assign assets within their tenant, and create or assign claims.
          </div>
        </div>
      )}
    </ModalDialog>
  );
};
