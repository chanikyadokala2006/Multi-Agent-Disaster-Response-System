import { TrafficCone } from 'lucide-react';
import { useState, type FormEvent, type ReactNode } from 'react';
import { request, useAction } from '../api';
import { time, words } from '../logic';
import type { Closure, Disaster, Point, WhatIf } from '../types';
import { Empty, ErrorNote, LongList, NumberField, Panel } from './ui';

/** Closed roads. Every plan and route is worked out again when one is added or opened. */
export function Closures({ rows, place, onDone, extra }: { rows: Closure[]; place: Point; onDone: () => void; extra: ReactNode }) {
  const [reason, setReason] = useState('');
  const { busy, error, run } = useAction();
  const add = async (e: FormEvent) => {
    e.preventDefault();
    if (await run(() => request('/closures', 'POST', { lat: place[0], lon: place[1], reason }))) { setReason(''); onDone(); }
  };
  return (
    <Panel title="Closed roads" icon={<TrafficCone size={18} color="var(--accent-amber)" />} extra={extra}>
      <form className="fields" onSubmit={add}>
        <label className="wide">Why is it closed?<input required value={reason} maxLength={200} placeholder="Fallen tree" onChange={(e) => setReason(e.target.value)} /></label>
        <button className="btn-primary wide" disabled={busy || !reason.trim()}>Close the road at the chosen point</button>
      </form>
      <p className="dim">Click the road on the map first. Roads within 100 m of the point are closed.</p>
      <ErrorNote text={error} />
      {rows.length === 0 && <Empty>No road is closed.</Empty>}
      <LongList rows={rows} text={(c) => c.reason}>{(shown) => <ul className="list">
        {shown.map((c) => <li key={c.id} className="row between"><span>{c.reason} <span className="dim">since {time(c.created_at)}</span></span>
          <button className="btn-secondary small" disabled={busy} onClick={() => run(() => request(`/closures/${c.id}/reopen`, 'POST')).then(onDone)}>Open again</button></li>)}
      </ul>}</LongList>
    </Panel>
  );
}

const list = (names: string[]) => names.join(', ');
const many = (n: number, one: string, more: string) => `${n} ${n === 1 ? one : more}`;

/** Predicts the effect of a bigger disaster, so an official can act before it happens. */
export function WhatIfPanel({ disaster }: { disaster: Disaster }) {
  const field = disaster.type === 'EARTHQUAKE' ? 'magnitude' : disaster.type === 'WILDFIRE' ? null : 'water_level_m';
  const [radius, setRadius] = useState(Math.min(20, +(disaster.radius_km * 1.5).toFixed(1)));
  const [strength, setStrength] = useState(field ? Math.min(field === 'magnitude' ? 10 : 20, +(disaster[field] * (field === 'magnitude' ? 1.1 : 1.5)).toFixed(1)) : 0);
  const [found, setFound] = useState<{ radius: number; result: WhatIf }>();
  const { busy, error, run } = useAction();
  const ask = (e: FormEvent) => {
    e.preventDefault();
    run(async () => setFound({ radius, result: await request<WhatIf>(`/disasters/${disaster.id}/what-if`, 'POST', { radius_km: radius, ...(field && { [field]: strength }) }) }));
  };
  const r = found?.result;
  return (
    <details className="rec">
      <summary>What if it grows?</summary>
      <form className="fields" onSubmit={ask}>
        <NumberField label="Radius (km)" value={radius} min={0.1} max={20} step={0.1} onChange={setRadius} />
        {field && <NumberField label={field === 'magnitude' ? 'Magnitude' : 'Water level (m)'} value={strength} max={field === 'magnitude' ? 10 : 20} step={0.1} onChange={setStrength} />}
        <button className="btn-secondary" disabled={busy}>Show the effect</button>
      </form>
      <ErrorNote text={error} />
      {r && (
        <div role="status">
          <ul className="steps">
            <li>Severity: {words(r.severity[1]).toLowerCase()}{r.severity[0] === r.severity[1] ? ', the same as the agents advise now' : `, now ${words(r.severity[0]).toLowerCase()}`}.</li>
            <li>{r.hospitals_lost.length ? `Hospitals lost: ${r.hospitals_lost.map((h) => `${h.name} (${h.free_beds} free beds, ${h.free_icu_beds} ICU)`).join(', ')}.` : 'No more hospitals are lost.'}</li>
            <li>{r.shelters_lost.length ? `Shelters lost: ${list(r.shelters_lost.map((s) => s.name))}. ${many(r.people_to_move, 'person has', 'people have')} to move, and ${many(r.safe_places_free, 'safe place is', 'safe places are')} free.` : 'No more shelters are lost.'}</li>
            {r.places_missing > 0 && <li className="danger">{many(r.places_missing, 'place is', 'places are')} missing.</li>}
            <li>Roads in the danger zone: {r.road_km_in_zone[1]} km of {r.road_km_total} km, now {r.road_km_in_zone[0]} km.</li>
            {r.plans_changed.length > 0 && <li>Waiting plans that would change: SOS {list(r.plans_changed.map((n) => `#${n}`))}.</li>}
            {r.approved_to_move.length > 0 && <li>People on their way who would need a new place: SOS {list(r.approved_to_move.map((n) => `#${n}`))}.</li>}
            {r.new_gaps.map((g) => <li key={g.sos_request_id}>SOS #{g.sos_request_id}: {g.gaps.join('. ')}.</li>)}
            {r.next_at_risk.length > 0 && <li>Next in line: {list(r.next_at_risk.map((n) => `${n.name} (${n.km_from_edge} km from the edge)`))}.</li>}
          </ul>
          <p className="dim">For a radius of {found.radius} km. This is a calculation, not a forecast of the {words(disaster.type).toLowerCase()}. Nothing was saved.</p>
        </div>
      )}
    </details>
  );
}
