import React, { useState } from 'react';
import {
  CHAIN_LABELS,
  ENABLE_SANDBOX_CONTROLS,
  VISIBLE_CHAINS_BY_ROLE,
  ZERO_HASH_64,
} from '../../../core/constants/appConstants';
import type {
  ChainVerificationResponse,
  ExportedDemoRecordPackage,
} from '../../../core/models/authority';
import { useLedgerStore } from '../../../core/store/useLedgerStore';
import { useUiStore } from '../../../core/store/useUiStore';
import { canonicalJson } from '../../../core/utils/canonicalJson';
import { sha256Hex } from '../../../core/utils/sha256';
import { Callout } from '../../../shared/components/Callout';
import { DataTable } from '../../../shared/components/DataTable';
import { PageHeader } from '../../../shared/components/PageHeader';
import { SectionCard } from '../../../shared/components/SectionCard';
import { StatusTag } from '../../../shared/components/StatusTag';
import { insurerRepository } from '../data/insurerRepository';

interface FileVerifyState {
  ok: boolean;
  error?: string;
  hashOk?: boolean;
  linkOk?: boolean;
  sameAsLedger?: boolean;
  recomputed?: string;
  fileHash?: string;
}

export const VerifyIntegrityPage: React.FC = () => {
  const ledger = useLedgerStore((s) => s.ledger);
  const vChain = useLedgerStore((s) => s.verifyChainId);
  const vIdx = useLedgerStore((s) => s.verifyTargetIdx);
  const verifyResult = useLedgerStore((s) => s.verifyResult);
  const tamperNote = useLedgerStore((s) => s.tamperNote);
  const setVChain = useLedgerStore((s) => s.setVerifyChainId);
  const setVIdx = useLedgerStore((s) => s.setVerifyTargetIdx);
  const runVerify = useLedgerStore((s) => s.runVerify);
  const tamperEntry = useLedgerStore((s) => s.tamperEntry);
  const restoreChain = useLedgerStore((s) => s.restoreChain);
  const showToast = useUiStore((s) => s.showToast);

  const [fileResult, setFileResult] = useState<FileVerifyState | null>(null);
  const [backendVerifyResult, setBackendVerifyResult] = useState<ChainVerificationResponse | null>(
    null
  );
  const [verifyingBackend, setVerifyingBackend] = useState(false);

  const availableChains = VISIBLE_CHAINS_BY_ROLE.insurer;
  const entries = ledger[vChain] || [];
  const safeIdx = entries.length > 0 ? Math.min(vIdx, entries.length - 1) : 0;

  const handleVerifyLiveBackend = async () => {
    setVerifyingBackend(true);
    try {
      const records = await insurerRepository.getRecords();
      const res = await insurerRepository.verifyChain({ records });
      setBackendVerifyResult(res);
      showToast(
        res.verified
          ? `Live backend chain verified (${res.entries.length} records).`
          : `Live backend chain verification failed: ${res.reason}`,
        res.verified ? 'success' : 'alert'
      );
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : 'Unable to verify backend record chain.',
        'alert'
      );
    } finally {
      setVerifyingBackend(false);
    }
  };

  const handleRunVerify = () => {
    const res = runVerify(vChain);
    showToast(res.ok ? 'Verification passed.' : 'Verification FAILED.', res.ok ? 'success' : 'alert');
  };

  const handleTamper = (kind: 'byte' | 'swap' | 'remove') => {
    const err = tamperEntry(vChain, safeIdx, kind);
    if (err) {
      showToast(err, 'warning');
      return;
    }
    const labelMap = {
      byte: 'Tampered 1 byte in stored record. Click "Verify chain" to verify detection.',
      swap: 'Swapped adjacent entries in stored chain. Click "Verify chain" to verify detection.',
      remove: 'Removed entry from stored chain. Click "Verify chain" to verify detection.',
    };
    showToast(labelMap[kind], 'warning');
  };

  const handleRestore = () => {
    restoreChain(vChain);
    showToast('Original chain restored.');
  };

  const handleFileUpload = (file: File | null) => {
    if (!file) return;
    const reader = new FileReader();
    reader.onload = async () => {
      try {
        const parsed = JSON.parse(String(reader.result)) as ExportedDemoRecordPackage;
        if (parsed.backend_record) {
          const bRec = parsed.backend_record;
          const [verifyRes, liveList] = await Promise.all([
            insurerRepository.verifyChain({ records: [bRec] }),
            insurerRepository.getRecords(),
          ]);
          const firstEntry = verifyRes.entries[0];
          const hashOk = Boolean(
            firstEntry?.content_hash_match &&
              firstEntry?.chain_link_match &&
              verifyRes.verified &&
              parsed.hash === bRec.block_hash
          );
          const liveMatch = liveList.find((r) => r.record_id === bRec.record_id);
          const sameAsLedger = Boolean(
            liveMatch &&
              liveMatch.block_hash === bRec.block_hash &&
              liveMatch.canonical_data_sha256 === bRec.canonical_data_sha256
          );
          let linkOk = false;
          if (bRec.block_index <= 1) {
            linkOk = bRec.previous_hash === ZERO_HASH_64;
          } else {
            const pred = liveList.find((r) => r.block_index === bRec.block_index - 1);
            linkOk = pred
              ? bRec.previous_hash === pred.block_hash
              : Boolean(liveMatch && liveMatch.previous_hash === bRec.previous_hash);
          }
          setFileResult({
            ok: hashOk && linkOk && sameAsLedger,
            hashOk,
            linkOk,
            sameAsLedger,
            recomputed: liveMatch?.block_hash || bRec.block_hash,
            fileHash: parsed.hash,
          });
          return;
        }
        const recomputed = sha256Hex(canonicalJson(parsed.entry));
        const hashOk = recomputed === parsed.hash;
        const chainArr = ledger[parsed.chain_id] || [];
        const live = chainArr[parsed.position - 1];
        const prevLive = parsed.position > 1 ? chainArr[parsed.position - 2] : null;
        const expectedPrev =
          parsed.position > 1 ? (prevLive ? prevLive.hash : null) : ZERO_HASH_64;
        const linkOk = expectedPrev !== null && parsed.entry.prev_hash === expectedPrev;
        const sameAsLedger = Boolean(live && live.hash === parsed.hash);
        setFileResult({
          ok: hashOk && linkOk && sameAsLedger,
          hashOk,
          linkOk,
          sameAsLedger,
          recomputed,
          fileHash: parsed.hash,
        });
      } catch {
        setFileResult({
          ok: false,
          error: 'The file could not be read as a Lotew decision record.',
        });
      }
    };
    reader.readAsText(file);
  };

  return (
    <>
      <PageHeader
        eyebrow="INTEGRITY CHECK"
        title="Verify record chain"
        subtitle="Recompute SHA-256 hashes and chain links for the records you choose."
      />

      <SectionCard title="Verification terminal">
        <div style={{ marginBottom: '12px' }}>
          <Callout variant="warn">
            <b>Notice:</b> A matching SHA-256 digest confirms stored record content and chain links are unchanged.
          </Callout>
        </div>

        {ENABLE_SANDBOX_CONTROLS ? (
          <>
            <div style={{ marginBottom: '10px' }}>
              <label htmlFor="verifyChainSelect" className="small muted" style={{ marginRight: '8px' }}>
                Chain:
              </label>
              <select
                id="verifyChainSelect"
                value={vChain}
                onChange={(e) => setVChain(e.target.value)}
                style={{
                  padding: '6px 10px',
                  borderRadius: '6px',
                  border: '1px solid var(--border)',
                  fontSize: '12px',
                }}
              >
                {availableChains.map((c) => (
                  <option key={c} value={c}>
                    {CHAIN_LABELS[c]}
                  </option>
                ))}
              </select>
            </div>

            {!verifyResult ? (
              <div className="verify-status pending">
                <div className="verify-icon">!</div>
                <div>
                  <b>Not verified yet</b>
                  <div className="small muted">
                    Press &quot;Verify chain&quot; to recompute every hash and link in the chosen chain.
                  </div>
                </div>
              </div>
            ) : (
              <div className={`verify-status ${verifyResult.ok ? 'pass' : 'fail'}`}>
                <div className="verify-icon">{verifyResult.ok ? '✓' : '✗'}</div>
                <div>
                  <b>{verifyResult.ok ? 'Verification passed' : 'VERIFICATION FAILED'}</b>
                  <div className="small muted">
                    {verifyResult.ok
                      ? 'Every hash was recomputed from the record content. Every link and the chain head match the trusted head.'
                      : verifyResult.problems.join(' · ')}
                  </div>
                </div>
              </div>
            )}

            {verifyResult ? (
              <>
                <DataTable
                  headers={['#', 'Entry', 'Content hash', 'Link to previous', 'Position']}
                  rows={verifyResult.rows.map((x) => [
                    x.seq,
                    <span key={`${x.seq}-id`} className="hash-cell">
                      {x.id}
                    </span>,
                    <StatusTag
                      key={`${x.seq}-h`}
                      label={x.hashOk ? 'Match' : 'MISMATCH'}
                      tone={x.hashOk ? 'green' : 'redtag'}
                    />,
                    <StatusTag
                      key={`${x.seq}-l`}
                      label={x.linkOk ? 'Match' : 'BROKEN'}
                      tone={x.linkOk ? 'green' : 'redtag'}
                    />,
                    <StatusTag
                      key={`${x.seq}-p`}
                      label={x.seqOk ? 'OK' : 'OUT OF ORDER'}
                      tone={x.seqOk ? 'green' : 'redtag'}
                    />,
                  ])}
                />
                <div className="small muted" style={{ marginTop: '6px' }}>
                  Trusted head: <span className="hash-cell">{verifyResult.expectedHead}</span> · length{' '}
                  {verifyResult.expectedLen}
                </div>
              </>
            ) : null}
          </>
        ) : null}

        <div className="actions" style={{ marginTop: '10px' }}>
          {ENABLE_SANDBOX_CONTROLS ? (
            <button
              type="button"
              className="btn"
              onClick={handleRunVerify}
            >
              Verify local chain
            </button>
          ) : null}
          <button
            type="button"
            className="btn primary"
            onClick={() => void handleVerifyLiveBackend()}
            disabled={verifyingBackend}
          >
            {verifyingBackend ? 'Verifying API...' : 'Verify live backend chain (API)'}
          </button>
        </div>

        {backendVerifyResult ? (
          <div style={{ marginTop: '14px' }}>
            <div className={`verify-status ${backendVerifyResult.verified ? 'pass' : 'fail'}`}>
              <div className="verify-icon">{backendVerifyResult.verified ? '✓' : '✗'}</div>
              <div>
                <b>
                  {backendVerifyResult.verified
                    ? 'Live Backend Chain Verified'
                    : 'LIVE BACKEND VERIFICATION FAILED'}
                </b>
                <div className="small muted">{backendVerifyResult.reason}</div>
              </div>
            </div>
            <DataTable
              headers={['#', 'Record ID', 'Content hash', 'Chain link', 'Status']}
              rows={backendVerifyResult.entries.map((e) => [
                e.block_index,
                <span key={`${e.record_id}-bid`} className="hash-cell">
                  {e.record_id}
                </span>,
                <StatusTag
                  key={`${e.record_id}-bh`}
                  label={e.content_hash_match ? 'Match' : 'MISMATCH'}
                  tone={e.content_hash_match ? 'green' : 'redtag'}
                />,
                <StatusTag
                  key={`${e.record_id}-bl`}
                  label={e.chain_link_match ? 'Match' : 'BROKEN'}
                  tone={e.chain_link_match ? 'green' : 'redtag'}
                />,
                <StatusTag
                  key={`${e.record_id}-bs`}
                  label={e.status}
                  tone={e.status === 'OK' ? 'green' : 'redtag'}
                />,
              ])}
            />
          </div>
        ) : null}
      </SectionCard>

      {ENABLE_SANDBOX_CONTROLS ? (
        <SectionCard title="Tamper test (sandbox)">
          <p className="small muted">
            Change the stored ledger and verify again. A change to a committed record must make
            verification fail.
          </p>

          <div className="field" style={{ maxWidth: '380px' }}>
            <label htmlFor="tamperRecordSelect">Record</label>
            <select
              id="tamperRecordSelect"
              value={safeIdx}
              onChange={(e) => setVIdx(Number(e.target.value))}
            >
              {entries.map((entry, idx) => (
                <option key={idx} value={idx}>
                  #{entry.seq} ·{' '}
                  {entry.entry_type === 'decision_record' ? entry.record_id : entry.event_id}
                </option>
              ))}
            </select>
          </div>

          <div className="actions">
            <button type="button" className="btn red" onClick={() => handleTamper('byte')}>
              Change one character in this record
            </button>
            <button type="button" className="btn red" onClick={() => handleTamper('swap')}>
              Swap this record with the next
            </button>
            <button type="button" className="btn red" onClick={() => handleTamper('remove')}>
              Remove this record
            </button>
            <button type="button" className="btn good" onClick={handleRestore}>
              Restore original chain
            </button>
          </div>

          {tamperNote ? (
            <div className="small" style={{ marginTop: '8px', color: '#bd4b4b' }}>
              {tamperNote}
            </div>
          ) : null}
        </SectionCard>
      ) : null}

      <SectionCard title="Verify an exported file">
        <p className="small muted">
          Export a record from Decision record packs and upload it here to verify its SHA-256 content hash and chain link.
        </p>
        <div className="field" style={{ maxWidth: 420 }}>
          <label htmlFor="verifyRecordFileInput">Exported record (.json)</label>
          <input
            id="verifyRecordFileInput"
            type="file"
            accept=".json"
            onChange={(e) => handleFileUpload(e.target.files?.[0] ?? null)}
          />
        </div>

        {fileResult ? (
          <div style={{ marginTop: '10px' }}>
            {fileResult.error ? (
              <div className="verify-status fail">
                <div className="verify-icon">✗</div>
                <div>
                  <b>{fileResult.error}</b>
                </div>
              </div>
            ) : (
              <div className={`verify-status ${fileResult.ok ? 'pass' : 'fail'}`}>
                <div className="verify-icon">{fileResult.ok ? '✓' : '✗'}</div>
                <div>
                  <b>{fileResult.ok ? 'File verified' : 'FILE VERIFICATION FAILED'}</b>
                  <div className="small muted">
                    Content hash recomputed from the file:{' '}
                    {fileResult.hashOk ? 'matches' : <b>DOES NOT MATCH</b>}
                    <br />
                    Link to previous record in the chain:{' '}
                    {fileResult.linkOk ? 'matches' : <b>DOES NOT MATCH</b>}
                    <br />
                    Same record as in the current ledger:{' '}
                    {fileResult.sameAsLedger ? 'yes' : <b>NO</b>}
                  </div>
                  <div className="hash-cell" style={{ marginTop: '4px', wordBreak: 'break-all' }}>
                    Recomputed: {fileResult.recomputed}
                    <br />
                    In file: {fileResult.fileHash}
                  </div>
                </div>
              </div>
            )}
          </div>
        ) : null}
      </SectionCard>
    </>
  );
};
