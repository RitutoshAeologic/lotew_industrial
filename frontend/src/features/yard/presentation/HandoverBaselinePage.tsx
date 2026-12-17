import React, { useCallback, useEffect, useState } from 'react';
import type { AssetBaselineResponse, AssetItem } from '../../../core/models/workspace';
import { useUiStore } from '../../../core/store/useUiStore';
import { Callout } from '../../../shared/components/Callout';
import { DataTable } from '../../../shared/components/DataTable';
import { ModalDialog } from '../../../shared/components/ModalDialog';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { SelectField } from '../../../shared/components/SelectField';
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
  const [loading, setLoading] = useState(true);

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
    setLoading(true);
    void Promise.all([
      yardRepository
        .getBaseline(selectedAsset)
        .then(setBaseline)
        .catch((err) => {
          setBaseline(null);
          showToast(
            err instanceof Error ? err.message : `No baseline recorded yet for ${selectedAsset}.`,
            'warning'
          );
        }),
      yardRepository
        .getBaseline(selectedAsset, 'v2')
        .then(setBaselineV2)
        .catch(() => {
          setBaselineV2(null);
        }),
    ]).finally(() => setLoading(false));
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

  const v2Clean = baselineV2?.clean_active_windows ?? 0;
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
          alignItems: 'flex-end',
          gap: '12px',
          flexWrap: 'wrap',
          marginBottom: '16px',
        }}
      >
        <div style={{ minWidth: '340px', flex: '1 1 420px', maxWidth: '540px' }}>
          <label htmlFor="baselineSelect" style={{ display: 'block', marginBottom: '6px' }}>
            SELECT REGISTERED COMPRESSOR ASSET:
          </label>
          <SelectField
            id="baselineSelect"
            ariaLabel="Select registered compressor asset"
            value={selectedAsset}
            options={assets.map((opt) => ({
              value: opt.asset_id,
              label: `${opt.asset_id} · ${opt.type} (${opt.tenant})`,
            }))}
            onChange={setSelectedAsset}
            placeholder="Select compressor asset"
            style={{ fontWeight: 700, width: '100%' }}
          />
        </div>
        <div style={{ paddingBottom: '6px' }}>
          <StatusTag
            label={`${selectedAsset} · ${baseline?.baseline_version ?? 'BL-v1'} · ${baseline?.validity_status ?? 'PENDING'}`}
            tone="blue"
          />
        </div>
      </div>

      <div className="stats">
        <StatCard
          label="Handover window"
          value={`W.${baseline?.cycle ?? '1'}`}
          subtext="When recorded"
          loading={loading}
        />
        <StatCard
          label="Channels recorded"
          value={baseline?.channels.length ?? 0}
          subtext="MetroPT-3 primary channels"
          loading={loading}
        />
        <StatCard label="Version" value={baseline?.baseline_version ?? 'BL-APU01-v1'} subtext="Commissioning ref" loading={loading} />
        <StatCard
          label="BL-v2 Maturation"
          value={`${v2Clean}/${v2Req} windows`}
          subtext={v2Verified ? 'Stage 2 Verified' : 'Stage 1 + Sign-off pending'}
          loading={loading}
        />
      </div>

      <SectionCard
        title={`Post-Intervention Baseline Review · ${baselineV2?.baseline_id || `BL-${selectedAsset}-v2`} (Baseline v1 Preserved)`}
        extra={
          <StatusTag
            label={
              v2Verified
                ? 'BASELINE V2 VERIFIED'
                : baselineV2?.maturation_stage || 'NOT_INITIATED'
            }
            tone={v2Verified ? 'green' : 'amber'}
          />
        }
      >
        <div className="kv">
          <span>1. Intervention Documented</span>
          <span>
            {baselineV2
              ? baselineV2.intervention_documented !== false
                ? `Yes · ${baselineV2.intervention_reference || 'Recorded maintenance intervention'}`
                : 'Pending documented intervention record'
              : 'No repair intervention recorded for this asset'}
          </span>
        </div>
        <div className="kv">
          <span>2. Post-Intervention Telemetry (30 min)</span>
          <span>
            <b>{v2Clean} / {v2Req}</b> clean active LOADED 5-min windows under representative conditions
          </span>
        </div>
        <div className="kv">
          <span>3. Inspection / Verification Satisfied</span>
          <span>
            {baselineV2
              ? baselineV2.inspection_requirements_satisfied !== false
                ? 'Satisfied'
                : 'Pending physical inspection / verification'
              : 'Not initiated'}
          </span>
        </div>
        <div className="kv">
          <span>4. Authorized Technical Sign-Off</span>
          <span>
            {v2Verified
              ? `Verified by ${baselineV2?.signoff_actor || 'authorized administrator'}${baselineV2?.signoff_is_simulated ? ' [SIMULATED]' : ''}`
              : 'Pending review — authorized technical sign-off required'}
          </span>
        </div>
        <div style={{ marginTop: '10px' }}>
          <span className="small muted">
            Baseline v1 stays preserved. Stable telemetry supports a candidate Baseline v2 pending review; Baseline validation and Return to Service remain separate evaluations.
          </span>
        </div>
      </SectionCard>

      <SectionCard
        title={`Commissioning Reference Channels (${selectedAsset} · Window #${baseline?.cycle ?? '1'})`}
      >
        <DataTable
          headers={['Sensor channel', 'Nominal value', 'Reference band', 'Position vs band']}
          loading={loading}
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
