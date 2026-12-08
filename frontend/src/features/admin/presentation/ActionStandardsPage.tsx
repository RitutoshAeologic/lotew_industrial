import React, { useCallback, useEffect, useState } from 'react';
import { ILLUSTRATIVE_STANDARD_ROWS } from '../../../core/constants/appConstants';
import type { ActionStandardRule, ProposedActionType } from '../../../core/models/authority';
import type { CustomActionStandard } from '../../../core/models/workspace';
import { useUiStore } from '../../../core/store/useUiStore';
import { Callout } from '../../../shared/components/Callout';
import { DataTable } from '../../../shared/components/DataTable';
import { ModalDialog } from '../../../shared/components/ModalDialog';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { adminRepository } from '../data/adminRepository';

export const ActionStandardsPage: React.FC = () => {
  const showToast = useUiStore((s) => s.showToast);
  const [backendStandards, setBackendStandards] = useState<
    Record<ProposedActionType, ActionStandardRule> | null
  >(null);
  const [customStandards, setCustomStandards] = useState<CustomActionStandard[]>([]);

  // Modal state for proposing / adding an Action Standard
  const [isModalOpen, setModalOpen] = useState(false);
  const [proposedAction, setProposedAction] = useState('');
  const [standardId, setStandardId] = useState('');
  const [channelsText, setChannelsText] = useState('TP2, TP3, Oil_temperature, Motor_current, LPS, Oil_level');
  const [freshCycles, setFreshCycles] = useState('90');
  const [requiresInsp, setRequiresInsp] = useState(false);
  const [requiresBaseline, setRequiresBaseline] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const load = useCallback(() => {
    void adminRepository
      .getStandards()
      .then((res) => {
        setBackendStandards(res.standards);
        setCustomStandards(res.custom_standards || []);
      })
      .catch((err) => {
        showToast(err instanceof Error ? err.message : 'Unable to load action standards.', 'alert');
      });
  }, [showToast]);

  useEffect(() => {
    load();
  }, [load]);

  const rows = ILLUSTRATIVE_STANDARD_ROWS.map((row, idx) => {
    const keys: ProposedActionType[] = [
      'INSPECT_COMPRESSOR',
      'CONTINUE_OPERATION',
      'POST_REPAIR_RESTART',
      'ISOLATE_OR_REPAIR',
    ];
    const rule = backendStandards?.[keys[idx]];
    if (!rule) return row;
    return [
      row[0],
      `${rule.standard_id} v${rule.version}`,
      row[2],
      row[3],
      `Channels [${rule.required_channels.join(', ')}] · TTL ${rule.freshness_ttl_seconds}s`,
      rule.requires_independent_inspection ? 'Mandatory distinct provenance_group' : 'Not required',
      row[6],
      row[7],
    ];
  });

  customStandards.forEach((cs) => {
    rows.push([
      cs.proposed_action,
      `${cs.standard_id} v${cs.version}`,
      `Required channels: ${cs.required_channels.join(', ')}`,
      'Configured via governance',
      `Max ${cs.freshness_max_cycles} cycles (${cs.freshness_ttl_seconds}s)`,
      cs.requires_independent_inspection ? 'Mandatory distinct provenance_group' : 'Not required',
      cs.requires_verified_baseline ? 'Requires verified baseline' : 'Evaluation only',
      cs.rule_source,
    ]);
  });

  const openModal = () => {
    setProposedAction('');
    setStandardId(`STD-COMP-CUSTOM-${customStandards.length + 1}`);
    setChannelsText('TP2, TP3, Oil_temperature, Motor_current');
    setFreshCycles('90');
    setRequiresInsp(false);
    setRequiresBaseline(false);
    setFormError(null);
    setModalOpen(true);
  };

  const handleCreate = async () => {
    if (!proposedAction.trim() || !standardId.trim()) {
      setFormError('Proposed action and Standard ID are required.');
      showToast('Please enter Proposed Action and Standard ID.', 'warning');
      return;
    }
    const channels = channelsText
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
    if (channels.length === 0) {
      setFormError('Specify at least one sensor channel.');
      return;
    }

    setSaving(true);
    try {
      await adminRepository.createStandard({
        proposed_action: proposedAction.trim(),
        standard_id: standardId.trim(),
        version: '1.0.0',
        required_channels: channels,
        freshness_max_cycles: Math.max(1, Number(freshCycles) || 10),
        freshness_ttl_seconds: Math.max(60, (Number(freshCycles) || 10) * 60),
        requires_independent_inspection: requiresInsp,
        requires_verified_baseline: requiresBaseline,
        rule_source: 'CLIENT_AGREED_DRAFT',
      });
      setModalOpen(false);
      showToast(
        `Standard ${standardId.trim()} saved. Frozen pilot standards remain unchanged.`,
        'success'
      );
      load();
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Unable to save action standard.', 'alert');
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <PageHeader
        eyebrow="AUTHORITY CONFIGURATION"
        title="Actions & standards"
        subtitle="One standard per proposed action: what evidence is required, how fresh, and what blocks authority."
        action={
          <button type="button" className="btn primary" onClick={openModal}>
            ＋ Add action
          </button>
        }
      />

      <SectionCard
        title="Versioned action standards"
        extra={<StatusTag label="PROVISIONAL ILLUSTRATIVE + CONFIGURED" tone="amber" />}
      >
        <DataTable
          wrap
          headers={[
            'Proposed action',
            'Standard & version',
            'Required evidence',
            'Acceptable alternatives',
            'Freshness',
            'Independent confirmation',
            'Timing / WAIT rule',
            'What blocks ACT',
          ]}
          rows={rows}
        />
      </SectionCard>

      <Callout variant="warn">
        <b>Source of every rule:</b> MetroPT-3 compressor standards (
        <code>STD-COMP-INSP-v1</code>, <code>STD-COMP-CONT-v1</code>,{' '}
        <code>STD-COMP-RESTART-v1</code>, <code>STD-COMP-REPAIR-v1</code>) are currently marked{' '}
        <b>PROVISIONAL ILLUSTRATIVE</b> until client confirmation freezes final thresholds.
      </Callout>

      <div style={{ marginTop: '10px' }}>
        <Callout>
          Standards are versioned. An issued Decision Record preserves the exact standard version
          used at evaluation time.
        </Callout>
      </div>

      <ModalDialog
        isOpen={isModalOpen}
        title="Add Action Standard"
        subtitle="Define a versioned evidence standard (stored separately from frozen pilot standards)."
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
              onClick={() => void handleCreate()}
              disabled={saving}
            >
              {saving ? 'Saving...' : 'Save standard'}
            </button>
          </>
        }
      >
        <div className="modal-grid">
          <div>
            <label className="plabel" htmlFor="stdActionInput">
              Proposed Action Name *
            </label>
            <input
              id="stdActionInput"
              type="text"
              className="modal-input"
              placeholder="e.g. CLEAN_HYDRAULIC_VALVE"
              value={proposedAction}
              onChange={(e) => {
                setProposedAction(e.target.value);
                if (formError) setFormError(null);
              }}
            />
          </div>
          <div>
            <label className="plabel" htmlFor="stdIdInput">
              Standard ID *
            </label>
            <input
              id="stdIdInput"
              type="text"
              className="modal-input"
              value={standardId}
              onChange={(e) => {
                setStandardId(e.target.value);
                if (formError) setFormError(null);
              }}
            />
          </div>
          <div>
            <label className="plabel" htmlFor="stdChannelsInput">
              Required Channels (comma-separated)
            </label>
            <input
              id="stdChannelsInput"
              type="text"
              className="modal-input"
              value={channelsText}
              onChange={(e) => setChannelsText(e.target.value)}
            />
          </div>
          <div>
            <label className="plabel" htmlFor="stdCyclesInput">
              Freshness Max Cycles
            </label>
            <input
              id="stdCyclesInput"
              type="number"
              min={1}
              className="modal-input"
              value={freshCycles}
              onChange={(e) => setFreshCycles(e.target.value)}
            />
          </div>
          <label style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '12px' }}>
            <input
              type="checkbox"
              checked={requiresInsp}
              onChange={(e) => setRequiresInsp(e.target.checked)}
            />
            Require independent physical inspection (distinct provenance_group)
          </label>
          <label style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '12px' }}>
            <input
              type="checkbox"
              checked={requiresBaseline}
              onChange={(e) => setRequiresBaseline(e.target.checked)}
            />
            Require verified baseline
          </label>
          {formError ? <div className="form-error">{formError}</div> : null}
        </div>
      </ModalDialog>
    </>
  );
};
