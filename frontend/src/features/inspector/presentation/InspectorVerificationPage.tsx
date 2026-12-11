import React, { useEffect, useState } from 'react';
import type { AssetItem } from '../../../core/models/workspace';
import { getErrorMessage } from '../../../core/network/networkException';
import { apiClient } from '../../../core/network/apiClient';
import { API_ENDPOINTS } from '../../../core/network/apiEndpoints';
import { useAuthStore } from '../../../core/store/useAuthStore';
import { useUiStore } from '../../../core/store/useUiStore';
import { StatCard } from '../../../shared/components/StatCard';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatusTag } from '../../../shared/components/StatusTag';

const FALLBACK_ASSETS: Array<{ asset_id: string; type: string }> = [
  { asset_id: 'APU-TRN-01', type: 'Rotary Screw Air Compressor (APU)' },
  { asset_id: 'APU-TRN-02', type: 'Rotary Screw Air Compressor (APU)' },
  { asset_id: 'APU-TRN-03', type: 'Rotary Screw Air Compressor (APU)' },
  { asset_id: 'APU-TRN-04', type: 'Rotary Screw Air Compressor (APU)' },
];

interface BaselineState {
  asset_id: string;
  baseline_id: string;
  baseline_version?: string;
  validity_status?: string;
  maturation_stage?: string;
  clean_active_windows?: number;
  required_active_windows?: number;
  independently_verified?: boolean;
  signoff_actor?: string | null;
  note?: string;
}

export const InspectorVerificationPage: React.FC = () => {
  const user = useAuthStore((s) => s.user);
  const showToast = useUiStore((s) => s.showToast);

  const [assets, setAssets] = useState<Array<{ asset_id: string; type: string }>>(FALLBACK_ASSETS);
  const [assetId, setAssetId] = useState('APU-TRN-01');
  const [baseline, setBaseline] = useState<BaselineState | null>(null);
  const [notes, setNotes] = useState(
    'Independent physical inspection completed at Line 3 depot: pneumatic seal, drain valve seat, and oil sump verified.'
  );
  const [submitting, setSubmitting] = useState(false);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    void apiClient
      .get<AssetItem[]>(API_ENDPOINTS.assets)
      .then((res) => {
        if (Array.isArray(res.data) && res.data.length > 0) {
          setAssets(res.data);
          setAssetId((prev) =>
            res.data.some((a) => a.asset_id === prev) ? prev : res.data[0].asset_id
          );
        }
      })
      .catch(() => {});
  }, []);

  const loadBaseline = async (targetAsset: string) => {
    setLoading(true);
    try {
      const { data } = await apiClient.get<BaselineState>(
        `${API_ENDPOINTS.assetBaseline(targetAsset)}?version=v2`
      );
      setBaseline(data);
    } catch {
      setBaseline(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadBaseline(assetId);
  }, [assetId]);

  const handleSignOff = async (approve: boolean) => {
    setSubmitting(true);
    try {
      const { data } = await apiClient.post(API_ENDPOINTS.assetBaselineSignoff(assetId), {
        baseline_id: baseline?.baseline_id || 'BL-APU01-v2',
        verifier_id: user?.email || 'inspector@metro-porto.example.test',
        approve,
        notes,
      });
      showToast(data?.message || `Sign-off submitted (${data?.validity_status}).`);
      await loadBaseline(assetId);
    } catch (err) {
      showToast(getErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  const cleanWin = baseline?.clean_active_windows ?? 0;
  const reqWin = baseline?.required_active_windows ?? 6;

  return (
    <>
      <PageHeader
        eyebrow="INDEPENDENT QA VERIFICATION"
        title="Independent QA Verification & Post-Repair Sign-Off"
        subtitle="Inspect physical compressor condition and issue Stage-2 BL-v2 verification using a distinct inspector provenance group."
        action={
          <span className="pill green">
            Inspector: {user?.email || 'independent-qa'}
          </span>
        }
      />

      <div className="stats">
        <StatCard label="Target Unit" value={assetId} subtext="Active Stage-2 candidate" />
        <StatCard
          label="Stage 1 Clean Windows"
          value={`${cleanWin} / ${reqWin}`}
          subtext="Consecutive LOADED 5-min windows"
          loading={loading}
        />
        <StatCard
          label="Stage 2 Human Sign-Off"
          value={baseline?.independently_verified ? 'VERIFIED' : 'PENDING'}
          subtext={baseline?.signoff_actor || 'Awaiting inspector'}
          loading={loading}
        />
        <StatCard
          label="Validity Status"
          value={baseline?.validity_status || 'UNVERIFIED_STABILITY'}
          subtext={baseline?.maturation_stage || 'STAGE_1_COLLECTING_WINDOWS'}
          loading={loading}
        />
      </div>

      <div className="split balanced">
        <SectionCard title="Select Asset Baseline">
          <div className="field">
            <label htmlFor="inspectorAssetSelect">Asset unit</label>
            <select
              id="inspectorAssetSelect"
              value={assetId}
              onChange={(e) => setAssetId(e.target.value)}
            >
              {assets.map((a) => (
                <option key={a.asset_id} value={a.asset_id}>
                  {a.asset_id} · {a.type}
                </option>
              ))}
            </select>
          </div>
          {baseline ? (
            <div style={{ marginTop: 12, display: 'grid', gap: 8 }}>
              <div className="small">
                Baseline ID: <span className="mono">{baseline.baseline_id}</span>
              </div>
              <div>
                <StatusTag
                  label={baseline.validity_status || 'UNVERIFIED_STABILITY'}
                  tone={baseline.validity_status === 'VERIFIED' ? 'green' : 'amber'}
                />
              </div>
              <div className="small muted">{baseline.note}</div>
            </div>
          ) : null}
        </SectionCard>

        <SectionCard title="Submit Independent Physical Inspection & Sign-Off">
          <div className="field">
            <label htmlFor="inspectorNotes">Independent physical inspection finding</label>
            <textarea
              id="inspectorNotes"
              rows={4}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          </div>
          <div className="small muted" style={{ marginTop: 6 }}>
            Provenance group stamped automatically: <span className="mono">INDEPENDENT_QA_INSPECTOR</span>
          </div>
          <div style={{ display: 'flex', gap: 10, marginTop: 14 }}>
            <button
              type="button"
              className="btn primary"
              disabled={submitting}
              onClick={() => void handleSignOff(true)}
            >
              Approve Stage-2 Verification
            </button>
            <button
              type="button"
              className="btn red"
              disabled={submitting}
              onClick={() => void handleSignOff(false)}
            >
              Mark Review Required
            </button>
          </div>
        </SectionCard>
      </div>
    </>
  );
};
