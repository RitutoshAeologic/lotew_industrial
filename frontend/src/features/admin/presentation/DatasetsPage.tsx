import React, { useCallback, useEffect, useState } from 'react';
import type { DatasetsResponse } from '../../../core/models/workspace';
import { useUiStore } from '../../../core/store/useUiStore';
import { Callout } from '../../../shared/components/Callout';
import { DataTable } from '../../../shared/components/DataTable';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatCard } from '../../../shared/components/StatCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { adminRepository } from '../data/adminRepository';

export const DatasetsPage: React.FC = () => {
  const showToast = useUiStore((s) => s.showToast);
  const bumpRegistryVersion = useUiStore((s) => s.bumpRegistryVersion);
  const [data, setData] = useState<DatasetsResponse | null>(null);
  const [switching, setSwitching] = useState<string | null>(null);

  const load = useCallback(() => {
    void adminRepository.getDatasets().then(setData);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleActivate = async (profileId: string, name: string) => {
    if (!adminRepository.activateProfile) return;
    setSwitching(profileId);
    try {
      await adminRepository.activateProfile(profileId);
      bumpRegistryVersion();
      showToast(`Active dataset profile switched to ${name}.`, 'success');
      load();
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Unable to switch dataset profile.', 'alert');
    } finally {
      setSwitching(null);
    }
  };

  const datasets = data?.datasets || [];
  const activeProf = data?.active_profile;
  const activeCount = datasets.filter((d) => d.status === 'PILOT_ENABLED' || d.status === 'ACTIVE').length;
  const deferredCount = datasets.filter((d) => d.status === 'DEFERRED').length;

  return (
    <>
      <PageHeader
        eyebrow="PLUG-AND-PLAY DATASET REGISTRY"
        title="Datasets & profiles"
        subtitle="Switch active dataset profiles dynamically without changing code or rebuilding the UI."
      />

      <div className="stats">
        <StatCard label="Registered profiles" value={datasets.length || 2} subtext="Dataset-agnostic adapters" />
        <StatCard label="Active profile" value={activeCount} subtext={data?.pilot_enabled || 'MetroPT-3 APU'} />
        <StatCard
          label="Channels schema"
          value={activeProf?.channels.length ?? 15}
          subtext={activeProf ? `${activeProf.window_config.window_duration_seconds}s eval window` : '5-min windows'}
        />
        <StatCard label="Deferred sources" value={deferredCount} subtext="Preserved inactive" />
      </div>

      <SectionCard
        title="Registered dataset profiles"
        extra={<StatusTag label={activeProf?.provisional_status || 'PROVISIONAL_ILLUSTRATIVE'} tone="amber" />}
      >
        <DataTable
          headers={['Dataset Profile', 'Tenant Scope', 'Format', 'Records', 'Status', 'Action']}
          rows={datasets.map((d) => {
            const isActive = d.status === 'PILOT_ENABLED' || d.status === 'ACTIVE';
            return [
              d.name,
              d.tenant,
              d.format,
              d.records,
              <StatusTag
                key={`st-${d.name}`}
                label={isActive ? 'Active Profile' : d.status}
                tone={isActive ? 'green' : ''}
              />,
              d.profile_id ? (
                <button
                  key={`btn-${d.profile_id}`}
                  type="button"
                  className={isActive ? 'btn' : 'btn primary'}
                  disabled={isActive || switching === d.profile_id}
                  onClick={() => void handleActivate(d.profile_id!, d.name)}
                >
                  {isActive ? 'Active' : switching === d.profile_id ? 'Switching...' : 'Activate'}
                </button>
              ) : (
                '—'
              ),
            ];
          })}
        />
      </SectionCard>

      {activeProf ? (
        <div className="grid">
          <div>
            <SectionCard title={`Active Schema · ${activeProf.display_name}`}>
              <DataTable
                headers={['Channel', 'Description', 'Unit', 'Role', 'Nominal / Limit']}
                rows={activeProf.channels.map((ch) => [
                  ch.channel,
                  ch.label,
                  ch.unit,
                  ch.role,
                  ch.safe_loaded
                    ? `${ch.safe_loaded[0]}–${ch.safe_loaded[1]} ${ch.unit}`
                    : ch.safe_max !== null && ch.safe_max !== undefined
                      ? `<= ${ch.safe_max} ${ch.unit}`
                      : ch.fault_value !== null && ch.fault_value !== undefined
                        ? `Fault when == ${ch.fault_value}`
                        : 'Monitored',
                ])}
              />
            </SectionCard>
          </div>
          <div>
            <SectionCard title="Hybrid Window & Provisional Episodes">
              <div className="kv">
                <span>Raw Sampling Cadence</span>
                <span>~{activeProf.window_config.sampling_interval_seconds}s native CSV timestamps</span>
              </div>
              <div className="kv">
                <span>Evaluation Window</span>
                <span>{activeProf.window_config.window_duration_seconds}s (5-minute authority blocks)</span>
              </div>
              <div className="kv">
                <span>Sensor Gap Threshold</span>
                <span>&gt; {activeProf.window_config.gap_threshold_seconds}s marks SENSOR_GAP</span>
              </div>
              <div className="kv">
                <span>Provisional TTL Cap</span>
                <span>{activeProf.window_config.stale_ttl_seconds}s (15 min auto-expiry)</span>
              </div>
              {(data?.episodes || []).map((ep) => (
                <div className="row" key={ep.episode_id}>
                  <div>
                    <b>{ep.title}</b>
                    <div className="small muted">{ep.start_utc.slice(0, 10)} · Baseline {ep.baseline_id}</div>
                  </div>
                  <StatusTag label={ep.provisional_status} tone="amber" />
                </div>
              ))}
            </SectionCard>
          </div>
        </div>
      ) : null}

      <Callout variant="info">
        <b>Multi-Dataset Architecture:</b> All 15 MetroPT-3 compressor channels (including raw{' '}
        <code>DV_eletric</code>, <code>LPS=1</code> fault, and <code>Oil_level=0</code> low-oil alert)
        and UCI Hydraulic remain side-by-side in the Dataset Profile Registry. Switching profiles
        updates API contracts, authority rules, and UI charts automatically.
      </Callout>
    </>
  );
};
