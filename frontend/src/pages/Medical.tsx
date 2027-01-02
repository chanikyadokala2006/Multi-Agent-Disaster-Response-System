import { Compass, HeartPulse } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { request, useAction, useData } from '../api';
import Alerts from '../components/Alerts';
import FieldOrders from '../components/FieldOrders';
import SituationMap from '../components/SituationMap';
import { SupplyList } from '../components/Supplies';
import { Badge, ErrorNote, LongList, NumberField, Panel } from '../components/ui';
import { isShort } from '../logic';
import type { Hospital, Situation } from '../types';

export default function Medical() {
  const { data, error, reload } = useData<Situation>('/situation');
  return (
    <div className="split even">
      <div className="stack">
      <FieldOrders />
      <Panel title="Hospital capacity" icon={<HeartPulse size={18} color="var(--accent-red)" />}>
        <p className="dim">Enter what is free right now. Saving makes the agents check every open plan again.</p>
        <ErrorNote text={error} />
        <LongList rows={data?.hospitals ?? []} text={(h) => h.name}>{(shown) => shown.map((h) => (
          <HospitalForm key={[h.id, h.available_beds, h.icu_capacity, h.ambulances, h.medical_kits, h.kits_per_day, h.fuel_per_day, h.counted_at].join()} hospital={h} onDone={reload} />
        ))}</LongList>
      </Panel>
      </div>
      <div className="stack">
        <Panel title="Situation map" icon={<Compass size={18} color="var(--accent-cyan)" />}><SituationMap situation={data} /></Panel>
        <SupplyList />
        <Alerts />
      </div>
    </div>
  );
}

const MOST = { available_beds: 10000, icu_capacity: 10000, ambulances: 10000, medical_kits: 10000, kits_per_day: 1000, fuel_per_day: 10000 };

function HospitalForm({ hospital, onDone }: { hospital: Hospital; onDone: () => void }) {
  const [form, setForm] = useState({
    available_beds: hospital.available_beds, icu_capacity: hospital.icu_capacity,
    ambulances: hospital.ambulances, medical_kits: hospital.medical_kits, kits_per_day: hospital.kits_per_day,
    fuel_per_day: hospital.fuel_per_day });
  const [fuel, setFuel] = useState<number>(NaN); // left empty, the forecast keeps counting down

  const { busy, error, run } = useAction();
  const save = (e: FormEvent) => { e.preventDefault(); run(() => request(`/hospitals/${hospital.id}`, 'PUT', Number.isNaN(fuel) ? form : { ...form, fuel_l: fuel })).then(onDone); };
  const field = (key: keyof typeof form, label: string) =>
    <NumberField label={label} value={form[key]} max={MOST[key]} step={key.endsWith('per_day') ? 0.1 : 1} onChange={(v) => setForm({ ...form, [key]: v })} />;
  return (
    <form className="fields fields-stock rec" onSubmit={save}>
      <h3>{hospital.name} {hospital.flooded && <Badge value="IN_DANGER_ZONE" />} {isShort(hospital) && <Badge value="RUNNING_SHORT" />}</h3>
      {field('available_beds', 'Free beds')}
      {field('icu_capacity', 'Free ICU beds')}
      {field('ambulances', 'Free ambulances')}
      {field('medical_kits', 'Medical kits')}
      {field('kits_per_day', 'Kits used per day')}
      {field('fuel_per_day', 'Fuel used per day (l)')}
      <label>Fuel in the tank (l)<input type="number" min={0} max={100000} step="any" placeholder="Optional" value={Number.isNaN(fuel) ? '' : fuel}
        onChange={(e) => setFuel(e.target.valueAsNumber)} /></label>
      <button className="btn-secondary" disabled={busy}>Save</button>
      <ErrorNote text={error} />
    </form>
  );
}
