import { Radar } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { request, useAction, useData } from '../api';
import { time, words } from '../logic';
import type { Detected, Detection, Disaster, Point } from '../types';
import { Badge, ErrorNote, NumberField, Panel } from './ui';

const a = (type: string) => `${type === 'EARTHQUAKE' ? 'an' : 'a'} ${words(type).toLowerCase()}`;

/** One sentence on what the outside sources show now. Tests are left out, because they are not real. */
export function summary(d: Detection): string {
  const real = d.recorded.filter((r) => !r.simulated);
  const watching = d.watching.filter((r) => !r.simulated);
  if (real.length) return `Found ${real.map((r) => a(r.type)).join(' and ')}. See "Disasters happening now" below.`;
  if (watching.length) return 'There are early signs of danger. Nothing is recorded as a disaster yet.';
  if (!d.checked_at) return d.minutes ? 'The first check is running.' : 'Automatic checks are turned off.';
  if (d.sources.every((s) => s.ok === false)) return 'No source can be reached, so nothing can be found right now. Check the internet connection.';
  return d.sources.some((s) => s.ok === false) ? 'Nothing dangerous found, but a source did not answer.' : 'Nothing dangerous near Visakhapatnam right now.';
}

/** The app looks for disasters by itself. This shows what it reads and what it is watching. */
export function DetectionPanel({ data, error, reload }: { data?: Detection; error: string; reload: () => void }) {
  const action = useAction();
  return (
    <Panel title="Automatic detection" icon={<Radar size={18} color="var(--accent-cyan)" />}
      extra={<button className="btn-secondary small" disabled={action.busy} onClick={() => action.run(() => request('/detection/check', 'POST')).then(reload)}>{action.busy ? 'Checking' : 'Check now'}</button>}>
      <ErrorNote text={error || action.error} />
      {data && (
        <>
          <p role="status"><strong>{summary(data)}</strong></p>
          {[...data.recorded, ...data.watching].some((r) => r.simulated) && <p className="dim">A test is running. This line shows the real sources, so a test does not change it.</p>}
          <p className="dim">{data.checked_at && `Last checked at ${time(data.checked_at)}. `}{data.minutes > 0 && `The app checks these sources every ${data.minutes} minutes and records a disaster by itself.`}</p>
          {data.watching.map((w) => <p key={w.id} className="note note-warn"><strong>Watching for {a(w.type)}{w.simulated && ' (test)'}.</strong> {w.headline}.</p>)}
          <ul className="sources">
            {data.sources.map((s) => (
              <li key={s.name}>
                <strong>{s.watches}</strong> <span className="dim">{s.name}</span>
                <p className={s.ok === false ? 'danger' : undefined}>{s.ok === false && 'Not working now. '}{s.text}</p>
              </li>
            ))}
          </ul>
          <details>
            <summary>What can the app not find by itself?</summary>
            <ul className="steps">
              <li>Which streets are hit. The sources cover the whole city, so you mark the danger area on the map. Calls for help suggest one.</li>
              <li>Building fires and small forest fires. Only large fires seen from satellites are listed.</li>
              <li>Floods from a burst dam, a blocked drain or a short cloudburst, because only the total rain is measured.</li>
              <li>An earthquake before it happens. It appears some minutes after the shaking.</li>
            </ul>
          </details>
        </>
      )}
    </Panel>
  );
}

/** Why the app recorded a disaster, and the two things it needs from an official: is it real, and where is it? */
export function FoundDisaster({ disaster, found, place, onPlace, onDone }: { disaster: Disaster; found: Detected; place: Point; onPlace: (p: Point) => void; onDone: () => void }) {
  const { busy, error, run } = useAction();
  const [radius, setRadius] = useState(1.5);
  const [water, setWater] = useState(0.5);
  const patch = (body: object) => run(() => request(`/disasters/${disaster.id}`, 'PATCH', body)).then(onDone);
  const wet = disaster.type === 'FLOOD' || disaster.type === 'CYCLONE';
  const area = found.suggested_area;
  const mark = (e: FormEvent) => { e.preventDefault(); patch({ lat: place[0], lon: place[1], radius_km: radius, ...(wet && { water_level_m: water }) }); };
  return (
    <div className="rec stack">
      <h3>{words(disaster.type)} #{disaster.id} {disaster.simulated && '(test)'} <Badge value="FOUND_AUTOMATICALLY" /> <Badge value={disaster.severity} /></h3>
      <p>{found.headline}.{!found.signs_now && ' The sources no longer show it.'}</p>
      <ul className="steps">{found.signs.map((s) => <li key={s.source + s.text}>{s.text} {s.url && <a href={s.url} target="_blank" rel="noreferrer">{s.source}</a>}</li>)}</ul>
      {!disaster.confirmed && (
        <>
          <p>Is it really happening? Citizens do not see it until you agree.</p>
          <div className="row">
            <button className="btn-primary" disabled={busy} onClick={() => patch({})}>Yes, it is real</button>
            <button className="btn-secondary" disabled={busy} onClick={() => patch({ status: 'CLOSED' })}>False alarm</button>
          </div>
        </>
      )}
      {disaster.confirmed && !disaster.area_known && (
        <form className="fields" onSubmit={mark}>
          <p className="wide"><strong>Where is it?</strong> Click the worst place on the map, then press the button. Until then the agents treat no place as dangerous.</p>
          {area && <button type="button" className="btn-secondary wide" onClick={() => { onPlace([area.lat, area.lon]); setRadius(area.radius_km); }}>Use the area around {area.calls} calls for help</button>}
          <NumberField label="How far? (km)" value={radius} min={0.1} max={20} step={0.1} onChange={setRadius} />
          {wet && <NumberField label="Water depth (m)" value={water} max={20} step={0.1} onChange={setWater} />}
          <div className="row wide">
            <button className="btn-primary" disabled={busy}>Mark the danger area at the X</button>
            <button type="button" className="btn-secondary" disabled={busy} onClick={() => patch({ status: 'CLOSED' })}>Mark as over</button>
          </div>
        </form>
      )}
      <ErrorNote text={error} />
    </div>
  );
}

export const useDetection = () => useData<Detection>('/detection');
