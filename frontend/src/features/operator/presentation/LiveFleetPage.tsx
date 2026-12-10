import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { APP_COLORS } from '../../../core/constants/appColors';
import { DEMO_TELEMETRY_BY_ASSET } from '../../../core/data/demoFixtures';
import type {
  AssetItem,
  DatasetProfile,
  ExpiryStatusResponse,
} from '../../../core/models/workspace';
import { useOperatorStore } from '../../../core/store/useOperatorStore';
import { useUiStore } from '../../../core/store/useUiStore';
import { Callout } from '../../../shared/components/Callout';
import { OperatingContextBadge } from '../../../shared/components/OperatingContextBadge';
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
  const [activeProfile, setActiveProfile] = useState<DatasetProfile | null>(null);
  const [selectedEpisode, setSelectedEpisode] = useState<string>('APR_18');
  const [expiryStatus, setExpiryStatus] = useState<ExpiryStatusResponse | null>(null);
  const [ingesting, setIngesting] = useState(false);
  const prevExpiredRef = React.useRef<boolean>(false);

  useEffect(() => {
    void adminRepository
      .getDatasets()
      .then((res) => {
        if (res.active_profile) setActiveProfile(res.active_profile);
      })
      .catch(() => {});
  }, [registryVersion]);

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

  const selectedAssetMeta = assets.find((a) => a.asset_id === liveSelectedAsset);
  const isMetroProfile = !selectedAssetMeta?.profile_id || selectedAssetMeta.profile_id === 'metropt3_air_compressor';

  useEffect(() => {
    void operatorRepository
      .getTelemetry(liveSelectedAsset, isMetroProfile ? selectedEpisode : undefined)
      .then((data) => {
        setTelemetryForAsset(liveSelectedAsset, data);
        if (data.expiry_status) {
          setExpiryStatus(data.expiry_status);
        }
        const tp2 = data.channels.find((c) => c.channel === 'TP2');
        const oil = data.channels.find((c) => c.channel === 'Oil_temperature');
        if (
          data.operating_context === 'LOADED' &&
          ((tp2 && tp2.value < 7.5) || (oil && oil.value > 75.0)) &&
          !alertNotifiedOnEntry &&
          opState.decision === 'Awaiting'
        ) {
          alertNotifiedOnEntry = true;
          showToast(
            `${liveSelectedAsset}: TP2=${tp2?.value ?? '—'} bar, Oil_temp=${oil?.value ?? '—'} °C. Operator review required.`,
            { tone: 'alert', title: 'Compressor Deviation Alert Active' }
          );
        }
      })
      .catch((err) => {
        showToast(
          err instanceof Error ? err.message : `Unable to fetch telemetry for ${liveSelectedAsset}.`,
          'warning'
        );
      });
  }, [liveSelectedAsset, isMetroProfile, selectedEpisode, opState.decision, setTelemetryForAsset, showToast]);

  // Poll /operations/expiry-status every 30s to reflect 15-min TTL countdown / auto-expiry
  useEffect(() => {
    prevExpiredRef.current = false;
    const fetchExpiry = () => {
      void operatorRepository
        .getExpiryStatus(liveSelectedAsset)
        .then((next) => {
          setExpiryStatus(next);
          if (next.is_expired && !prevExpiredRef.current) {
            prevExpiredRef.current = true;
            showToast(
              `${liveSelectedAsset}: ${Math.round((next.ttl_seconds || 900) / 60)}-min TTL expired automatically — append-only GET MORE EVIDENCE issued.`,
              { tone: 'alert', title: 'Automatic TTL Expiry' }
            );
          } else if (!next.is_expired) {
            prevExpiredRef.current = false;
          }
        })
        .catch(() => {});
    };
    fetchExpiry();
    const timer = window.setInterval(fetchExpiry, 30_000);
    return () => window.clearInterval(timer);
  }, [liveSelectedAsset, showToast]);

  const feed =
    telemetryByAsset[liveSelectedAsset] ||
    DEMO_TELEMETRY_BY_ASSET[liveSelectedAsset] ||
    DEMO_TELEMETRY_BY_ASSET['APU-TRN-01'];

  const isAlarmAsset =
    feed.operating_context === 'LOADED' &&
    feed.channels.some(
      (c) =>
        (c.channel === 'TP2' && c.value < 7.5) ||
        (c.channel === 'Oil_temperature' && c.value > 75.0) ||
        (c.channel === 'DV_pressure' && c.value > 1.0)
    );

  const assetOptions =
    assets.length > 0
      ? assets
      : [
          { asset_id: 'APU-TRN-01', tenant: 'Metro do Porto — Fleet Engineering', type: 'Rotary Screw Air Compressor (APU)', components: ['Air Compressor', 'Dryer Towers'], status: 'Active' },
          { asset_id: 'APU-TRN-02', tenant: 'Metro do Porto — Fleet Engineering', type: 'Rotary Screw Air Compressor (APU)', components: ['Air Compressor'], status: 'Active' },
          { asset_id: 'APU-TRN-03', tenant: 'Metro Operations Control', type: 'Rotary Screw Air Compressor (APU)', components: ['Air Compressor', 'Dryer Valve DV'], status: 'In operation' },
          { asset_id: 'APU-TRN-04', tenant: 'Metro Operations Control', type: 'Rotary Screw Air Compressor (APU)', components: ['Air Compressor', 'Oil Level Sensor'], status: 'Inspection due' },
        ];

  const selectedMeta = assetOptions.find((a) => a.asset_id === liveSelectedAsset);

  const handleIngestNextCycle = async () => {
    setIngesting(true);
    try {
      const nextWindow = Math.max(1, (feed.cycle || 4) + 1);
      await operatorRepository.ingestCycle(nextWindow, 'metro_porto', liveSelectedAsset);
      const updated = await operatorRepository.getTelemetry(liveSelectedAsset, selectedEpisode);
      setTelemetryForAsset(liveSelectedAsset, updated);
      showToast(`5-minute telemetry window #${nextWindow} ingested for ${liveSelectedAsset}.`, 'success');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Unable to ingest next telemetry window.', 'alert');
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
      return delta < 0 ? 'Below handover baseline' : 'Above handover baseline';
    }
    return delta === 0 ? 'Inside reference band' : 'Within operating tolerance';
  };

  const effectiveExpiry = expiryStatus || feed.expiry_status;

  return (
    <>
      <PageHeader
        eyebrow="METRO OPERATIONS CONTROL · RAIL COMPRESSOR TELEMETRY"
        title="Live fleet & sensor streaming"
        subtitle="Operating-context aware telemetry (LOADED/UNLOADED/OFFLINE/SENSOR_GAP), 15m TTL tracking, and action-specific authority."
        action={
          <div className="actions">
            <button
              type="button"
              className="btn"
              onClick={() => void handleIngestNextCycle()}
              disabled={ingesting}
            >
              {ingesting ? 'Streaming...' : '↻ Stream next 5m window'}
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
          label="Assigned APU fleet"
          value={assetOptions.length}
          subtext="MetroPT-3 registry"
        />
        <StatCard label={`${liveSelectedAsset} decision`} value={decisionText} subtext="Operator action" />
        <StatCard
          label="Execution confirmed"
          value={opState.exec ? 'Yes' : 'No'}
          subtext="Not assumed from a request"
        />
          <StatCard
          label="Authority TTL state"
          value={effectiveExpiry?.is_expired ? 'EXPIRED' : effectiveExpiry?.active_verdict || 'Available'}
          subtext={engineFailure ? 'Engine evaluation unavailable' : '15-min provisional cap'}
        />
      </div>

      <div style={{ display: 'grid', gap: '18px' }}>
        <SectionCard title="Live Compressor Waveform & Operating Context">
            <div className="stream-selector-bar" style={{ gap: '12px', flexWrap: 'wrap', alignItems: 'flex-end' }}>
              <div className="field" style={{ margin: 0, flex: '1 1 260px' }}>
                <label htmlFor="waveformAssetSelect">COMPRESSOR ASSET</label>
                <select
                  id="waveformAssetSelect"
                  value={liveSelectedAsset}
                  onChange={(e) => setLiveSelectedAsset(e.target.value)}
                >
                  {assetOptions.map((opt) => (
                    <option key={opt.asset_id} value={opt.asset_id}>
                      {opt.asset_id} · {opt.type}
                    </option>
                  ))}
                </select>
              </div>
              {isMetroProfile ? (
                <div className="field" style={{ margin: 0, flex: '1 1 240px' }}>
                  <label htmlFor="episodeSelector">METROPT-3 EPISODE</label>
                  <select
                    id="episodeSelector"
                    value={selectedEpisode}
                    onChange={(e) => setSelectedEpisode(e.target.value)}
                  >
                    <option value="APR_18">Apr 18 Episode (Air Leak)</option>
                    <option value="MAY_29">May 29–30 Episode (High Oil Temp)</option>
                    <option value="JUN_05_08">Jun 5–8 Episode (LPS Fault &amp; Recovery)</option>
                    <option value="FEB_HEALTHY">Feb 1 Baseline (Healthy)</option>
                  </select>
                </div>
              ) : null}
            </div>

            <div style={{ margin: '10px 0' }}>
              <OperatingContextBadge
                context={feed.operating_context}
                waitRestrictions={feed.wait_restrictions}
                ttlRemainingSeconds={effectiveExpiry?.remaining_seconds}
                isExpired={effectiveExpiry?.is_expired}
              />
            </div>

            <div className="stream-panel">
              <div className="stream-head">
                <div>
                  <b>
                    {liveSelectedAsset} · {selectedMeta?.type || 'Air Compressor APU'}
                  </b>
                  <div className="small muted">
                    Gateway: {feed.provenance_group} · Sources: {feed.source_count}
                    {feed.source_backed_by ? ` · ${feed.source_backed_by}` : ''}
                  </div>
                </div>
                <StatusTag
                  label={isAlarmAsset ? 'DEVIATION · STREAMING' : 'STREAMING'}
                  tone={isAlarmAsset ? 'amber' : 'green'}
                />
              </div>

              <TrendChartSvg
                assetId={liveSelectedAsset}
                history={feed.history_series}
                primaryChannel={
                  activeProfile?.chart_primary_channels?.[0] ||
                  feed.chart_channels?.[0] ||
                  feed.channels?.[0]?.channel
                }
                secondaryChannel={
                  activeProfile?.chart_primary_channels?.[2] ||
                  activeProfile?.chart_primary_channels?.[1] ||
                  feed.chart_channels?.[2] ||
                  feed.channels?.[1]?.channel
                }
                primaryUnit={
                  activeProfile?.channels?.find(
                    (c) =>
                      c.channel ===
                      (activeProfile?.chart_primary_channels?.[0] || feed.chart_channels?.[0])
                  )?.unit || feed.channels?.[0]?.unit
                }
                thresholdLow={
                  typeof activeProfile?.default_thresholds?.tp2_min_bar === 'number'
                    ? activeProfile.default_thresholds.tp2_min_bar
                    : typeof activeProfile?.default_thresholds?.ps1_inspect_min_bar === 'number'
                      ? activeProfile.default_thresholds.ps1_inspect_min_bar
                      : undefined
                }
                nominalRef={
                  activeProfile?.channels?.find(
                    (c) =>
                      c.channel ===
                      (activeProfile?.chart_primary_channels?.[0] || feed.chart_channels?.[0])
                  )?.safe_loaded?.[1] ?? undefined
                }
              />
              <div className="small muted" style={{ marginTop: '4px' }}>
                {activeProfile?.window_config
                  ? `${Math.round(activeProfile.window_config.window_duration_seconds / 60)}-minute windows over ~${activeProfile.window_config.sampling_interval_seconds}s ${activeProfile.display_name} telemetry.`
                  : 'Operational window telemetry.'}{' '}
                Gaps &gt;{activeProfile?.window_config?.gap_threshold_seconds ?? 60}s remain broken.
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
                    <b>Observed ({feed.operating_context || 'LOADED'}):</b> compressor outlet or oil temp deviates from commissioning envelope. Single gateway ({feed.provenance_group}) counts as <b>1 source</b>.
                  </>
                ) : (
                  <>
                    <b>Operating Context {feed.operating_context || 'LOADED'}:</b> readings match expected reference envelope (UNLOADED COMP=1 low TP2 does not trigger leak alerts).
                  </>
                )}
              </Callout>
            </div>
          </SectionCard>

        <div className="split balanced">
          <div>
            <LiveEvaluationPanel />
          </div>
          <div>
            <AlertPanel />
          </div>
        </div>
      </div>
    </>
  );
};
