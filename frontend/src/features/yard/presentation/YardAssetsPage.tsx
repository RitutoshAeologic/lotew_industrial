import React, { useCallback, useEffect, useState } from 'react';
import type { AssetItem, UserItem } from '../../../core/models/workspace';
import { useUiStore } from '../../../core/store/useUiStore';
import { DataTable } from '../../../shared/components/DataTable';
import { ModalDialog } from '../../../shared/components/ModalDialog';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { adminRepository } from '../../admin/data/adminRepository';
import { yardRepository } from '../data/yardRepository';

export const YardAssetsPage: React.FC = () => {
  const showToast = useUiStore((s) => s.showToast);
  const registryVersion = useUiStore((s) => s.registryVersion);
  const bumpRegistryVersion = useUiStore((s) => s.bumpRegistryVersion);

  const [assets, setAssets] = useState<AssetItem[]>([]);
  const [operators, setOperators] = useState<UserItem[]>([]);
  const [loading, setLoading] = useState(true);

  const [assignTarget, setAssignTarget] = useState<AssetItem | null>(null);
  const [selectedEmails, setSelectedEmails] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);

  const load = useCallback(() => {
    setLoading(true);
    void Promise.all([yardRepository.getYardAssets(), adminRepository.getUsers()])
      .then(([assetList, userList]) => {
        setAssets(assetList);
        setOperators(
          userList.filter(
            (u) =>
              u.role.toLowerCase() === 'operator' &&
              u.status.toUpperCase() === 'ACTIVE'
          )
        );
      })
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to load yard assets.', 'alert');
      })
      .finally(() => setLoading(false));
  }, [showToast]);

  useEffect(() => {
    load();
  }, [load, registryVersion]);

  const openAssignModal = (asset: AssetItem) => {
    setAssignTarget(asset);
    const activeSet = new Set(operators.map((op) => op.email.trim().toLowerCase()));
    setSelectedEmails(
      (asset.assigned_operators || [])
        .map((e) => e.trim().toLowerCase())
        .filter((e) => activeSet.has(e))
    );
  };

  const toggleEmail = (email: string) => {
    const norm = email.toLowerCase();
    setSelectedEmails((prev) =>
      prev.includes(norm) ? prev.filter((e) => e !== norm) : [...prev, norm]
    );
  };

  const saveAssignments = async () => {
    if (!assignTarget) return;
    setSaving(true);
    try {
      await yardRepository.updateAssetAssignments(assignTarget.asset_id, selectedEmails);
      showToast(`Updated operator assignments for ${assignTarget.asset_id}.`, 'success');
      setAssignTarget(null);
      bumpRegistryVersion();
      load();
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to update assignments.', 'alert');
    } finally {
      setSaving(false);
    }
  };

  const toneFor = (status: string) =>
    status.toLowerCase().includes('claim') || status.toLowerCase().includes('due')
      ? 'amber'
      : status.toLowerCase().includes('rent') || status.toLowerCase().includes('operation')
        ? 'blue'
        : 'green';

  return (
    <>
      <PageHeader
        eyebrow="FLEET ENGINEERING · ASSET ASSIGNMENTS"
        title="My assets"
        subtitle="View tenant compressor assets and assign them to Fleet Operators within your tenant."
      />

      <SectionCard title="Asset register & operator assignments">
        <DataTable
          headers={['Asset ID', 'Tenant', 'Type', 'Components', 'Assigned Operators', 'Status', 'Actions']}
          loading={loading}
          rows={assets.map((a) => {
            const assigned = a.assigned_operators || [];
            return [
              <b key={`${a.asset_id}-id`}>{a.asset_id}</b>,
              a.tenant,
              a.type,
              a.components.join(', '),
              assigned.length > 0 ? (
                <span key={`${a.asset_id}-ops`} className="small mono">
                  {assigned.join(', ')}
                </span>
              ) : (
                <span key={`${a.asset_id}-ops`} className="small muted">
                  Unassigned
                </span>
              ),
              <StatusTag key={a.asset_id} label={a.status} tone={toneFor(a.status)} />,
              <button
                key={`${a.asset_id}-btn`}
                type="button"
                className="btn sm"
                onClick={() => openAssignModal(a)}
              >
                Assign operators
              </button>,
            ];
          })}
        />
      </SectionCard>

      <ModalDialog
        isOpen={Boolean(assignTarget)}
        title={`Assign Fleet Operators · ${assignTarget?.asset_id ?? ''}`}
        subtitle="Select which Fleet Operators in your tenant may access and submit evidence for this asset."
        onClose={() => !saving && setAssignTarget(null)}
        footer={
          <>
            <button type="button" className="btn" onClick={() => setAssignTarget(null)} disabled={saving}>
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
    </>
  );
};
