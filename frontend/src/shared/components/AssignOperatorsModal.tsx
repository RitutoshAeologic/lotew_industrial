import React, { useEffect, useState } from 'react';
import type { AssetItem, UserItem } from '../../core/models/workspace';
import { useUiStore } from '../../core/store/useUiStore';
import { yardRepository } from '../../features/yard/data/yardRepository';
import { ModalDialog } from './ModalDialog';

interface AssignOperatorsModalProps {
  targetAsset: AssetItem | null;
  operators: UserItem[];
  onClose: () => void;
  onSaved: () => void;
}

export const AssignOperatorsModal: React.FC<AssignOperatorsModalProps> = ({
  targetAsset,
  operators,
  onClose,
  onSaved,
}) => {
  const showToast = useUiStore((s) => s.showToast);
  const bumpRegistryVersion = useUiStore((s) => s.bumpRegistryVersion);

  const [selectedEmails, setSelectedEmails] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!targetAsset) return;
    const activeSet = new Set(operators.map((op) => op.email.trim().toLowerCase()));
    setSelectedEmails(
      (targetAsset.assigned_operators || [])
        .map((e) => e.trim().toLowerCase())
        .filter((e) => activeSet.has(e))
    );
  }, [targetAsset, operators]);

  const toggleEmail = (email: string) => {
    const norm = email.toLowerCase();
    setSelectedEmails((prev) =>
      prev.includes(norm) ? prev.filter((e) => e !== norm) : [...prev, norm]
    );
  };

  const saveAssignments = async () => {
    if (!targetAsset) return;
    setSaving(true);
    try {
      await yardRepository.updateAssetAssignments(targetAsset.asset_id, selectedEmails);
      showToast(`Updated operator assignments for ${targetAsset.asset_id}.`, 'success');
      onClose();
      bumpRegistryVersion();
      onSaved();
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to update assignments.', 'alert');
    } finally {
      setSaving(false);
    }
  };

  return (
    <ModalDialog
      isOpen={Boolean(targetAsset)}
      title={`Assign Fleet Operators · ${targetAsset?.asset_id ?? ''}`}
      subtitle="Select which Fleet Operators in your tenant may access and submit evidence for this asset."
      onClose={() => !saving && onClose()}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={saving}>
            Cancel
          </button>
          <button type="button" className="btn primary" onClick={() => void saveAssignments()} disabled={saving}>
            {saving ? 'Saving...' : 'Save assignments'}
          </button>
        </>
      }
    >
      {operators.length === 0 ? (
        <p className="small muted">
          No Fleet Operators found in your tenant yet. Invite an operator from Team &amp; Invites first.
        </p>
      ) : (
        <div style={{ display: 'grid', gap: 10 }}>
          {operators.map((op) => {
            const norm = op.email.toLowerCase();
            const checked = selectedEmails.includes(norm);
            return (
              <label
                key={op.email}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 10,
                  padding: '10px 12px',
                  border: '1px solid var(--line)',
                  borderRadius: 8,
                  cursor: 'pointer',
                }}
              >
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() => toggleEmail(norm)}
                />
                <div>
                  <div style={{ fontWeight: 600, fontSize: 13 }}>{op.name}</div>
                  <div className="small muted mono">
                    {op.email} · {op.status}
                  </div>
                </div>
              </label>
            );
          })}
        </div>
      )}
    </ModalDialog>
  );
};
