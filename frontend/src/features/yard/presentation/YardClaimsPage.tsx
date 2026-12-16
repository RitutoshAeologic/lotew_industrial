import React, { useCallback, useEffect, useState } from 'react';
import type { AssetItem, ClaimItem, InsurerAccountItem } from '../../../core/models/workspace';
import { useUiStore } from '../../../core/store/useUiStore';
import { DataTable } from '../../../shared/components/DataTable';
import { ModalDialog } from '../../../shared/components/ModalDialog';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { SelectField } from '../../../shared/components/SelectField';
import { StatusTag } from '../../../shared/components/StatusTag';
import { yardRepository } from '../data/yardRepository';

const parseUtcDatetimeLocal = (value: string): Date | null => {
  const trimmed = value.trim();
  if (!trimmed) return null;
  const isoCandidate = /(?:Z|[+-]\d{2}:\d{2})$/i.test(trimmed) ? trimmed : `${trimmed}Z`;
  const parsed = new Date(isoCandidate);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
};

const getMaxUtcDateTimeLocal = (): string => new Date().toISOString().slice(0, 16);

export const YardClaimsPage: React.FC = () => {
  const showToast = useUiStore((s) => s.showToast);
  const registryVersion = useUiStore((s) => s.registryVersion);

  const [claims, setClaims] = useState<ClaimItem[]>([]);
  const [assets, setAssets] = useState<AssetItem[]>([]);
  const [insurerAccounts, setInsurerAccounts] = useState<InsurerAccountItem[]>([]);

  // Modal state for submitting a damage claim
  const [isModalOpen, setModalOpen] = useState(false);
  const [assetId, setAssetId] = useState('APU-TRN-01');
  const [componentName, setComponentName] = useState('Dryer Valve / Pneumatic Air Leak Assembly');
  const [amountUsd, setAmountUsd] = useState('4500');
  const [incidentStart, setIncidentStart] = useState('2020-04-18T00:00');
  const [incidentEnd, setIncidentEnd] = useState('2020-04-18T23:59');
  const [selectedInsurerEmail, setSelectedInsurerEmail] = useState('');
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [loading, setLoading] = useState(true);

  const load = useCallback(() => {
    setLoading(true);
    void Promise.all([
      yardRepository.getClaims(),
      yardRepository.getYardAssets(),
      yardRepository.getInsurerAccounts().catch(() => []),
    ])
      .then(([cs, as, insAccountList]) => {
        setClaims(cs);
        setAssets(as);
        setInsurerAccounts(insAccountList);
        if (as.length > 0 && !as.some((a) => a.asset_id === assetId)) {
          setAssetId(as[0].asset_id);
        }
        if (
          insAccountList.length > 0 &&
          !insAccountList.some((a) => a.email === selectedInsurerEmail)
        ) {
          setSelectedInsurerEmail(insAccountList[0].email);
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

    const acct = insurerAccounts.find((a) => a.email === selectedInsurerEmail);
    if (!acct) {
      setFormError('Select an available Insurer Account to assign this claim.');
      return;
    }

    const startDt = parseUtcDatetimeLocal(incidentStart);
    const endDt = parseUtcDatetimeLocal(incidentEnd);
    if (!startDt || !endDt) {
      setFormError('Select valid Incident Start (UTC) and Incident End (UTC) timestamps.');
      return;
    }
    const maxAllowedMs = Date.now() + 60_000;
    if (startDt.getTime() > maxAllowedMs || endDt.getTime() > maxAllowedMs) {
      setFormError('Incident Start (UTC) and Incident End (UTC) cannot be in the future.');
      return;
    }
    if (endDt.getTime() < startDt.getTime()) {
      setFormError('Incident End (UTC) cannot be earlier than Incident Start (UTC).');
      return;
    }

    setSubmitting(true);
    try {
      const selectedAsset = assets.find((a) => a.asset_id === assetId.trim());
      const created = await yardRepository.createClaim({
        asset_id: assetId.trim(),
        rental_party: selectedAsset?.tenant || selectedAsset?.tenant_id || 'Metro do Porto — Fleet Engineering',
        component_name: componentName.trim(),
        amount_demo_usd: parsedAmount,
        incident_start_time: startDt.toISOString(),
        incident_end_time: endDt.toISOString(),
        lead_in_hours: 24,
        assigned_insurer_id: acct.insurer_org_id,
        assigned_insurer_name: acct.name,
        assigned_reviewer_email: acct.email,
        baseline_id: 'BL-APU01-v1',
        replay_scope: 'CLAIM_WINDOW_ONLY',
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

  const maxUtcDateTime = getMaxUtcDateTimeLocal();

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
            <SelectField
              id="claimAssetSelect"
              value={assetId}
              options={assets.map((a) => ({
                value: a.asset_id,
                label: `${a.asset_id} · ${a.type} (${a.tenant})`,
              }))}
              onChange={(val) => setAssetId(val)}
              placeholder="Select an asset"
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
            <label className="plabel" htmlFor="claimInsurerAccountSelect">
              Assign to Insurer Account *
            </label>
            <SelectField
              id="claimInsurerAccountSelect"
              value={selectedInsurerEmail}
              options={insurerAccounts.map((acct) => ({
                value: acct.email,
                label: `${acct.name} (${acct.email})`,
              }))}
              onChange={(val) => {
                setSelectedInsurerEmail(val);
                if (formError) setFormError(null);
              }}
              placeholder="No active insurer accounts available"
            />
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
              max={incidentEnd && incidentEnd < maxUtcDateTime ? incidentEnd : maxUtcDateTime}
              onChange={(e) => {
                setIncidentStart(e.target.value);
                if (formError) setFormError(null);
              }}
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
              min={incidentStart || undefined}
              max={maxUtcDateTime}
              onChange={(e) => {
                setIncidentEnd(e.target.value);
                if (formError) setFormError(null);
              }}
            />
          </div>
          {formError ? <div className="form-error">{formError}</div> : null}
        </div>
      </ModalDialog>
    </>
  );
};
