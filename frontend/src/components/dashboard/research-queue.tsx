'use client';

import { FormEvent, useCallback, useEffect, useRef, useState } from 'react';
import { researchApi, researchLabels, ResearchCandidate, ResearchInput } from '../../lib/research-api';

const blank = (): ResearchInput => ({
  name: '', location: '', category: '', source_url: '', observed_on: '',
  observation: '', proposed_service: '', benefit_hypothesis: '',
  contact_page_url: null, reviewed_public_business_record: false,
});

type TextField = Exclude<keyof ResearchInput, 'reviewed_public_business_record'>;
const inputClass = 'premium-input w-full px-3 py-2.5 text-sm';
const labelClass = 'block text-sm font-medium text-[var(--text-secondary)] space-y-1.5';

function EvidenceValue({ label, value }: { label: string; value: string | null }) {
  return (
    <div>
      <dt className="text-xs font-semibold uppercase tracking-wide text-[var(--text-secondary)]">{label}</dt>
      <dd className="mt-1 text-sm whitespace-pre-wrap break-words">{value || 'Not supplied'}</dd>
    </div>
  );
}

function downloadSavedBrief(record: ResearchCandidate) {
  // Serialize only the displayed saved record, not the editable form or the lead list.
  const sections: [string, string | null][] = [
    ['Business', record.name],
    ['Location / branch', record.location],
    ['Category', record.category],
    ['Observed on', record.observed_on],
    ['Public evidence page', record.source_url],
    ['Contact page (not a verified recipient)', record.contact_page_url],
    ['Observation', record.observation],
    ['Proposed service', record.proposed_service],
    ['Benefit hypothesis (not measured)', record.benefit_hypothesis],
  ];
  const text = [
    'Orpaq evidence review brief',
    'Status: Needs review',
    'Saved revision: ' + record.revision,
    'This is a manual review record, not a qualified lead or outreach message.',
    ...sections.map(([label, value]) => label + ':\n' +
      (value || 'Not supplied').split(/\r?\n/).map(line => '  ' + line).join('\n')),
  ].join('\n\n') + '\n';

  const link = document.createElement('a');
  const url = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }));
  try {
    link.href = url;
    link.download = 'orpaq-review-revision-' + record.revision + '.txt';
    document.body.appendChild(link);
    link.click();
  } finally {
    link.remove();
    // Give the browser time to take ownership of the local download.
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}

function mergeRecords(current: ResearchCandidate[], incoming: ResearchCandidate[]): ResearchCandidate[] {
  const indexed = new Map(current.map(record => [record.id, record]));
  for (const record of incoming) {
    if ((indexed.get(record.id)?.revision ?? 0) <= record.revision) indexed.set(record.id, record);
  }
  // Match the backend's descending timestamp and UUID order, including ties.
  const descending = (a: string, b: string) => a === b ? 0 : a < b ? 1 : -1;
  return Array.from(indexed.values()).sort((a, b) => descending(a.created_at, b.created_at) || descending(a.id, b.id));
}

export function ResearchQueue() {
  const [form, setForm] = useState<ResearchInput>(blank);
  const [records, setRecords] = useState<ResearchCandidate[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadingOlder, setLoadingOlder] = useState(false);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [olderError, setOlderError] = useState('');
  const [saving, setSaving] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [listError, setListError] = useState('');
  const [saveError, setSaveError] = useState('');
  const [downloadError, setDownloadError] = useState('');
  const [notice, setNotice] = useState('');
  const [editing, setEditing] = useState<{ id: string; revision: number } | null>(null);
  const loadGeneration = useRef(0);
  const saveInFlight = useRef(false);
  const olderInFlight = useRef(false);

  const refresh = useCallback(async () => {
    if (saveInFlight.current || olderInFlight.current) return;
    const generation = ++loadGeneration.current;
    setLoading(true);
    setListError('');
    setOlderError('');
    try {
      const result = await researchApi.list();
      if (generation === loadGeneration.current) {
        setRecords(result.candidates);
        setNextCursor(result.nextCursor);
        setLoaded(true);
      }
    } catch (error) {
      if (generation === loadGeneration.current) setListError(error instanceof Error ? error.message : 'Could not read local research.');
    } finally {
      if (generation === loadGeneration.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
    return () => { loadGeneration.current += 1; };
  }, [refresh]);

  const loadOlder = async () => {
    if (!nextCursor || loading || listError || saveInFlight.current || olderInFlight.current) return;
    const generation = loadGeneration.current;
    olderInFlight.current = true;
    setLoadingOlder(true);
    setOlderError('');
    try {
      const page = await researchApi.list(nextCursor);
      if (generation === loadGeneration.current) {
        setRecords(previous => mergeRecords(previous, page.candidates));
        setNextCursor(page.nextCursor);
      }
    } catch (error) {
      if (generation === loadGeneration.current) {
        setOlderError(error instanceof Error ? error.message : 'Could not read older research.');
      }
    } finally {
      olderInFlight.current = false;
      if (generation === loadGeneration.current) setLoadingOlder(false);
    }
  };

  const change = (field: TextField, value: string) => {
    setForm(previous => ({ ...previous, [field]: field === 'contact_page_url' && !value.trim() ? null : value }));
  };

  const hasDraft = Object.values(form).some(value => typeof value === 'string' ? value.trim().length > 0 : value === true);
  const discardDraft = () => {
    setForm(blank());
    setEditing(null);
    setSaveError('');
    setNotice('');
  };
  const startCorrection = (record: ResearchCandidate) => {
    if (editing || hasDraft || saving || loading) return;
    setEditing({ id: record.id, revision: record.revision });
    setForm({
      name: record.name, location: record.location, category: record.category,
      source_url: record.source_url, contact_page_url: record.contact_page_url,
      observed_on: record.observed_on, observation: record.observation,
      proposed_service: record.proposed_service, benefit_hypothesis: record.benefit_hypothesis,
      reviewed_public_business_record: false,
    });
    setSaveError('');
    setNotice('');
    document.getElementById('manual-research')?.scrollIntoView?.({ block: 'start' });
  };

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (saveInFlight.current || olderInFlight.current || loading || !loaded || listError || !form.reviewed_public_business_record) return;
    saveInFlight.current = true;
    setSaving(true);
    setSaveError('');
    setNotice('');
    try {
      const result = editing
        ? { candidate: await researchApi.correct(editing.id, editing.revision, form), created: false }
        : await researchApi.save(form);
      setRecords(previous => mergeRecords(previous, [result.candidate]));
      setNotice(editing ? 'Correction saved. This record still needs review.' : result.created ? 'Saved to the local review queue.' : 'Already saved; no duplicate was created.');
      setForm(blank());
      setEditing(null);
    } catch (error) {
      setSaveError(error instanceof Error ? error.message : 'Save was not confirmed.');
    } finally {
      saveInFlight.current = false;
      setSaving(false);
    }
  };

  const exportBrief = (record: ResearchCandidate) => {
    setDownloadError('');
    try {
      downloadSavedBrief(record);
    } catch {
      setDownloadError('Could not start the download. Your saved record and any draft were not changed.');
    }
  };

  const input = (field: TextField, type = 'text', optional = false, maxLength = 200) => (
    <label className={labelClass}>
      <span>{researchLabels[field]}{optional ? ' (optional)' : ''}</span>
      <input name={field} type={type} value={form[field] ?? ''} required={!optional}
        readOnly={Boolean(editing && (field === 'name' || field === 'location'))}
        minLength={type === 'text' ? 2 : undefined} maxLength={type === 'date' ? undefined : maxLength}
        onChange={event => change(field, event.target.value)} className={inputClass} />
    </label>
  );

  const textarea = (field: 'observation' | 'proposed_service' | 'benefit_hypothesis', placeholder: string) => (
    <label className={labelClass}>
      <span>{researchLabels[field]}</span>
      <textarea name={field} value={form[field]} onChange={event => change(field, event.target.value)}
        required minLength={10} maxLength={1200} rows={3} placeholder={placeholder} className={inputClass + ' resize-y'} />
    </label>
  );

  return (
    <section id="manual-research" aria-labelledby="research-title" className="surface-card p-5 md:p-8 mb-8">
      <div className="flex flex-col sm:flex-row sm:justify-between sm:items-start gap-4 mb-6">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-[var(--accent-primary)]">Local qualification</p>
          <h2 id="research-title" className="mt-1 text-2xl font-bold tracking-tight">Evidence review queue</h2>
          <p className="mt-2 text-sm max-w-2xl text-[var(--text-secondary)]">
            Record what you personally verified about a public business, the service you could offer, and why it may help.
            This queue does not score leads, discover businesses, or send outreach.
          </p>
        </div>
        <button type="button" onClick={() => void refresh()} disabled={loading || loadingOlder || saving}
          title="Start again from the newest saved records"
          className="px-4 py-2 rounded-lg border border-[var(--border-color)] text-sm disabled:opacity-50 self-start">
          {loading ? 'Loading…' : 'Refresh research'}
        </button>
      </div>
      {listError && <p role="alert" className="mb-4 p-3 rounded-lg border border-[var(--danger)] text-sm">{listError}</p>}
      <form onSubmit={submit} className="space-y-4" aria-label={editing ? 'Correct reviewed public business' : 'Record reviewed public business'}>
        {editing && <p role="status" className="p-3 rounded-lg border border-[var(--accent-primary)] text-sm">
          Correcting {form.name} · revision {editing.revision}. Business name and location stay fixed; review the current evidence again.
        </p>}
        <fieldset disabled={saving} className="space-y-4 min-w-0">
          <legend className="sr-only">Manual research evidence</legend>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {input('name')}{input('location')}{input('category')}
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {input('source_url', 'url', false, 2048)}{input('contact_page_url', 'url', true, 2048)}
            {input('observed_on', 'date')}
          </div>
          {textarea('observation', 'Describe a specific public page or process you observed.')}
          {textarea('proposed_service', 'Suggest a concrete improvement for that process.')}
          {textarea('benefit_hypothesis', 'Explain how it might reduce work, costs or customer friction, without promising results.')}
          <label className="flex items-start gap-3 text-sm leading-relaxed">
            <input type="checkbox" name="reviewed_public_business_record" checked={form.reviewed_public_business_record}
              required onChange={event => setForm(previous => ({ ...previous, reviewed_public_business_record: event.target.checked }))}
              className="mt-1 accent-[var(--accent-primary)]" />
            <span>I personally reviewed this public organization record. No private personal details or unverified contact information are included.</span>
          </label>
        </fieldset>
        <div className="flex flex-wrap items-center gap-3">
          <button type="submit" disabled={saving || loading || loadingOlder || !loaded || Boolean(listError) || !form.reviewed_public_business_record}
            className="btn-primary px-4 py-2.5 text-sm disabled:opacity-50 disabled:cursor-not-allowed">
            {saving ? 'Saving…' : editing ? 'Save correction' : 'Save for review'}
          </button>
          {(editing || hasDraft) && <button type="button" onClick={discardDraft} disabled={saving}
            className="px-4 py-2 rounded-lg border border-[var(--border-color)] text-sm disabled:opacity-50">
            {editing ? 'Discard correction draft' : 'Discard draft'}
          </button>}
          <span className="text-xs text-[var(--text-secondary)]">Stored in local SQLite · No outreach</span>
        </div>
        {saveError && <p role="alert" className="p-3 border border-[var(--danger)] rounded-lg text-sm">{saveError}</p>}
        {notice && <p role="status" className="p-3 border border-[var(--accent-primary)] rounded-lg text-sm">{notice}</p>}
      </form>

      <div className="mt-8 border-t border-[var(--border-color)] pt-6">
        <h3 className="text-lg font-semibold">Saved research <span className="text-sm font-normal text-[var(--text-secondary)]">({records.length} shown)</span></h3>
        {loading && <p role="status" className="mt-3 text-sm text-[var(--text-secondary)]">Reading local records…</p>}
        {!loading && !listError && loaded && !records.length && <p className="mt-3 text-sm text-[var(--text-secondary)]">No reviewed research recorded yet.</p>}
        {downloadError && <p role="alert" className="mt-3 text-sm text-[var(--danger)]">{downloadError}</p>}
        <div className="mt-4 grid grid-cols-1 xl:grid-cols-2 gap-4">
          {records.map(record => (
            <article key={record.id} className="min-w-0 rounded-xl border border-[var(--border-color)] p-4 bg-[var(--bg-primary)]">
              <div className="flex flex-wrap items-start justify-between gap-2 mb-2">
                <div className="min-w-0">
                  <h4 className="font-semibold break-words">{record.name}</h4>
                  <p className="text-sm text-[var(--text-secondary)] break-words">{record.category} · {record.location}</p>
                </div>
                <div className="flex flex-col items-start gap-2">
                  <span className="badge border border-[var(--accent-primary)] text-[var(--accent-primary)]">Needs review</span>
                  <span className="text-xs text-[var(--text-secondary)]">Revision {record.revision}</span>
                  <button type="button" onClick={() => startCorrection(record)} disabled={Boolean(editing) || hasDraft || saving || loading}
                    className="px-3 py-1.5 border border-[var(--border-color)] rounded-lg text-sm disabled:opacity-50">
                    Correct evidence
                  </button>
                  <button type="button" onClick={() => exportBrief(record)}
                    className="px-3 py-1.5 border border-[var(--border-color)] rounded-lg text-sm">
                    Download saved brief
                  </button>
                </div>
              </div>
              <dl className="mt-4 space-y-3">
                <EvidenceValue label="Observed on" value={record.observed_on} />
                <EvidenceValue label="Public evidence page" value={record.source_url} />
                <EvidenceValue label="Contact page (not a verified recipient)" value={record.contact_page_url} />
                <EvidenceValue label="Observation" value={record.observation} />
                <EvidenceValue label="Proposed service" value={record.proposed_service} />
                <EvidenceValue label="Benefit hypothesis · not measured" value={record.benefit_hypothesis} />
              </dl>
            </article>
          ))}
        </div>
        {olderError && <p role="alert" className="mt-3 text-sm text-[var(--danger)]">{olderError}</p>}
        {nextCursor && <button type="button" onClick={() => void loadOlder()}
          disabled={loading || loadingOlder || saving || Boolean(listError)}
          className="mt-4 px-4 py-2 rounded-lg border border-[var(--border-color)] text-sm disabled:opacity-50">
          {loadingOlder ? 'Loading older research…' : 'Load older research'}
        </button>}
      </div>
    </section>
  );
}
