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
  const [selectedProfileId, setSelectedProfileId] = useState<string | null>(null);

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
  const profiles = data?.profiles || [];
  const activeProf = data?.active_profile;
  const activeDatasets = datasets.filter((d) => d.status === 'PILOT_ENABLED' || d.status === 'ACTIVE');
  const activeCount = activeDatasets.length;
  const standbyCount = datasets.filter((d) => d.status === 'STANDBY').length;

  const defaultSelected = activeDatasets[0] || datasets[0] || null;
  const effectiveSelectedId =
    selectedProfileId && datasets.some((d) => (d.profile_id || d.name) === selectedProfileId)
      ? selectedProfileId
      : defaultSelected?.profile_id || defaultSelected?.name || null;

  const selectedDataset =
    datasets.find((d) => (d.profile_id || d.name) === effectiveSelectedId) || defaultSelected;
  const selectedProfile =
    profiles.find((p) => p.profile_id === (selectedDataset?.profile_id || effectiveSelectedId)) ||
    (selectedDataset?.profile_id === activeProf?.profile_id ? activeProf : undefined) ||
    (datasets.length <= 1 ? activeProf : undefined);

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
            activeCount === 0
              ? 'No active profile'
              : activeCount > 1
                ? activeDatasets.map((d) => d.name).join(' · ')
                : activeDatasets[0]?.name || data?.pilot_enabled || 'MetroPT-3 APU'
          }
          loading={loading}
        />
        <StatCard
          label="Channels schema"
          value={selectedProfile?.channels.length ?? activeProf?.channels.length ?? 0}
          subtext={
            selectedProfile
              ? `${selectedProfile.window_config.window_duration_seconds}s eval window`
              : 'No active schema'
          }
          loading={loading}
        />
        <StatCard label="Standby profiles" value={standbyCount} subtext="Ready to activate" loading={loading} />
      </div>

      <div className="datasets-split">
        <SectionCard
          title="Registered dataset profiles"
          extra={
            <StatusTag
              label={selectedProfile?.provisional_status || activeProf?.provisional_status || 'PROVISIONAL_ILLUSTRATIVE'}
              tone="amber"
            />
          }
        >
          <div className="tbl-wrap">
            <table className="tbl entity-list-tbl">
              <thead>
                <tr>
                  <th>Tenant Scope</th>
                  <th>Dataset Profile</th>
                  <th>Format</th>
                  <th>Records</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {loading ? (
                  [0, 1].map((i) => (
                    <tr key={`ds-sk-${i}`}>
                      {[0, 1, 2, 3, 4, 5].map((c) => (
                        <td key={c}>
                          <span className="shimmer-bar shimmer-cell" />
                        </td>
                      ))}
                    </tr>
                  ))
                ) : datasets.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="small muted" style={{ padding: '18px 12px', textAlign: 'center' }}>
                      No dataset profiles registered.
                    </td>
                  </tr>
                ) : (
                  datasets.map((d) => {
                    const rowKey = d.profile_id || d.name;
                    const isActive = d.status === 'PILOT_ENABLED' || d.status === 'ACTIVE';
                    const isSelected = rowKey === effectiveSelectedId;
                    return (
                      <tr
                        key={rowKey}
                        className={isSelected ? 'entity-row-selected' : 'entity-row-dimmed'}
                        aria-selected={isSelected}
                        onClick={() => setSelectedProfileId(rowKey)}
                      >
                        <td>{d.tenant}</td>
                        <td>{d.name}</td>
                        <td>{d.format}</td>
                        <td>{d.records}</td>
                        <td>
                          <StatusTag
                            label={isActive ? 'Active Profile' : d.status}
                            tone={isActive ? 'green' : ''}
                          />
                        </td>
                        <td onClick={(e) => e.stopPropagation()}>
                          {d.profile_id ? (
                            isActive ? (
                              <button
                                type="button"
                                className="btn sm"
                                style={{ whiteSpace: 'nowrap' }}
                                disabled={switching === d.profile_id}
                                onClick={() => void handleDeactivate(d.profile_id!, d.name)}
                              >
                                {switching === d.profile_id ? 'Updating...' : 'Deactivate'}
                              </button>
                            ) : (
                              <button
                                type="button"
                                className="btn sm primary"
                                style={{ whiteSpace: 'nowrap' }}
                                disabled={switching === d.profile_id}
                                onClick={() => void handleActivate(d.profile_id!, d.name)}
                              >
                                {switching === d.profile_id ? 'Updating...' : 'Activate'}
                              </button>
                            )
                          ) : (
                            '—'
                          )}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </SectionCard>

        <SectionCard
          title={
            loading
              ? 'Active Schema · Loading...'
              : selectedDataset?.name || selectedProfile?.display_name
                ? `Active Schema · ${selectedDataset?.name || selectedProfile?.display_name}`
                : 'Active Schema'
          }
        >
          {loading || selectedProfile ? (
            <DataTable
              headers={['Sensor / Channel', 'Unit', 'Role', 'Nominal / Limit']}
              loading={loading}
              skeletonRows={5}
              rows={
                selectedProfile
                  ? selectedProfile.channels.map((ch) => [
                      <div key={`${selectedProfile.profile_id}-${ch.channel}`}>
                        <div style={{ fontWeight: 700, fontSize: 13 }}>{ch.channel}</div>
                        <div className="small muted" style={{ fontWeight: 500 }}>
                          {ch.label}
                        </div>
                      </div>,
                      ch.unit,
                      ch.role,
                      ch.safe_loaded
                        ? `${ch.safe_loaded[0]}–${ch.safe_loaded[1]} ${ch.unit}`
                        : ch.safe_max !== null && ch.safe_max !== undefined
                          ? `<= ${ch.safe_max} ${ch.unit}`
                          : ch.fault_value !== null && ch.fault_value !== undefined
                            ? `Fault when == ${ch.fault_value}`
                            : 'Monitored',
                    ])
                  : []
              }
            />
          ) : (
            <div className="small muted" style={{ padding: '18px 12px', textAlign: 'center' }}>
              Select a dataset profile to inspect its channels.
            </div>
          )}
        </SectionCard>
      </div>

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
