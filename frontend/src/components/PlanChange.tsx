import { useState } from 'react';
import { request, useAction } from '../api';
import type { Plan, PlanOptions, PlanPart } from '../types';
import { ErrorNote } from './ui';

const LABELS: Record<PlanPart, string> = { team: 'Rescue team', hospital: 'Hospital', shelter: 'Shelter', kit_from: 'Supplies from' };
const PARTS = Object.keys(LABELS) as PlanPart[];

/** Lets the official pick another team or place. Only choices that pass the safety rules are offered. */
export default function PlanChange({ recId, plan, onDone }: { recId: number; plan: Plan; onDone: () => void }) {
  const [options, setOptions] = useState<PlanOptions>();
  const [picks, setPicks] = useState<Partial<Record<PlanPart, number>>>({});
  const { busy, error, run } = useAction();
  const close = () => { setOptions(undefined); setPicks({}); };
  const open = () => run(async () => setOptions(await request<PlanOptions>(`/recommendations/${recId}/options`)));
  const save = () => run(async () => { await request(`/recommendations/${recId}/change`, 'POST', picks); close(); onDone(); });

  if (!options) return <><button className="btn-secondary small" disabled={busy} onClick={open}>Change this plan</button><ErrorNote text={error} /></>;
  return (
    <div className="rec" role="group" aria-label="Change this plan">
      <div className="fields fields-wide">
        {PARTS.filter((part) => options[part].length > 0 || plan[part]).map((part) => (
          <label key={part}>{LABELS[part]}
            <select value={picks[part] ?? plan[part]?.id ?? ''} onChange={(e) => setPicks({ ...picks, [part]: Number(e.target.value) })}>
              {!plan[part] && <option value="" disabled>None</option>}
              {plan[part] && part === 'hospital' && <option value={0}>No hospital and no ambulance</option>}
              {plan[part] && part === 'shelter' && <option value={0}>No shelter</option>}
              {plan[part] && !options[part].some((o) => o.id === plan[part]!.id) && <option value={plan[part]!.id}>{plan[part]!.name}</option>}
              {options[part].map((o) => <option key={o.id} value={o.id}>{o.name}, {o.distance_km} km{o.closed ? ', road closed' : ''}</option>)}
            </select>
          </label>
        ))}
      </div>
      {PARTS.every((part) => options[part].length === 0 && !plan[part]) && <p>Nothing else is free and safe right now.</p>}
      <p className="dim">Only free, safe places with enough room are listed. Nothing is sent until you approve the plan.</p>
      <ErrorNote text={error} />
      <div className="row">
        <button className="btn-primary" disabled={busy || PARTS.every((p) => picks[p] === undefined || picks[p] === plan[p]?.id)} onClick={save}>Use these</button>
        <button className="btn-secondary" disabled={busy} onClick={close}>Cancel</button>
      </div>
    </div>
  );
}
