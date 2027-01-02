import { AlertOctagon, Home, LocateFixed } from 'lucide-react';
import { useMemo, useState, type FormEvent } from 'react';
import { request, useAction, useData } from '../api';
import Alerts from '../components/Alerts';
import SituationMap from '../components/SituationMap';
import { Badge, Empty, ErrorNote, LongList, NumberField, Panel, Pick } from '../components/ui';
import { freePlaces, inArea, OUTSIDE, people as countPeople, words } from '../logic';
import type { Point, Route, Severity, Situation, Sos } from '../types';

const TYPES = ['MEDICAL', 'TRAPPED', 'EVACUATION', 'SUPPLIES'] as const;
const SEVERITIES = ['LOW', 'MEDIUM', 'HIGH', 'CRITICAL'] as const;
const STEPS: Record<string, number> = { RECEIVED: 0, UNDER_REVIEW: 1, DISPATCHED: 2, RESOLVED: 3 };
interface Advice { shelter: { name: string } | null; route: Route | null; gaps: string[] }

export default function Citizen() {
  const situation = useData<Situation>('/situation');
  const { data: ai } = useData<{ enabled: boolean; service: string }>('/ai/enabled');
  const mine = useData<Sos[]>('/sos');
  const [place, setPlace] = useState<Point | null>(null);
  const [type, setType] = useState<(typeof TYPES)[number]>('EVACUATION');
  const [severity, setSeverity] = useState<Severity>('MEDIUM');
  const [people, setPeople] = useState(1);
  const [note, setNote] = useState('');
  const [advice, setAdvice] = useState<Advice>();
  const [sent, setSent] = useState<number>();
  const { busy, error, run } = useAction();
  const routes = useMemo(() => (advice?.route ? [{ path: advice.route.path, label: `To ${advice.shelter?.name}` }]
    : (mine.data ?? []).flatMap((s) => s.directions ?? []).map((d) => ({ path: d.path, label: `Official route to ${d.to}` }))), [advice, mine.data]);

  const choose = (p: Point) => { setPlace(p); setAdvice(undefined); };
  const locate = () => run(() => new Promise<void>((done, fail) => {
    if (!navigator.geolocation) { fail(new Error('This browser cannot share its location. Click the map instead.')); return; }
    navigator.geolocation.getCurrentPosition(
      (p) => {
        const here: Point = [p.coords.latitude, p.coords.longitude];
        if (!inArea(here, situation.data?.area)) { fail(new Error(OUTSIDE.replace('This place', 'Your location'))); return; }
        choose(here);
        done();
      },
      () => fail(new Error('Could not get your location. Click the map instead.')), { timeout: 10000 });
  }));
  const send = (e: FormEvent) => {
    e.preventDefault();
    if (!place) return;
    run(async () => {
      const saved = await request<Sos>('/sos', 'POST', { lat: place[0], lon: place[1], emergency_type: type, severity, people, note });
      setSent(saved.id);
      setNote('');
      mine.reload();
    });
  };
  const findShelter = () => place && run(async () =>
    setAdvice(await request<Advice>(`/evacuation?lat=${place[0]}&lon=${place[1]}&people=${people}`)));

  return (
    <div className="split even">
      <div className="stack">
        <Panel title="Ask for help" icon={<AlertOctagon size={18} color="var(--accent-red)" />}>
          <div className="row between">
            <p>{place ? `Location chosen: ${place[0].toFixed(4)}, ${place[1].toFixed(4)}` : 'First, click the map to show where you are.'}</p>
            <button type="button" className="btn-secondary" disabled={busy} onClick={locate}><LocateFixed size={16} /> Use my location</button>
          </div>
          <SituationMap situation={situation.data} picked={place} onPick={choose} routes={routes} />
          <form className="fields fields-three" onSubmit={send}>
            <Pick label="What is wrong?" value={type} options={TYPES} onChange={setType} />
            <Pick label="How serious?" value={severity} options={SEVERITIES} onChange={setSeverity} />
            <NumberField label="People" value={people} min={1} max={50} onChange={setPeople} />
            <label className="wide">Details{ai?.enabled && <span className="dim"> An AI service ({ai.service}) reads this. Do not write names or phone numbers.</span>}<input value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} /></label>
            <button className="btn-danger wide send-sos" disabled={busy || !place}>Send SOS</button>
            <button type="button" className="btn-secondary wide" disabled={busy || !place} onClick={findShelter}><Home size={16} /> Find a shelter</button>
          </form>
          <ErrorNote text={error || situation.error} />
          {sent && <p className="note note-ok" role="status">SOS #{sent} is saved. An official is reviewing the plan for you.</p>}
          {advice && (
            <p className="note" role="status">
              {advice.shelter && advice.route
                ? `Suggested shelter: ${advice.shelter.name}, ${advice.route.distance_km} km. ${advice.route.flooded_km ? `${advice.route.flooded_km} km of this route is in the danger zone. Do not go there on your own, send an SOS instead.` : 'The route stays outside the danger zone.'}${advice.route.closed ? ' A road on this way is closed.' : ''} This is guidance, not an official order.`
                : `${advice.gaps.join('. ')}. Send an SOS instead.`}
            </p>
          )}
        </Panel>
      </div>
      <div className="stack">
        <Alerts />
        <Panel title="My requests">
          <ErrorNote text={mine.error} />
          {mine.data?.length === 0 && <Empty>You have not sent an SOS.</Empty>}
          <ul className="list">
            {mine.data?.map((s) => (
              <li key={s.id}>
                <div className="row between"><strong>SOS #{s.id}: {words(s.emergency_type)}, {countPeople(s.people)}</strong>{!(s.status in STEPS) && <Badge value={s.status} />}</div>
                {s.status === 'DISPATCHED' && !!s.directions?.length && <p className="dim">The yellow line on the map is the planned way to {s.directions.map((d) => d.to).join(' and ')}. First do what your official alert says.</p>}
                {s.status in STEPS && (
                  <ol className="track" aria-label="Progress">
                    {['Sent', 'Official is reviewing', 'Help is on the way', 'Finished'].map((label, i) => (
                      <li key={label} className={i <= STEPS[s.status] ? 'done' : ''} aria-current={i === STEPS[s.status] ? 'step' : undefined}>{label}</li>
                    ))}
                  </ol>
                )}
              </li>
            ))}
          </ul>
        </Panel>
        <Panel title="Shelters" icon={<Home size={18} color="var(--accent-emerald)" />}>
          <LongList rows={situation.data?.shelters ?? []} text={(s) => s.name}>{(shown) => <ul className="list">
            {shown.map((s) => <li key={s.id} className="row between"><span>{s.name}</span>{s.flooded ? <strong className="danger">In danger, do not go</strong> : <span>{freePlaces(s)} of {s.capacity} places free</span>}</li>)}
          </ul>}</LongList>
        </Panel>
      </div>
    </div>
  );
}
