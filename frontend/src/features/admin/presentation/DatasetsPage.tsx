import React, { useEffect, useState } from 'react';
import type { DatasetsResponse } from '../../../core/models/workspace';
import { Callout } from '../../../shared/components/Callout';
import { DataTable } from '../../../shared/components/DataTable';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatCard } from '../../../shared/components/StatCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { adminRepository } from '../data/adminRepository';

export const DatasetsPage: React.FC = () => {
  const [data, setData] = useState<DatasetsResponse | null>(null);

  useEffect(() => {
    void adminRepository.getDatasets().then(setData);
  }, []);

  const datasets = data?.datasets || [];

  return (
    <>
      <PageHeader
        eyebrow="DATA MANAGEMENT"
        title="Datasets & imports"
        subtitle="Source datasets listed for the pilot."
      />

      <div className="stats">
        <StatCard label="Sources listed" value={datasets.length || 4} subtext="Dataset registry" />
        <StatCard label="Marked as pilot" value={1} subtext={data?.pilot_enabled || 'UCI Hydraulic'} />
        <StatCard label="Hydraulic cycles" value="2,205" subtext="17 sensor channels" />
        <StatCard label="Deferred sources" value={3} subtext="Scope pending agreement" />
      </div>

      <SectionCard title="Dataset registry">
        <DataTable
          headers={['Dataset', 'Tenant', 'Format', 'Records', 'Status']}
          rows={datasets.map((d) => [
            d.name,
            d.tenant,
            d.format,
            d.records,
            <StatusTag
              key={d.name}
              label={d.status === 'PILOT_ENABLED' ? 'Pilot source' : 'Deferred'}
              tone={d.status === 'PILOT_ENABLED' ? 'green' : ''}
            />,
          ])}
        />
      </SectionCard>

      <Callout variant="warn">
        <b>Pilot scope clarification:</b> UCI Hydraulic Systems is the active live-calibrated pilot
        in this release. SCANIA Component X, MetroPT-3, and Petrobras 3W are backend adapter
        placeholders pending confirmed evidence &amp; repair history availability.
      </Callout>
    </>
  );
};
