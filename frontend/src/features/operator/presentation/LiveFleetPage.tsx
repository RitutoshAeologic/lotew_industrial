import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { APP_COLORS } from '../../../core/constants/appColors';
import { DEMO_TELEMETRY_BY_ASSET } from '../../../core/data/demoFixtures';
import type {
  AssetItem,
  DatasetProfile,
  ExpiryStatusResponse,
} from '../../../core/models/workspace';
import { useAuthStore } from '../../../core/store/useAuthStore';
import { useOperatorStore } from '../../../core/store/useOperatorStore';
import { useUiStore } from '../../../core/store/useUiStore';
import { Callout } from '../../../shared/components/Callout';
import { OperatingContextBadge } from '../../../shared/components/OperatingContextBadge';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { SelectField } from '../../../shared/components/SelectField';
import { StatCard } from '../../../shared/components/StatCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { TrendChartSvg } from '../../../shared/components/TrendChartSvg';
import { adminRepository } from '../../admin/data/adminRepository';
import { operatorRepository } from '../data/operatorRepository';

let alertNotifiedOnEntry = false;

export const LiveFleetPage: React.FC = () => {
  const navigate = useNavigate();
  const authUser = useAuthStore((s) => s.user);
  const showToast = useUiStore((s) => s.showToast);
  const registryVersion = useUiStore((s) => s.registryVersion);

  const liveSelectedAsset = useOperatorStore((s) => s.liveSelectedAsset);
  const setLiveSelectedAsset = useOperatorStore((s) => s.setLiveSelectedAsset);
  const opState = useOperatorStore((s) => s.opState);
  const engineFailure = useOperatorStore((s) => s.engineFailure);
  const telemetryByAsset = useOperatorStore((s) => s.telemetryByAsset);
  const setTelemetryForAsset = useOperatorStore((s) => s.setTelemetryForAsset);

  const [assets, setAssets] = useState<AssetItem[]>([]);
  const [profiles, setProfiles] = useState<DatasetProfile[]>([]);
  const [activeProfile, setActiveProfile] = useState<DatasetProfile | null>(null);
  const [selectedEpisode, setSelectedEpisode] = useState<string>('APR_18');
  const [expiryStatus, setExpiryStatus] = useState<ExpiryStatusResponse | null>(null);
  const [ingesting, setIngesting] = useState(false);
  const [loadingTelemetry, setLoadingTelemetry] = useState(false);
  const [justUpdated, setJustUpdated] = useState(false);
  const [lastUpdatedInfo, setLastUpdatedInfo] = useState<string>('');
  const prevExpiredRef = React.useRef<boolean>(false);
  const flashTimerRef = React.useRef<number | null>(null);

  const triggerUpdateFlash = React.useCallback((windowNum?: number, epLabel?: string) => {
    const timeStr = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
    setLastUpdatedInfo(`Window W.${windowNum ?? '—'}${epLabel ? ` · ${epLabel}` : ''} · Updated ${timeStr}`);
    setJustUpdated(true);
    if (flashTimerRef.current) {
      window.clearTimeout(flashTimerRef.current);
    }
    flashTimerRef.current = window.setTimeout(() => setJustUpdated(false), 1200);
  }, []);

  useEffect(() => {
    return () => {
      if (flashTimerRef.current) window.clearTimeout(flashTimerRef.current);
    };
  }, []);

  useEffect(() => {
    void adminRepository
      .getDatasets()
      .then((res) => {
        if (res.profiles) setProfiles(res.profiles);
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
    let cancelled = false;
    setLoadingTelemetry(true);
    void operatorRepository
      .getTelemetry(liveSelectedAsset, isMetroProfile ? selectedEpisode : undefined)
      .then((data) => {
        if (cancelled) return;
        setTelemetryForAsset(liveSelectedAsset, data);
        if (data.expiry_status) {
          setExpiryStatus(data.expiry_status);
        }
        triggerUpdateFlash(data.cycle, data.episode_id || (isMetroProfile ? selectedEpisode : undefined));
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
        if (cancelled) return;
        showToast(
          err instanceof Error ? err.message : `Unable to fetch telemetry for ${liveSelectedAsset}.`,
          'warning'
        );
      })
      .finally(() => {
        if (!cancelled) setLoadingTelemetry(false);
      });
    return () => {
      cancelled = true;
    };
  }, [liveSelectedAsset, isMetroProfile, selectedEpisode, opState.decision, setTelemetryForAsset, showToast, triggerUpdateFlash]);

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
    setLoadingTelemetry(true);
    try {
      const nextWindow = Math.max(1, (feed.cycle || 4) + 1);
      const targetTenantId =
        (selectedMeta && 'tenant_id' in selectedMeta ? selectedMeta.tenant_id : undefined) ||
        authUser?.tenant_id ||
        'metro_porto';
      await operatorRepository.ingestCycle(nextWindow, targetTenantId, liveSelectedAsset);
      const updated = await operatorRepository.getTelemetry(
        liveSelectedAsset,
        isMetroProfile ? selectedEpisode : undefined
      );
      setTelemetryForAsset(liveSelectedAsset, updated);
      if (updated.expiry_status) {
        setExpiryStatus(updated.expiry_status);
      }
      triggerUpdateFlash(updated.cycle, updated.episode_id || (isMetroProfile ? selectedEpisode : undefined));
      showToast(`5-minute telemetry window #${nextWindow} ingested for ${liveSelectedAsset}.`, 'success');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Unable to ingest next telemetry window.', 'alert');
    } finally {
      setIngesting(false);
      setLoadingTelemetry(false);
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

  // Resolve the selected asset's own dataset profile so unrelated global profile switches never break its chart
  const assetProfileId =
    selectedAssetMeta?.profile_id || feed.profile_id || 'metropt3_air_compressor';
  const assetProfile =
    profiles.find((p) => p.profile_id === assetProfileId) ||
    (activeProfile?.profile_id === assetProfileId ? activeProfile : null);

  const seriesKeys = Array.from(
    new Set(
      feed.history_series.flatMap((pt) => (pt.values ? Object.keys(pt.values) : []))
    )
  );
  const orderedCandidates = [
    feed.chart_channels?.[0],
    feed.chart_channels?.[2],
    feed.chart_channels?.[1],
    ...(feed.chart_channels || []),
    ...(assetProfile?.chart_primary_channels || []),
    ...feed.channels.map((c) => c.channel),
    ...seriesKeys,
  ].filter((c): c is string => Boolean(c));
  const hasSeriesPoint = (ch: string) => seriesKeys.length === 0 || seriesKeys.includes(ch);
  const resolvedPrimaryChannel =
    orderedCandidates.find((ch) => hasSeriesPoint(ch)) || feed.channels?.[0]?.channel || 'TP2';
  const resolvedSecondaryChannel =
    orderedCandidates.find((ch) => ch !== resolvedPrimaryChannel && hasSeriesPoint(ch)) ||
    feed.channels?.find((c) => c.channel !== resolvedPrimaryChannel)?.channel;
  const resolvedPrimarySpec = assetProfile?.channels?.find((c) => c.channel === resolvedPrimaryChannel);
  const resolvedPrimaryUnit =
    resolvedPrimarySpec?.unit ||
    feed.channels?.find((c) => c.channel === resolvedPrimaryChannel)?.unit;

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
                <SelectField
                  id="waveformAssetSelect"
                  value={liveSelectedAsset}
                  options={assetOptions.map((opt) => ({
                    value: opt.asset_id,
                    label: `${opt.asset_id} · ${opt.type}`,
                  }))}
                  onChange={(val) => setLiveSelectedAsset(val)}
                />
              </div>
              {isMetroProfile ? (
                <div className="field" style={{ margin: 0, flex: '1 1 240px' }}>
                  <label htmlFor="episodeSelector">METROPT-3 EPISODE</label>
                  <SelectField
                    id="episodeSelector"
                    value={selectedEpisode}
                    options={[
                      { value: 'APR_18', label: 'Apr 18 Episode (Air Leak)' },
                      { value: 'JUN_05_08', label: 'Jun 5–8 Episode (Air Leak & Maint. Jun 8 16:00)' },
                      { value: 'JUL_15_16', label: 'Jul 15–16 Episode (Air Leak & Maint. Jul 16 00:00)' },
                      { value: 'FEB_HEALTHY', label: 'Feb 1 Normal Operating Period' },
                    ]}
                    onChange={(val) => setSelectedEpisode(val)}
                  />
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

            <div
              className="stream-panel"
              style={{
                opacity: loadingTelemetry ? 0.62 : 1,
                borderColor: justUpdated ? '#3565d4' : undefined,
                boxShadow: justUpdated ? '0 0 0 2px rgba(53, 101, 212, 0.22)' : undefined,
                transition: 'opacity 0.18s ease, border-color 0.25s ease, box-shadow 0.25s ease',
              }}
            >
              <div className="stream-head">
                <div>
                  <b>
                    {liveSelectedAsset} · {selectedMeta?.type || 'Air Compressor APU'}
                  </b>
                  <div className="small muted">
                    Gateway: {feed.provenance_group} · Sources: {feed.source_count}
                    {feed.source_backed_by ? ` · ${feed.source_backed_by}` : ''}
                    {lastUpdatedInfo ? ` · ${lastUpdatedInfo}` : ''}
                  </div>
                </div>
                <StatusTag
                  label={
                    loadingTelemetry
                      ? 'UPDATING...'
                      : justUpdated
                        ? 'UPDATED'
                        : isAlarmAsset
                          ? 'DEVIATION · STREAMING'
                          : 'STREAMING'
                  }
                  tone={
                    loadingTelemetry
                      ? 'blue'
                      : justUpdated
                        ? 'blue'
                        : isAlarmAsset
                          ? 'amber'
                          : 'green'
                  }
                />
              </div>

              <TrendChartSvg
                assetId={liveSelectedAsset}
                history={feed.history_series}
                primaryChannel={resolvedPrimaryChannel}
                secondaryChannel={resolvedSecondaryChannel}
                primaryUnit={resolvedPrimaryUnit}
                thresholdLow={
                  typeof assetProfile?.default_thresholds?.tp2_min_bar === 'number'
                    ? assetProfile.default_thresholds.tp2_min_bar
                    : resolvedPrimarySpec?.safe_min ??
                      (typeof assetProfile?.default_thresholds?.ps1_inspect_min_bar === 'number'
                        ? assetProfile.default_thresholds.ps1_inspect_min_bar
                        : undefined)
                }
                nominalRef={resolvedPrimarySpec?.safe_loaded?.[1] ?? resolvedPrimarySpec?.safe_max ?? undefined}
              />
              <div className="small muted" style={{ marginTop: '4px' }}>
                {assetProfile?.window_config
                  ? `${Math.round(assetProfile.window_config.window_duration_seconds / 60)}-minute windows over ~${assetProfile.window_config.sampling_interval_seconds}s ${assetProfile.display_name} telemetry.`
                  : 'Operational window telemetry.'}{' '}
                Gaps &gt;{assetProfile?.window_config?.gap_threshold_seconds ?? 60}s remain broken.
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
      </div>
    </>
  );
};
