import { FileUp } from 'lucide-react';
import { useState, type ChangeEvent } from 'react';
import { download, request, useAction, useData } from '../api';
import { count, importButton, KINDS } from '../logic';
import type { FileCheck, ImportGuide, ImportKind, ImportResult } from '../types';
import { ErrorNote, Panel } from './ui';

const PLACES: ImportKind[] = ['hospitals', 'shelters', 'teams'];
const MAX_BYTES = 5_000_000;

/** Adds many rows from one file. The server checks the file first, and nothing is saved until the official presses the button. */
export default function ImportPanel({ kind, onKind, onDone }: { kind: ImportKind; onKind: (k: ImportKind) => void; onDone: () => void }) {
  const { data: guide, error, reload } = useData<ImportGuide>('/import');
  const [file, setFile] = useState<{ name: string; content: Blob }>();
  const [found, setFound] = useState<FileCheck>();
  const [replace, setReplace] = useState(false);
  const [skip, setSkip] = useState(false);
  const [saved, setSaved] = useState<ImportResult>();
  const { busy, error: problem, run } = useAction();
  const about = guide?.kinds[kind];
  const isPlace = PLACES.includes(kind);
  const present = guide?.places[kind as 'hospitals']?.total ?? 0;

  const missing = (found?.defaults ?? []).map((d) => ({ ...d, rows: replace ? d.all : d.new })).filter((d) => d.rows > 0);

  const forget = () => { setFile(undefined); setFound(undefined); setSkip(false); setReplace(false); };
  const query = (f: string, options = '') => `?filename=${encodeURIComponent(f.slice(-200))}${options}`;
  const choose = (e: ChangeEvent<HTMLInputElement>) => {
    const picked = e.target.files?.[0];
    e.target.value = ''; // so that the same file can be chosen again after a correction
    if (!picked) return;
    forget();
    setSaved(undefined);
    run(async () => {
      if (picked.size > MAX_BYTES) throw new Error('The file is larger than 5 MB. Split it and try again.');
      const content = new Blob([await picked.arrayBuffer()]);
      setFound(await request<FileCheck>(`/import/${kind}/check${query(picked.name)}`, 'POST', content));
      setFile({ name: picked.name, content });
    });
  };
  const save = () => file && run(async () => {
    setSaved(await request<ImportResult>(`/import/${kind}${query(file.name, `&replace=${replace}&skip_bad=${skip}`)}`, 'POST', file.content));
    forget();
    reload();
    onDone();
  });

  return (
    <div className="split">
      <Panel title="Add data from a file" icon={<FileUp size={18} color="var(--accent-cyan)" />}>
        <p>Add your own data with a CSV, Excel (.xlsx), JSON or GeoJSON file. The file is checked first, and nothing is saved until you confirm.</p>
        <div className="row end">
          <label>What is in the file?
            <select value={kind} disabled={busy} onChange={(e) => { onKind(e.target.value as ImportKind); forget(); setSaved(undefined); }}>
              {(Object.keys(KINDS) as ImportKind[]).map((k) => <option key={k} value={k}>{KINDS[k].title}</option>)}
            </select>
          </label>
          <label className="btn-primary file">{busy ? 'Working' : 'Choose a file'}
            <input type="file" accept=".csv,.tsv,.txt,.xlsx,.json,.jsonl,.geojson" disabled={busy} onChange={choose} />
          </label>
          <button className="btn-secondary" disabled={busy} onClick={() => run(() => download(`/import/${kind}/file`, `${kind}.csv`))}>
            {isPlace ? 'Download the current list' : 'Download an example file'}
          </button>
        </div>
        {about && (
          <details className="rec">
            <summary>Which columns can the file have?</summary>
            <p className="dim">At most {about.limit} rows at a time. The order does not matter, and common other names such as "latitude", "lng" or "beds" are understood. Every place must be inside the dashed line on the map.</p>
            <div className="scroll"><table>
              <thead><tr><th>Column</th><th>Meaning</th><th>Needed</th><th>Example</th></tr></thead>
              <tbody>{about.fields.map((f) => <tr key={f.name}><td><code>{f.name}</code></td><td>{f.label}{f.choices.length > 0 && `: ${f.choices.join(', ')}`}</td><td>{f.needed ? 'Yes' : 'No'}</td><td>{String(f.example)}</td></tr>)}</tbody>
            </table></div>
          </details>
        )}
        <ErrorNote text={error || problem} />
        {saved && <p className="note note-ok" role="status">{count(saved.saved, KINDS[saved.kind])} saved from {saved.file}{saved.updated > 0 && `, ${saved.updated} of them updated`}{saved.removed > 0 && `. ${saved.removed} old ones were removed`}{saved.skipped > 0 && `. ${saved.skipped} rows with problems were skipped`}.</p>}
        {file && found && (
          <div className="stack">
            <h3>{file.name}</h3>
            <p role="status"><strong>{found.ready} of {found.rows} {found.rows === 1 ? 'row' : 'rows'} can be saved.</strong> {isPlace && found.ready > 0 && `${found.new} new${found.updated ? `, ${found.updated} already in the app and will be updated` : ''}.`}</p>
            {found.problems.length > 0 && (
              <div className="note note-warn">
                <p>{count(found.bad, { one: 'row has a problem', more: 'rows have problems' })}:</p>
                <ul className="steps problems">{found.problems.map((p) => <li key={p.row}>Row {p.row}: {p.text}.</li>)}</ul>
                {found.bad > found.problems.length && <p>And {found.bad - found.problems.length} more.</p>}
              </div>
            )}
            {found.ready > 0 && <>
              <div className="scroll"><table>
                <thead><tr>{Object.keys(found.sample[0]).map((c) => <th key={c}>{c}</th>)}</tr></thead>
                <tbody>{found.sample.map((row, i) => <tr key={i}>{Object.entries(row).map(([c, v]) => <td key={c}>{String(v)}</td>)}</tr>)}</tbody>
              </table></div>
              <p className="dim">The first {found.sample.length === 1 ? 'row' : `${found.sample.length} rows`} as the app understands them.{found.unused.length > 0 && ` Columns that are not used: ${found.unused.join(', ')}.`}</p>
              {missing.length > 0 && <p className="note note-warn">Missing in the file, so the app uses: {missing.map((d) => `${d.field} ${d.value === '' ? 'empty' : d.value} (${d.rows} ${d.rows === 1 ? 'row' : 'rows'})`).join(', ')}.</p>}
              {isPlace && (
                <fieldset className="stack">
                  <legend>What should happen to the {KINDS[kind].title.toLowerCase()} in the app now?</legend>
                  <label className="check"><input type="radio" name="mode" checked={!replace} onChange={() => setReplace(false)} /> Keep them, and update those with the same name</label>
                  <label className="check"><input type="radio" name="mode" checked={replace} onChange={() => setReplace(true)} /> Remove all {present}, and use only this file</label>
                </fieldset>
              )}
              {found.bad > 0 && <label className="check"><input type="checkbox" checked={skip} onChange={(e) => setSkip(e.target.checked)} /> Leave out the {count(found.bad, { one: 'row with a problem', more: 'rows with problems' })}</label>}
            </>}
            <div className="row">
              {found.ready > 0 && <button className={replace ? 'btn-danger' : 'btn-primary'} disabled={busy || (found.bad > 0 && !skip)} onClick={save}>{busy ? 'Saving' : importButton(kind, found.ready, replace ? present : 0)}</button>}
              <button className="btn-secondary" disabled={busy} onClick={forget}>Cancel</button>
            </div>
          </div>
        )}
      </Panel>
      <SampleData guide={guide} onDone={() => { reload(); onDone(); }} />
    </div>
  );
}

function SampleData({ guide, onDone }: { guide?: ImportGuide; onDone: () => void }) {
  const [sure, setSure] = useState(false);
  const { busy, error, run } = useAction();
  if (!guide) return null;
  const rows = PLACES.map((k) => ({ kind: k, ...guide.places[k as 'hospitals'] }));
  const restore = () => run(() => request('/import-sample', 'POST')).then((ok) => { setSure(false); if (ok) onDone(); });
  return (
    <Panel title="Your data and the sample data">
      <p className="dim">The app starts with invented hospitals, shelters and teams. Use "Remove all" with your own file to replace them.</p>
      <table>
        <thead><tr><th></th><th>In the app</th><th>Invented</th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.kind}><td>{KINDS[r.kind].title}</td><td>{r.total}</td><td>{r.sample}</td></tr>)}</tbody>
      </table>
      {sure ? (
        <div className="note note-warn">
          <p>This removes all {rows.reduce((n, r) => n + r.total, 0)} hospitals, shelters and teams, also those from your files, and brings the invented ones back.</p>
          <div className="row"><button className="btn-danger" disabled={busy} onClick={restore}>Remove them and use the sample data</button><button className="btn-secondary" disabled={busy} onClick={() => setSure(false)}>Cancel</button></div>
        </div>
      ) : <button className="btn-secondary" onClick={() => setSure(true)}>Bring the sample data back</button>}
      <ErrorNote text={error} />
    </Panel>
  );
}

export const FromFile = ({ onClick }: { onClick: () => void }) => <button type="button" className="btn-secondary small" onClick={onClick}><FileUp size={15} /> Add from a file</button>;
