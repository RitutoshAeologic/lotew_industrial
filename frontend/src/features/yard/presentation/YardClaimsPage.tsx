import React, { useCallback, useEffect, useState } from 'react';
import type { InsurerOrg } from '../../../core/models/authority';
import type { AssetItem, ClaimItem, UserItem } from '../../../core/models/workspace';
import { apiClient } from '../../../core/network/apiClient';
import { API_ENDPOINTS } from '../../../core/network/apiEndpoints';
import { useUiStore } from '../../../core/store/useUiStore';
import { DataTable } from '../../../shared/components/DataTable';
import { ModalDialog } from '../../../shared/components/ModalDialog';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { yardRepository } from '../data/yardRepository';

export const YardClaimsPage: React.FC = () => {
  const showToast = useUiStore((s) => s.showToast);
  const registryVersion = useUiStore((s) => s.registryVersion);

  const [claims, setClaims] = useState<ClaimItem[]>([]);
  const [assets, setAssets] = useState<AssetItem[]>([]);
  const [insurers, setInsurers] = useState<InsurerOrg[]>([]);
  const [insurerUsers, setInsurerUsers] = useState<UserItem[]>([]);

  // Modal state for submitting a damage claim
  const [isModalOpen, setModalOpen] = useState(false);
  const [assetId, setAssetId] = useState('APU-TRN-01');
  const [rentalParty, setRentalParty] = useState('Metro do Porto — Line 3 Fleet');
  const [componentName, setComponentName] = useState('Dryer Valve / Pneumatic Air Leak Assembly');
  const [amountUsd, setAmountUsd] = useState('4500');
  const [incidentStart, setIncidentStart] = useState('2020-04-18T00:00');
  const [incidentEnd, setIncidentEnd] = useState('2020-04-18T23:59');
  const [assignedInsurerId, setAssignedInsurerId] = useState('INS-METRO-01');
  const [assignedReviewerEmail, setAssignedReviewerEmail] = useState('');
  const [replayScope, setReplayScope] = useState('CLAIM_WINDOW_ONLY');
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [loading, setLoading] = useState(true);

  const load = useCallback(() => {
    setLoading(true);
    void Promise.all([
      yardRepository.getClaims(),
      yardRepository.getYardAssets(),
      apiClient.get<InsurerOrg[]>(API_ENDPOINTS.insurers).then((r) => r.data).catch(() => []),
      apiClient.get<UserItem[]>(API_ENDPOINTS.users).then((r) => r.data).catch(() => []),
    ])
      .then(([cs, as, insList, userList]) => {
        setClaims(cs);
        setAssets(as);
        setInsurers(insList);
        setInsurerUsers(userList.filter((u) => u.role === 'insurer'));
        if (as.length > 0 && !as.some((a) => a.asset_id === assetId)) {
          setAssetId(as[0].asset_id);
        }
        if (insList.length > 0 && !insList.some((i) => i.insurer_org_id === assignedInsurerId)) {
          setAssignedInsurerId(insList[0].insurer_org_id);
        }
      })
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to load damage claims.', 'alert');
      })
      .finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [showToast]);

  useEffect(() => {
    load();
  }, [load, registryVersion]);

  const openModal = () => {
    setFormError(null);
    setComponentName('Dryer Valve / Pneumatic Air Leak Assembly');
    setAmountUsd('4500');
    setModalOpen(true);
  };

  const handleSubmit = async () => {
    if (!assetId.trim() || !componentName.trim()) {
      setFormError('Asset ID and Damaged Component are required.');
      showToast('Please complete all required claim fields.', 'warning');
      return;
    }
    const parsedAmount = Number(amountUsd);
    if (!Number.isFinite(parsedAmount) || parsedAmount <= 0) {
      setFormError('Enter a valid positive amount.');
      return;
    }

    setSubmitting(true);
    try {
      const insObj = insurers.find((i) => i.insurer_org_id === assignedInsurerId);
      const created = await yardRepository.createClaim({
        asset_id: assetId.trim(),
        rental_party: rentalParty.trim() || 'Metro do Porto — Line 3 Fleet',
        component_name: componentName.trim(),
        amount_demo_usd: parsedAmount,
        incident_start_time: new Date(incidentStart).toISOString(),
        incident_end_time: new Date(incidentEnd).toISOString(),
        lead_in_hours: 24,
        assigned_insurer_id: assignedInsurerId,
        assigned_insurer_name: insObj?.name || assignedInsurerId,
        assigned_reviewer_email: assignedReviewerEmail || undefined,
        baseline_id: 'BL-APU01-v1',
        replay_scope: replayScope,
      });
      setModalOpen(false);
      showToast(`Claim ${created.claim_id} submitted for ${created.asset_id}.`, 'success');
      load();
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to submit claim.', 'alert');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <>
      <PageHeader
        eyebrow="FLEET ENGINEERING · CLAIMS"
        title="Damage claims"
        subtitle="Track damage or equipment-failure claims you have submitted. Claim outcomes are the insurer's own decisions."
        action={
          <button type="button" className="btn primary" onClick={openModal}>
            ＋ New claim
          </button>
        }
      />

      <SectionCard title="Claims portfolio">
        <DataTable
          loading={loading}
          skeletonRows={3}
          headers={[
            'Claim ID',
            'Asset',
            'Incident Window',
            'Assigned Insurer',
            'Component',
            'Amount (USD)',
            'Status',
          ]}
          rows={claims.map((c) => [
            <span key={`${c.claim_id}-id`} className="hash-cell">
              {c.claim_id}
            </span>,
            <b key={`${c.claim_id}-a`}>{c.asset_id}</b>,
            <span key={`${c.claim_id}-w`} className="small mono">
              {c.incident_start_time ? c.incident_start_time.slice(0, 10) : '—'} →{' '}
              {c.incident_end_time ? c.incident_end_time.slice(0, 10) : '—'}
            </span>,
            c.assigned_insurer_name || c.assigned_insurer_id || 'Unassigned',
            c.component,
            `$${c.amount_demo_usd.toLocaleString()}`,
            <StatusTag key={c.claim_id} label={c.status} tone="amber" />,
          ])}
        />
      </SectionCard>

      <ModalDialog
        isOpen={isModalOpen}
        title="Submit Damage Claim"
        subtitle="Record a new claim dossier linked to an asset in Supabase."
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
              {submitting ? 'Submitting...' : 'Submit claim'}
            </button>
          </>
        }
      >
        <div className="modal-grid">
          <div>
            <label className="plabel" htmlFor="claimAssetSelect">
              Asset ID *
            </label>
            <select
              id="claimAssetSelect"
              className="modal-select"
              value={assetId}
              onChange={(e) => setAssetId(e.target.value)}
            >
              {assets.map((a) => (
                <option key={a.asset_id} value={a.asset_id}>
                  {a.asset_id} · {a.type} ({a.tenant})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="plabel" htmlFor="claimPartyInput">
              Rental Party / Contractor *
            </label>
            <input
              id="claimPartyInput"
              type="text"
              className="modal-input"
              value={rentalParty}
              onChange={(e) => setRentalParty(e.target.value)}
            />
          </div>
          <div>
            <label className="plabel" htmlFor="claimComponentInput">
              Damaged Component *
            </label>
            <input
              id="claimComponentInput"
              type="text"
              className="modal-input"
              value={componentName}
              onChange={(e) => {
                setComponentName(e.target.value);
                if (formError) setFormError(null);
              }}
            />
          </div>
          <div>
            <label className="plabel" htmlFor="claimAmountInput">
              Estimated Amount (USD) *
            </label>
            <input
              id="claimAmountInput"
              type="number"
              min={1}
              className="modal-input"
              value={amountUsd}
              onChange={(e) => {
                setAmountUsd(e.target.value);
                if (formError) setFormError(null);
              }}
            />
          </div>
          <div>
            <label className="plabel" htmlFor="claimInsurerSelect">
              Assigned Insurer Organization *
            </label>
            <select
              id="claimInsurerSelect"
              className="modal-select"
              value={assignedInsurerId}
              onChange={(e) => {
                setAssignedInsurerId(e.target.value);
                setAssignedReviewerEmail('');
              }}
            >
              {(insurers.length > 0
                ? insurers
                : [
                    { insurer_org_id: 'INS-METRO-01', name: 'Transit Equipment Insurer', industry: 'Equipment Insurance', status: 'ACTIVE' },
                    { insurer_org_id: 'INS-IBERIA-02', name: 'Iberian Rail Underwriters', industry: 'Rail', status: 'ACTIVE' },
                    { insurer_org_id: 'INS-EURO-03', name: 'EuroTransit Risk Assurance', industry: 'Assurance', status: 'ACTIVE' },
                  ]
              ).map((ins) => (
                <option key={ins.insurer_org_id} value={ins.insurer_org_id}>
                  {ins.name} ({ins.insurer_org_id})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="plabel" htmlFor="claimReviewerSelect">
              Specific Reviewer (Optional)
            </label>
            <select
              id="claimReviewerSelect"
              className="modal-select"
              value={assignedReviewerEmail}
              onChange={(e) => setAssignedReviewerEmail(e.target.value)}
            >
              <option value="">All reviewers in {assignedInsurerId}</option>
              {insurerUsers
                .filter((u) => (u.insurer_org_id || u.tenant_id) === assignedInsurerId)
                .map((u) => (
                  <option key={u.email} value={u.email}>
                    {u.name} ({u.email}) · {u.status}
                  </option>
                ))}
            </select>
          </div>
          <div>
            <label className="plabel" htmlFor="claimReplayScopeSelect">
              Insurer Replay Access Scope
            </label>
            <select
              id="claimReplayScopeSelect"
              className="modal-select"
              value={replayScope}
              onChange={(e) => setReplayScope(e.target.value)}
            >
              <option value="CLAIM_WINDOW_ONLY">Claim Window Only (Incident + 24h lead-in)</option>
              <option value="FULL_ASSET_HISTORY">Full Asset Telemetry History</option>
            </select>
          </div>
          <div>
            <label className="plabel" htmlFor="claimStartInput">
              Incident Start (UTC) *
            </label>
            <input
              id="claimStartInput"
              type="datetime-local"
              className="modal-input"
              value={incidentStart}
              onChange={(e) => setIncidentStart(e.target.value)}
            />
          </div>
          <div>
            <label className="plabel" htmlFor="claimEndInput">
              Incident End (UTC) *
            </label>
            <input
              id="claimEndInput"
              type="datetime-local"
              className="modal-input"
              value={incidentEnd}
              onChange={(e) => setIncidentEnd(e.target.value)}
            />
          </div>
          {formError ? <div className="form-error">{formError}</div> : null}
        </div>
      </ModalDialog>
    </>
  );
};
