import { Compass, HeartPulse } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { request, useAction, useData } from '../api';
import Alerts from '../components/Alerts';
import SituationMap from '../components/SituationMap';
import { Badge, ErrorNote, NumberField, Panel } from '../components/ui';
import { isShort } from '../logic';
import type { Hospital, Situation } from '../types';

export default function Medical() {
  const { data, error, reload } = useData<Situation>('/situation');
  return (
    <div className="split even">
      <Panel title="Hospital capacity" icon={<HeartPulse size={18} color="var(--accent-red)" />}>
        <p className="dim">Enter what is free right now. Saving makes the agents check every open plan again.</p>
        <ErrorNote text={error} />
        {data?.hospitals.map((h) => (
          <HospitalForm key={[h.id, h.available_beds, h.icu_capacity, h.ambulances, h.medical_kits].join()} hospital={h} onDone={reload} />
        ))}
      </Panel>
      <div className="stack">
        <Panel title="Situation map" icon={<Compass size={18} color="var(--accent-cyan)" />}><SituationMap situation={data} /></Panel>
        <Alerts />
      </div>
    </div>
  );
}

function HospitalForm({ hospital, onDone }: { hospital: Hospital; onDone: () => void }) {
  const [form, setForm] = useState({
    available_beds: hospital.available_beds, icu_capacity: hospital.icu_capacity,
    ambulances: hospital.ambulances, medical_kits: hospital.medical_kits });
  const { busy, error, run } = useAction();
  const save = (e: FormEvent) => { e.preventDefault(); run(() => request(`/hospitals/${hospital.id}`, 'PUT', form)).then(onDone); };
  const field = (key: keyof typeof form, label: string) =>
    <NumberField label={label} value={form[key]} max={10000} onChange={(v) => setForm({ ...form, [key]: v })} />;
  return (
    <form className="fields rec" onSubmit={save}>
      <h3>{hospital.name} {isShort(hospital) && <Badge value="HIGH" />}{isShort(hospital) && <span className="dim"> running short</span>}</h3>
      {field('available_beds', 'Free beds')}
      {field('icu_capacity', 'Free ICU beds')}
      {field('ambulances', 'Free ambulances')}
      {field('medical_kits', 'Medical kits')}
      <button className="btn-primary" disabled={busy}>Save</button>
      <ErrorNote text={error} />
    </form>
  );
}
