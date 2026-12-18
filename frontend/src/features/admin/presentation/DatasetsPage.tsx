import React, { useCallback, useEffect, useState } from 'react';
import type { DatasetsResponse } from '../../../core/models/workspace';
import { useUiStore } from '../../../core/store/useUiStore';
import { DataTable } from '../../../shared/components/DataTable';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatCard } from '../../../shared/components/StatCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { adminRepository } from '../data/adminRepository';
import { DatasetOnboardingWizard } from './DatasetOnboardingWizard';

export const DatasetsPage: React.FC = () => {
  const showToast = useUiStore((s) => s.showToast);
  const bumpRegistryVersion = useUiStore((s) => s.bumpRegistryVersion);
  const [data, setData] = useState<DatasetsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [switching, setSwitching] = useState<string | null>(null);
  const [wizardOpen, setWizardOpen] = useState(false);

  const load = useCallback(() => {
    setLoading(true);
    void adminRepository
      .getDatasets()
      .then(setData)
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to load datasets.', 'alert');
      })
      .finally(() => setLoading(false));
  }, [showToast]);

  useEffect(() => {
    load();
  }, [load]);

  const handleActivate = async (profileId: string, name: string) => {
    setSwitching(profileId);
    try {
      await adminRepository.activateProfile(profileId);
      bumpRegistryVersion();
      showToast(`Activated dataset profile: ${name}.`, 'success');
      load();
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Unable to activate dataset profile.', 'alert');
    } finally {
      setSwitching(null);
    }
  };

  const handleDeactivate = async (profileId: string, name: string) => {
    setSwitching(profileId);
    try {
      await adminRepository.deactivateProfile(profileId);
      bumpRegistryVersion();
      showToast(`Deactivated dataset profile: ${name}.`, 'success');
      load();
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Unable to deactivate dataset profile.', 'alert');
    } finally {
      setSwitching(null);
    }
  };

  const datasets = data?.datasets || [];
  const activeProf = data?.active_profile;
  const activeDatasets = datasets.filter((d) => d.status === 'PILOT_ENABLED' || d.status === 'ACTIVE');
  const activeCount = activeDatasets.length;
  const standbyCount = datasets.filter((d) => d.status === 'STANDBY').length;

  return (
    <>
      <PageHeader
        eyebrow="PLUG-AND-PLAY DATASET REGISTRY"
        title="Datasets & profiles"
        subtitle="Switch active dataset profiles or onboard custom industrial telemetry CSVs without changing UI code."
        action={
          <button type="button" className="btn primary" onClick={() => setWizardOpen(true)}>
            ＋ Onboard New CSV Dataset
          </button>
        }
      />

      <div className="stats">
        <StatCard label="Registered profiles" value={datasets.length} subtext="Dataset-agnostic adapters" loading={loading} />
        <StatCard
          label="Active profile(s)"
          value={activeCount}
          subtext={
            activeCount > 1
              ? activeDatasets.map((d) => d.name).join(' · ')
              : data?.pilot_enabled || 'MetroPT-3 APU'
          }
          loading={loading}
        />
        <StatCard
          label="Channels schema"
          value={activeProf?.channels.length ?? 15}
          subtext={activeProf ? `${activeProf.window_config.window_duration_seconds}s eval window` : '5-min windows'}
          loading={loading}
        />
        <StatCard label="Standby profiles" value={standbyCount} subtext="Ready to activate" loading={loading} />
      </div>

      <SectionCard
        title="Registered dataset profiles"
        extra={<StatusTag label={activeProf?.provisional_status || 'PROVISIONAL_ILLUSTRATIVE'} tone="amber" />}
      >
        <DataTable
          headers={['Dataset Profile', 'Tenant Scope', 'Format', 'Records', 'Status', 'Action']}
          loading={loading}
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
                isActive ? (
                  activeCount <= 1 ? (
                    <button
                      key={`btn-${d.profile_id}`}
                      type="button"
                      className="btn"
                      style={{ whiteSpace: 'nowrap' }}
                      disabled
                      title="At least one dataset profile must remain active"
                    >
                      Active
                    </button>
                  ) : (
                    <button
                      key={`btn-${d.profile_id}`}
                      type="button"
                      className="btn"
                      style={{ whiteSpace: 'nowrap' }}
                      disabled={switching === d.profile_id}
                      onClick={() => void handleDeactivate(d.profile_id!, d.name)}
                    >
                      {switching === d.profile_id ? 'Updating...' : 'Deactivate'}
                    </button>
                  )
                ) : (
                  <button
                    key={`btn-${d.profile_id}`}
                    type="button"
                    className="btn primary"
                    style={{ whiteSpace: 'nowrap' }}
                    disabled={switching === d.profile_id}
                    onClick={() => void handleActivate(d.profile_id!, d.name)}
                  >
                    {switching === d.profile_id ? 'Updating...' : 'Activate'}
                  </button>
                )
              ) : (
                '—'
              ),
            ];
          })}
        />
      </SectionCard>

      {activeProf ? (
        <div style={{ display: 'grid', gap: 16 }}>
          {/* <SectionCard title="Hybrid Window & Provisional Episodes">
            <div className="split balanced">
              <div>
                <div className="kv">
                  <span>Raw Sampling Cadence</span>
                  <span>~{activeProf.window_config.sampling_interval_seconds}s native timestamps</span>
                </div>
                <div className="kv">
                  <span>Evaluation Window</span>
                  <span>{activeProf.window_config.window_duration_seconds}s operational blocks</span>
                </div>
                <div className="kv">
                  <span>Sensor Gap Threshold</span>
                  <span>&gt; {activeProf.window_config.gap_threshold_seconds}s marks SENSOR_GAP</span>
                </div>
                <div className="kv">
                  <span>Provisional TTL Cap</span>
                  <span>{activeProf.window_config.stale_ttl_seconds}s (15 min auto-expiry)</span>
                </div>
              </div>
              <div>
                {(data?.episodes || []).map((ep) => (
                  <div className="row" key={ep.episode_id}>
                    <div>
                      <b>{ep.title}</b>
                      <div className="small muted">{ep.start_utc.slice(0, 10)} · Baseline {ep.baseline_id}</div>
                    </div>
                    <StatusTag label={ep.provisional_status} tone="amber" />
                  </div>
                ))}
              </div>
            </div>
          </SectionCard> */}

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
      ) : null}

      {wizardOpen ? (
        <DatasetOnboardingWizard
          onClose={() => setWizardOpen(false)}
          onComplete={async () => {
            bumpRegistryVersion();
            load();
          }}
        />
      ) : null}
    </>
  );
};
