import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import type { AssetItem, ClaimItem, UserItem } from '../../../core/models/workspace';
import { useUiStore } from '../../../core/store/useUiStore';
import { AssignOperatorsModal } from '../../../shared/components/AssignOperatorsModal';
import { DataTable } from '../../../shared/components/DataTable';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatCard } from '../../../shared/components/StatCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { adminRepository } from '../../admin/data/adminRepository';
import { insurerRepository } from '../../insurer/data/insurerRepository';
import { yardRepository } from '../data/yardRepository';

export const YardFleetPage: React.FC = () => {
  const navigate = useNavigate();
  const showToast = useUiStore((s) => s.showToast);
  const registryVersion = useUiStore((s) => s.registryVersion);

  const [assets, setAssets] = useState<AssetItem[]>([]);
  const [operators, setOperators] = useState<UserItem[]>([]);
  const [claims, setClaims] = useState<ClaimItem[]>([]);
  const [recordsCount, setRecordsCount] = useState(0);
  const [selectedAssetId, setSelectedAssetId] = useState<string | null>(null);
  const [assignTarget, setAssignTarget] = useState<AssetItem | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(() => {
    setLoading(true);
    void Promise.all([
      yardRepository.getYardAssets(),
      yardRepository.getClaims(),
      insurerRepository.getRecords(),
      adminRepository.getUsers(),
    ])
      .then(([as, cs, recs, userList]) => {
        setAssets(as);
        setClaims(cs);
        setRecordsCount(recs.length);
        setOperators(
          userList.filter(
            (u) =>
              u.role.toLowerCase() === 'operator' &&
              u.status.toUpperCase() === 'ACTIVE'
          )
        );
      })
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to load yard fleet.', 'alert');
      })
      .finally(() => setLoading(false));
  }, [showToast]);

  useEffect(() => {
    load();
  }, [load, registryVersion]);

  const readyCount = assets.filter((a) =>
    ['Active', 'OPERATIONAL', 'Ready', 'On rent'].includes(a.status)
  ).length;
  const attentionCount = assets.filter(
    (a) =>
      a.status.toLowerCase().includes('due') ||
      a.status.toLowerCase().includes('claim') ||
      a.status.toLowerCase().includes('review')
  ).length;

  const toneFor = (status: string) =>
    status.toLowerCase().includes('due') || status.toLowerCase().includes('claim')
      ? 'amber'
      : status.toLowerCase().includes('operation') || status.toLowerCase().includes('rent')
        ? 'blue'
        : 'green';

  const effectiveSelectedId =
    selectedAssetId && assets.some((a) => a.asset_id === selectedAssetId)
      ? selectedAssetId
      : assets[0]?.asset_id || null;
  const selectedAsset = assets.find((a) => a.asset_id === effectiveSelectedId) || assets[0] || null;

  return (
    <>
      <PageHeader
        eyebrow="METRO DO PORTO · ASSET OWNER"
        title="Fleet overview"
        subtitle="Monitor rail compressor units, commissioning baselines and Two-Stage BL-v2 verification."
        action={
          <button
            type="button"
            className="btn primary"
            onClick={() => navigate('/yard/baseline')}
          >
            View handover measurements
          </button>
        }
      />

      <div className="stats">
        <StatCard label="Fleet assets" value={assets.length} subtext="Synced from registry" loading={loading} />
        <StatCard label="Active / operational" value={readyCount} subtext="Ready or deployed" loading={loading} />
        <StatCard label="Open claims" value={claims.length} subtext={`${attentionCount} assets flagged`} loading={loading} />
        <StatCard label="Decision records visible" value={recordsCount} subtext="Sealed in ledger" loading={loading} />
      </div>

      <div className="overview-split">
        <SectionCard title="Fleet condition">
          <div className="tbl-wrap">
            <table className="tbl entity-list-tbl">
              <thead>
                <tr>
                  <th>Asset</th>
                  <th>Tenant</th>
                  <th>Type</th>
                  <th>Components</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {loading ? (
                  [0, 1].map((i) => (
                    <tr key={`fc-sk-${i}`}>
                      {[0, 1, 2, 3, 4].map((c) => (
                        <td key={c}>
                          <span className="shimmer-bar shimmer-cell" />
                        </td>
                      ))}
                    </tr>
                  ))
                ) : assets.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="small muted" style={{ padding: '18px 12px', textAlign: 'center' }}>
                      No fleet assets registered.
                    </td>
                  </tr>
                ) : (
                  assets.map((a) => {
                    const isSelected = a.asset_id === effectiveSelectedId;
                    return (
                      <tr
                        key={a.asset_id}
                        className={isSelected ? 'entity-row-selected' : 'entity-row-dimmed'}
                        aria-selected={isSelected}
                        onClick={() => setSelectedAssetId(a.asset_id)}
                      >
                        <td>
                          <b>{a.asset_id}</b>
                        </td>
                        <td>{a.tenant}</td>
                        <td>{a.type}</td>
                        <td>{a.components.join(', ')}</td>
                        <td>
                          <StatusTag label={a.status} tone={toneFor(a.status)} />
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </SectionCard>

        <SectionCard title="Asset register & operator assignments">
          {loading || selectedAsset ? (
            <DataTable
              headers={['Asset ID', 'Tenant', 'Type', 'Components', 'Assigned Operators', 'Status', 'Actions']}
              loading={loading}
              skeletonRows={2}
              rows={
                selectedAsset
                  ? [
                      [
                        <b key={`${selectedAsset.asset_id}-id`}>{selectedAsset.asset_id}</b>,
                        selectedAsset.tenant,
                        selectedAsset.type,
                        selectedAsset.components.join(', '),
                        (selectedAsset.assigned_operators || []).length > 0 ? (
                          <span key={`${selectedAsset.asset_id}-ops`} className="small mono">
                            {(selectedAsset.assigned_operators || []).join(', ')}
                          </span>
                        ) : (
                          <span key={`${selectedAsset.asset_id}-ops`} className="small muted">
                            Unassigned
                          </span>
                        ),
                        <StatusTag
                          key={`${selectedAsset.asset_id}-st`}
                          label={selectedAsset.status}
                          tone={toneFor(selectedAsset.status)}
                        />,
                        <button
                          key={`${selectedAsset.asset_id}-btn`}
                          type="button"
                          className="btn sm"
                          style={{ whiteSpace: 'nowrap' }}
                          onClick={() => setAssignTarget(selectedAsset)}
                        >
                          Assign operators
                        </button>,
                      ],
                    ]
                  : []
              }
            />
          ) : (
            <div className="small muted" style={{ padding: '18px 12px', textAlign: 'center' }}>
              Select an asset from Fleet condition to manage operator assignments.
            </div>
          )}
        </SectionCard>
      </div>

      <SectionCard title="Your workspace">
        <div className="row">
          <div>
            <b>Recorded handover measurements</b>
            <span className="muted">
              What was observed, under which conditions, and which handover decision it supported
            </span>
          </div>
          <a className="link-action" onClick={() => navigate('/yard/baseline')}>
            Review →
          </a>
        </div>
        <div className="row">
          <div>
            <b>Decision records</b>
            <span className="muted">Lotew evaluations for your assets</span>
          </div>
          <a className="link-action" onClick={() => navigate('/yard/records')}>
            Open records →
          </a>
        </div>
      </SectionCard>

      <AssignOperatorsModal
        targetAsset={assignTarget}
        operators={operators}
        onClose={() => setAssignTarget(null)}
        onSaved={load}
      />
    </>
  );
};
