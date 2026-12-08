import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { APP_COLORS } from '../../../core/constants/appColors';
import { DEMO_TELEMETRY_BY_ASSET } from '../../../core/data/demoFixtures';
import type { AssetItem } from '../../../core/models/workspace';
import { useOperatorStore } from '../../../core/store/useOperatorStore';
import { useUiStore } from '../../../core/store/useUiStore';
import { Callout } from '../../../shared/components/Callout';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatCard } from '../../../shared/components/StatCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { TrendChartSvg } from '../../../shared/components/TrendChartSvg';
import { adminRepository } from '../../admin/data/adminRepository';
import { operatorRepository } from '../data/operatorRepository';
import { AlertPanel } from './AlertPanel';
import { LiveEvaluationPanel } from './LiveEvaluationPanel';

let alertNotifiedOnEntry = false;

export const LiveFleetPage: React.FC = () => {
  const navigate = useNavigate();
  const showToast = useUiStore((s) => s.showToast);
  const registryVersion = useUiStore((s) => s.registryVersion);

  const liveSelectedAsset = useOperatorStore((s) => s.liveSelectedAsset);
  const setLiveSelectedAsset = useOperatorStore((s) => s.setLiveSelectedAsset);
  const opState = useOperatorStore((s) => s.opState);
  const engineFailure = useOperatorStore((s) => s.engineFailure);
  const telemetryByAsset = useOperatorStore((s) => s.telemetryByAsset);
  const setTelemetryForAsset = useOperatorStore((s) => s.setTelemetryForAsset);

  const [assets, setAssets] = useState<AssetItem[]>([]);
  const [ingesting, setIngesting] = useState(false);

  useEffect(() => {
    void adminRepository
      .getAssets()
      .then((list) => {
        setAssets(list);
        if (list.length > 0 && !list.some((a) => a.asset_id === liveSelectedAsset)) {
          setLiveSelectedAsset(list[0].asset_id);
        }
      })
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to load fleet assets.', 'alert');
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [registryVersion]);

  useEffect(() => {
    void operatorRepository
      .getTelemetry(liveSelectedAsset)
      .then((data) => {
        setTelemetryForAsset(liveSelectedAsset, data);
        const ps1 = data.channels.find((c) => c.channel === 'PS1');
        if (ps1 && ps1.delta_pct <= -5 && !alertNotifiedOnEntry && opState.decision === 'Awaiting') {
          alertNotifiedOnEntry = true;
          showToast(
            `${liveSelectedAsset}: PS1=${ps1.value} ${ps1.unit} (${ps1.delta_pct}%). Operator review required.`,
            { tone: 'alert', title: 'Level 2 Hydraulic Alert Active' }
          );
        }
      })
      .catch((err) => {
        showToast(
          err instanceof Error ? err.message : `Unable to fetch live telemetry for ${liveSelectedAsset}.`,
          'warning'
        );
      });
  }, [liveSelectedAsset, opState.decision, setTelemetryForAsset, showToast]);

  const feed =
    telemetryByAsset[liveSelectedAsset] ||
    DEMO_TELEMETRY_BY_ASSET[liveSelectedAsset] ||
    DEMO_TELEMETRY_BY_ASSET['EX-204'];

  const isAlarmAsset =
    liveSelectedAsset === 'EX-204' ||
    feed.channels.some((c) => Math.abs(c.delta_pct) >= 5);

  const assetOptions =
    assets.length > 0
      ? assets
      : [
          { asset_id: 'EX-204', tenant: 'Demo Rental Yard', type: 'Excavator', components: ['Main pump'], status: 'Active' },
          { asset_id: 'EX-117', tenant: 'Demo Contractor Ltd', type: 'Excavator', components: ['Main boom cylinder'], status: 'In operation' },
          { asset_id: 'LD-032', tenant: 'Demo Contractor Ltd', type: 'Wheel loader', components: ['Transmission'], status: 'Inspection due' },
        ];

  const selectedMeta = assetOptions.find((a) => a.asset_id === liveSelectedAsset);

  const handleIngestNextCycle = async () => {
    setIngesting(true);
    try {
      const nextCycle = Math.min(2205, Math.max(1, (feed.cycle || 1811) + 1));
      await operatorRepository.ingestCycle(nextCycle, 'hydraulic_lab', 'hydraulic_rig_01');
      const updated = await operatorRepository.getTelemetry(liveSelectedAsset);
      setTelemetryForAsset(liveSelectedAsset, updated);
      showToast(`Live cycle #${nextCycle} ingested from hydraulic rig telemetry.`, 'success');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Unable to ingest next telemetry cycle.', 'alert');
    } finally {
      setIngesting(false);
    }
  };

  const decisionText = {
    Awaiting: 'Awaiting decision',
    ServiceRequested: 'Service request raised',
    Dismissed: 'Alert dismissed',
  }[opState.decision];

  const channelColor = (delta: number): string => {
    if (Math.abs(delta) >= 5) return delta > 0 && Math.abs(delta) < 15 ? APP_COLORS.amber : APP_COLORS.red;
    return APP_COLORS.green;
  };

  const channelSub = (delta: number): string => {
    if (Math.abs(delta) >= 5) {
      return delta < 0 ? 'Below handover record' : 'Above handover record';
    }
    return delta === 0 ? 'Inside reference band' : 'Within operating tolerance';
  };

  return (
    <>
      <PageHeader
        eyebrow="DEMO CONTRACTOR LTD · JOB-SITE OPERATIONS"
        title="Live fleet & sensor streaming"
        subtitle="Monitor telemetry, see what Lotew's evaluation says for each proposed action, and record your own decisions."
        action={
          <div className="actions">
            <button
              type="button"
              className="btn"
              onClick={() => void handleIngestNextCycle()}
              disabled={ingesting}
            >
              {ingesting ? 'Streaming...' : '↻ Stream next cycle'}
            </button>
            <button
              type="button"
              className="btn primary"
              onClick={() => navigate('/operator/alarms')}
            >
              View active alerts
            </button>
          </div>
        }
      />

      <div className="stats">
        <StatCard
          label="Assigned assets"
          value={assetOptions.length}
          subtext="Live registry"
        />
        <StatCard label="EX-204 alert" value={decisionText} subtext="Operator decision" />
        <StatCard
          label="Execution confirmed"
          value={opState.exec ? 'Yes' : 'No'}
          subtext="Not assumed from a request"
        />
        <StatCard
          label="Evaluation engine"
          value={engineFailure ? 'Unavailable' : 'Available'}
          subtext={engineFailure ? 'Simulated failure' : 'Action-specific evaluator'}
        />
      </div>

      <div className="split">
        <div>
          <SectionCard title="Live Fleet Sensor Waveform & Trend">
            <div className="stream-selector-bar">
              <span style={{ fontSize: '12px', fontWeight: 700 }}>
                Select asset &amp; component:
              </span>
              <select
                id="waveformAssetSelect"
                value={liveSelectedAsset}
                onChange={(e) => setLiveSelectedAsset(e.target.value)}
              >
                {assetOptions.map((opt) => (
                  <option key={opt.asset_id} value={opt.asset_id}>
                    {opt.asset_id} · {opt.type} ({opt.components.join(', ')})
                  </option>
                ))}
              </select>
            </div>

            <div className="stream-panel">
              <div className="stream-head">
                <div>
                  <b>
                    {liveSelectedAsset} · {selectedMeta?.type || 'Hydraulic asset'}
                  </b>
                  <div className="small muted">
                    Gateway: {feed.provenance_group} · Sources: {feed.source_count}
                    {feed.source_backed_by ? ` · ${feed.source_backed_by}` : ''}
                  </div>
                </div>
                <StatusTag
                  label={isAlarmAsset ? 'LEVEL 2 ALARM · STREAMING' : 'STREAMING'}
                  tone={isAlarmAsset ? 'amber' : 'green'}
                />
              </div>

              <TrendChartSvg assetId={liveSelectedAsset} history={feed.history_series} />
              <div className="small muted" style={{ marginTop: '4px' }}>
                Data-driven cycle trend (blue: PS1 bar, green: FS1 L/min). Missing channels stay
                explicitly gapped. Readings are independent of operator button clicks.
              </div>

              <div className="chgrid">
                {feed.channels.map((ch) => {
                  const col = channelColor(ch.delta_pct);
                  const pctTxt =
                    ch.delta_pct !== 0
                      ? ` (${ch.delta_pct > 0 ? '+' : ''}${ch.delta_pct}%)`
                      : '';
                  return (
                    <div key={ch.channel} className="chbox">
                      <span>{ch.channel}</span>
                      <strong style={{ color: col }}>
                        {ch.value} {ch.unit}
                        {pctTxt}
                      </strong>
                      <small style={{ color: col }}>{channelSub(ch.delta_pct)}</small>
                    </div>
                  );
                })}
              </div>

              <Callout variant={isAlarmAsset ? 'warn' : 'good'}>
                {isAlarmAsset ? (
                  <>
                    <b>Observed:</b> sensor channels deviate from the handover record.{' '}
                    <b>Inferred, not confirmed:</b> readings are consistent with a possible internal
                    leak. All channels reach Lotew through one gateway ({feed.provenance_group}), so
                    they count as <b>1 source</b>, not multiple independent sources.
                  </>
                ) : (
                  <>
                    <b>Observed:</b> channels are inside the reference band recorded at handover.
                  </>
                )}
              </Callout>
            </div>
          </SectionCard>

          <LiveEvaluationPanel />
        </div>

        <div>
          <AlertPanel />
        </div>
      </div>
    </>
  );
};
