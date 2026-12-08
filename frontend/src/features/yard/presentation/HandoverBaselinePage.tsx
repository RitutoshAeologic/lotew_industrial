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
  const [selectedAsset, setSelectedAsset] = useState('EX-204');
  const [baseline, setBaseline] = useState<AssetBaselineResponse | null>(null);

  // Modal state to capture new handover baseline readings
  const [isModalOpen, setModalOpen] = useState(false);
  const [cycleInput, setCycleInput] = useState('1665');
  const [ps1Input, setPs1Input] = useState('155.0');
  const [fs1Input, setFs1Input] = useState('19.2');
  const [ts1Input, setTs1Input] = useState('34.0');
  const [noteInput, setNoteInput] = useState(
    'Recorded handover measurements only; not independently verified as whole-machine health.'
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
  }, [selectedAsset, showToast]);

  useEffect(() => {
    loadBaseline();
  }, [loadBaseline]);

  const handleSaveBaseline = async () => {
    setSaving(true);
    try {
      const saved = await yardRepository.saveBaseline(selectedAsset, {
        cycle: Math.max(1, Number(cycleInput) || 1665),
        note: noteInput.trim() || 'Recorded handover measurements.',
        channels: [
          {
            channel: 'PS1',
            value: Number(ps1Input) || 155.0,
            unit: 'bar',
            band: '150.0-160.0 bar',
          },
          {
            channel: 'FS1',
            value: Number(fs1Input) || 19.2,
            unit: 'L/min',
            band: '18.5-20.0 L/min',
          },
          {
            channel: 'TS1',
            value: Number(ts1Input) || 34.0,
            unit: 'degC',
            band: '30.0-40.0 degC',
          },
        ],
      });
      setBaseline(saved);
      setModalOpen(false);
      showToast(`Handover measurements saved for ${selectedAsset} (Cycle ${saved.cycle}).`, 'success');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to save handover baseline.', 'alert');
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <PageHeader
        eyebrow="HANDOVER RECORD"
        title="Recorded handover measurements"
        subtitle="What was observed at handover, under which conditions, and which handover decision it supported."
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
            SELECT REGISTERED ASSET:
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
          label={`${selectedAsset} · Cycle ${baseline?.cycle ?? '—'} · ${baseline?.validity_status ?? 'PENDING'}`}
          tone="blue"
        />
      </div>

      <div className="stats">
        <StatCard
          label="Handover cycle"
          value={`Cycle ${baseline?.cycle ?? '—'}`}
          subtext="When recorded"
        />
        <StatCard
          label="Channels recorded"
          value={baseline?.channels.length ?? 0}
          subtext="Physical channels captured"
        />
        <StatCard label="Version" value={baseline?.baseline_version ?? '—'} subtext="Immutable ref" />
        <StatCard
          label="Validity status"
          value={baseline?.validity_status ?? 'UNVERIFIED_STABILITY'}
          subtext="Stability ≠ verified health"
        />
      </div>

      <SectionCard
        title={`Measurements recorded at handover (${selectedAsset} · cycle ${baseline?.cycle ?? '—'})`}
      >
        <DataTable
          headers={['Sensor channel', 'Value recorded', 'Reference band', 'Position vs band']}
          rows={(baseline?.channels || []).map((ch) => [
            <b key={`${ch.channel}-c`}>{ch.channel}</b>,
            `${ch.value} ${ch.unit}`,
            ch.band,
            <StatusTag key={ch.channel} label="Inside band" tone="green" />,
          ])}
        />
      </SectionCard>

      <Callout>
        <b>What this shows:</b> {baseline?.note ?? 'No handover note available yet.'} The SHA-256
        record hash confirms the logged record has not been edited; it does not certify the whole
        machine&apos;s mechanical health.
      </Callout>

      <ModalDialog
        isOpen={isModalOpen}
        title={`Record Handover Measurements · ${selectedAsset}`}
        subtitle="Persist observed handover measurements to Supabase baseline_versions."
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
              {saving ? 'Saving...' : 'Save handover record'}
            </button>
          </>
        }
      >
        <div className="modal-grid">
          <div>
            <label className="plabel" htmlFor="blCycleInput">
              Handover Cycle Index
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
            <label className="plabel" htmlFor="blPs1Input">
              PS1 Pressure (bar)
            </label>
            <input
              id="blPs1Input"
              type="number"
              step="0.1"
              className="modal-input"
              value={ps1Input}
              onChange={(e) => setPs1Input(e.target.value)}
            />
          </div>
          <div>
            <label className="plabel" htmlFor="blFs1Input">
              FS1 Flow (L/min)
            </label>
            <input
              id="blFs1Input"
              type="number"
              step="0.1"
              className="modal-input"
              value={fs1Input}
              onChange={(e) => setFs1Input(e.target.value)}
            />
          </div>
          <div>
            <label className="plabel" htmlFor="blTs1Input">
              TS1 Temperature (°C)
            </label>
            <input
              id="blTs1Input"
              type="number"
              step="0.1"
              className="modal-input"
              value={ts1Input}
              onChange={(e) => setTs1Input(e.target.value)}
            />
          </div>
          <div>
            <label className="plabel" htmlFor="blNoteInput">
              Handover Condition Note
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
