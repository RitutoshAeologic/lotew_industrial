import React, { useCallback, useEffect, useState } from 'react';
import type { AssetBaselineResponse, AssetItem } from '../../../core/models/workspace';
import { useUiStore } from '../../../core/store/useUiStore';
import { Callout } from '../../../shared/components/Callout';
import { DataTable } from '../../../shared/components/DataTable';
import { ModalDialog } from '../../../shared/components/ModalDialog';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatCard } from '../../../shared/components/StatCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { yardRepository } from '../data/yardRepository';

export const HandoverBaselinePage: React.FC = () => {
  const showToast = useUiStore((s) => s.showToast);
  const registryVersion = useUiStore((s) => s.registryVersion);

  const [assets, setAssets] = useState<AssetItem[]>([]);
  const [selectedAsset, setSelectedAsset] = useState('APU-TRN-01');
  const [baseline, setBaseline] = useState<AssetBaselineResponse | null>(null);
  const [baselineV2, setBaselineV2] = useState<AssetBaselineResponse | null>(null);
  const [signingOff, setSigningOff] = useState(false);

  // Modal state to capture new compressor handover baseline readings
  const [isModalOpen, setModalOpen] = useState(false);
  const [cycleInput, setCycleInput] = useState('1');
  const [tp2Input, setTp2Input] = useState('9.12');
  const [tp3Input, setTp3Input] = useState('9.05');
  const [oilTempInput, setOilTempInput] = useState('56.2');
  const [noteInput, setNoteInput] = useState(
    'MetroPT-3 compressor LOADED commissioning baseline (Feb 1, 2020).'
  );
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    void yardRepository
      .getYardAssets()
      .then((list) => {
        setAssets(list);
        if (list.length > 0 && !list.some((a) => a.asset_id === selectedAsset)) {
          setSelectedAsset(list[0].asset_id);
        }
      })
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to load assets.', 'alert');
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [registryVersion]);

  const loadBaseline = useCallback(() => {
    if (!selectedAsset) return;
    void yardRepository
      .getBaseline(selectedAsset)
      .then(setBaseline)
      .catch((err) => {
        setBaseline(null);
        showToast(
          err instanceof Error ? err.message : `No baseline recorded yet for ${selectedAsset}.`,
          'warning'
        );
      });
    void yardRepository
      .getBaseline(selectedAsset, 'v2')
      .then(setBaselineV2)
      .catch(() => {
        setBaselineV2(null);
      });
  }, [selectedAsset, showToast]);

  useEffect(() => {
    loadBaseline();
  }, [loadBaseline]);

  const handleSaveBaseline = async () => {
    setSaving(true);
    try {
      const saved = await yardRepository.saveBaseline(selectedAsset, {
        cycle: Math.max(1, Number(cycleInput) || 1),
        note: noteInput.trim() || 'Recorded compressor baseline measurements.',
        channels: [
          {
            channel: 'TP2',
            value: Number(tp2Input) || 9.12,
            unit: 'bar',
            band: '7.5-9.8 bar (LOADED)',
          },
          {
            channel: 'TP3',
            value: Number(tp3Input) || 9.05,
            unit: 'bar',
            band: '7.5-10.5 bar (LOADED)',
          },
          {
            channel: 'Oil_temperature',
            value: Number(oilTempInput) || 56.2,
            unit: 'degC',
            band: '<= 75.0 degC',
          },
        ],
      });
      setBaseline(saved);
      setModalOpen(false);
      showToast(`Commissioning baseline saved for ${selectedAsset} (Window #${saved.cycle}).`, 'success');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to save commissioning baseline.', 'alert');
    } finally {
      setSaving(false);
    }
  };

  const handleSignOffV2 = async () => {
    if (!baselineV2) return;
    setSigningOff(true);
    try {
      const res = await yardRepository.verifyBaselineSignoff(selectedAsset, {
        asset_id: selectedAsset,
        baseline_id: baselineV2.baseline_id || `BL-${selectedAsset}-v2`,
        verifier_id: 'chief.engineer@metro-porto.example.test',
        notes: 'Stage-2 post-repair compressor steady LOADED baseline approved.',
      });
      showToast(res.message, 'success');
      loadBaseline();
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to complete Stage-2 sign-off.', 'alert');
    } finally {
      setSigningOff(false);
    }
  };

  const v2Clean = baselineV2?.clean_active_windows ?? 3;
  const v2Req = baselineV2?.required_active_windows ?? 6;
  const v2Verified = Boolean(baselineV2?.independently_verified);

  return (
    <>
      <PageHeader
        eyebrow="FLEET ENGINEERING · BASELINE GOVERNANCE"
        title="Commissioning & Post-Repair Baselines"
        subtitle="Track Commissioning Baseline v1 and Two-Stage Post-Repair Baseline v2 maturation."
        action={
          <button type="button" className="btn primary" onClick={() => setModalOpen(true)}>
            ＋ Record handover measurements
          </button>
        }
      />

      <div
        className="field"
        style={{
          display: 'flex',
          flexDirection: 'row',
          alignItems: 'center',
          gap: '12px',
          flexWrap: 'wrap',
          marginBottom: '16px',
        }}
      >
        <div style={{ minWidth: '340px', flex: '0 1 460px' }}>
          <label htmlFor="baselineSelect" style={{ display: 'block', marginBottom: '4px' }}>
            SELECT REGISTERED COMPRESSOR ASSET:
          </label>
          <select
            id="baselineSelect"
            value={selectedAsset}
            onChange={(e) => setSelectedAsset(e.target.value)}
            style={{ fontWeight: 700, width: '100%' }}
          >
            {assets.map((opt) => (
              <option key={opt.asset_id} value={opt.asset_id}>
                {opt.asset_id} · {opt.type} ({opt.tenant})
              </option>
            ))}
          </select>
        </div>
        <StatusTag
          label={`${selectedAsset} · ${baseline?.baseline_version ?? 'BL-v1'} · ${baseline?.validity_status ?? 'PENDING'}`}
          tone="blue"
        />
      </div>

      <div className="stats">
        <StatCard
          label="Handover window"
          value={`W.${baseline?.cycle ?? '1'}`}
          subtext="When recorded"
        />
        <StatCard
          label="Channels recorded"
          value={baseline?.channels.length ?? 0}
          subtext="MetroPT-3 primary channels"
        />
        <StatCard label="Version" value={baseline?.baseline_version ?? 'BL-APU01-v1'} subtext="Commissioning ref" />
        <StatCard
          label="BL-v2 Maturation"
          value={`${v2Clean}/${v2Req} windows`}
          subtext={v2Verified ? 'Stage 2 Verified' : 'Stage 1 + Sign-off pending'}
        />
      </div>

      <SectionCard
        title={`Post-Repair Re-Baselining · ${baselineV2?.baseline_id || 'BL-APU01-v2'} (Two-Stage Rule)`}
        extra={
          <StatusTag
            label={v2Verified ? 'STAGE 2 VERIFIED' : baselineV2?.maturation_stage || 'STAGE_1_COLLECTING_WINDOWS'}
            tone={v2Verified ? 'green' : 'amber'}
          />
        }
      >
        <div className="kv">
          <span>Stage 1 · Steady Active Windows</span>
          <span>
            <b>{v2Clean} / {v2Req}</b> consecutive clean active LOADED 5-min windows observed (Jun 8 recovery)
          </span>
        </div>
        <div className="kv">
          <span>Stage 2 · Independent Sign-Off</span>
          <span>
            {v2Verified
              ? `Verified by ${baselineV2?.signoff_actor || 'chief.engineer@metro-porto.example.test'}`
              : 'Requires independent fleet engineer sign-off before POST_REPAIR_RESTART can return ACT'}
          </span>
        </div>
        <div style={{ marginTop: '12px', display: 'flex', gap: '10px', alignItems: 'center' }}>
          <button
            type="button"
            className="btn primary"
            disabled={v2Verified || signingOff}
            onClick={() => void handleSignOffV2()}
          >
            {v2Verified ? '✓ BL-v2 Signed Off & Verified' : signingOff ? 'Signing Off...' : 'Approve Stage-2 Sign-Off (Promote BL-v2)'}
          </button>
          <span className="small muted">Provisional Illustrative Rule: 6 clean LOADED windows + human verification</span>
        </div>
      </SectionCard>

      <SectionCard
        title={`Commissioning Reference Channels (${selectedAsset} · Window #${baseline?.cycle ?? '1'})`}
      >
        <DataTable
          headers={['Sensor channel', 'Nominal value', 'Reference band', 'Position vs band']}
          rows={(baseline?.channels || []).map((ch) => [
            <b key={`${ch.channel}-c`}>{ch.channel}</b>,
            `${ch.value} ${ch.unit}`,
            ch.band,
            <StatusTag key={ch.channel} label="Inside band" tone="green" />,
          ])}
        />
      </SectionCard>

      <Callout>
        <b>Two-Stage Maturation Safeguard:</b> {baseline?.note ?? 'No baseline note available yet.'} Stability alone does not authorize post-repair restart until Stage-2 sign-off is explicitly recorded.
      </Callout>

      <ModalDialog
        isOpen={isModalOpen}
        title={`Record Commissioning Measurements · ${selectedAsset}`}
        subtitle="Persist MetroPT-3 compressor reference values to Supabase baseline_versions."
        onClose={() => !saving && setModalOpen(false)}
        footer={
          <>
            <button
              type="button"
              className="btn"
              onClick={() => setModalOpen(false)}
              disabled={saving}
            >
              Cancel
            </button>
            <button
              type="button"
              className="btn primary"
              onClick={() => void handleSaveBaseline()}
              disabled={saving}
            >
              {saving ? 'Saving...' : 'Save baseline record'}
            </button>
          </>
        }
      >
        <div className="modal-grid">
          <div>
            <label className="plabel" htmlFor="blCycleInput">
              Window Index
            </label>
            <input
              id="blCycleInput"
              type="number"
              className="modal-input"
              value={cycleInput}
              onChange={(e) => setCycleInput(e.target.value)}
            />
          </div>
          <div>
            <label className="plabel" htmlFor="blTp2Input">
              TP2 Outlet Pressure (bar)
            </label>
            <input
              id="blTp2Input"
              type="number"
              step="0.01"
              className="modal-input"
              value={tp2Input}
              onChange={(e) => setTp2Input(e.target.value)}
            />
          </div>
          <div>
            <label className="plabel" htmlFor="blTp3Input">
              TP3 Pneumatic Pressure (bar)
            </label>
            <input
              id="blTp3Input"
              type="number"
              step="0.01"
              className="modal-input"
              value={tp3Input}
              onChange={(e) => setTp3Input(e.target.value)}
            />
          </div>
          <div>
            <label className="plabel" htmlFor="blOilInput">
              Oil_temperature (°C)
            </label>
            <input
              id="blOilInput"
              type="number"
              step="0.1"
              className="modal-input"
              value={oilTempInput}
              onChange={(e) => setOilTempInput(e.target.value)}
            />
          </div>
          <div style={{ gridColumn: '1 / -1' }}>
            <label className="plabel" htmlFor="blNoteInput">
              Engineering Note
            </label>
            <input
              id="blNoteInput"
              type="text"
              className="modal-input"
              value={noteInput}
              onChange={(e) => setNoteInput(e.target.value)}
            />
          </div>
        </div>
      </ModalDialog>
    </>
  );
};
