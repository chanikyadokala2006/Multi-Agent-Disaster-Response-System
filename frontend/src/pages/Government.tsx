import { AlertOctagon, ClipboardCheck, CloudRain, Compass, Play, Waves } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { request, useAction, useData } from '../api';
import Alerts from '../components/Alerts';
import LogFeed from '../components/LogFeed';
import NewsList from '../components/NewsList';
import RecommendationCard from '../components/RecommendationCard';
import SituationMap from '../components/SituationMap';
import { Badge, Empty, ErrorNote, NumberField, Panel, Pick } from '../components/ui';
import { words } from '../logic';
import type { Disaster, NewsRefresh, Point, Recommendation, Severity, Shelter, Simulation, Situation, Sos, Weather } from '../types';

const SEVERITIES = ['LOW', 'MEDIUM', 'HIGH', 'CRITICAL'] as const;
const TYPES = ['FLOOD', 'CYCLONE', 'EARTHQUAKE', 'WILDFIRE'] as const;
const TABS = ['Response', 'Requests', 'Disasters and shelters', 'News and alerts', 'Audit trail'] as const;

export default function Government() {
  const [tab, setTab] = useState<(typeof TABS)[number]>('Response');
  const [routes, setRoutes] = useState<{ path: Point[]; label: string }[]>([]);
  const situation = useData<Situation>('/situation');
  const sos = useData<Sos[]>('/sos');
  const recs = useData<Recommendation[]>('/recommendations');
  const all = sos.data ?? [];
  const open = all.filter((s) => !['RESOLVED', 'CLOSED', 'REJECTED'].includes(s.status));
  const refresh = () => { situation.reload(); sos.reload(); recs.reload(); };

  return (
    <>
      <nav className="tabs" aria-label="Government sections">
        {TABS.map((t) => (
          <button key={t} className={t === tab ? 'btn-primary' : 'btn-secondary'} aria-current={t === tab ? 'page' : undefined} onClick={() => setTab(t)}>{t}</button>
        ))}
      </nav>
      <ErrorNote text={situation.error || sos.error || recs.error} />
      {tab === 'Response' && (
        <div className="split">
          <div className="stack">
            <Panel title="Situation map" icon={<Compass size={18} color="var(--accent-cyan)" />}>
              <SituationMap situation={situation.data} requests={open} routes={routes} />
            </Panel>
            <SimulationPanel />
          </div>
          <Panel title={`Waiting for your decision (${recs.data?.length ?? 0})`} icon={<ClipboardCheck size={18} color="var(--accent-amber)" />}>
            <p className="dim">Agents only recommend. Nothing is sent until you approve it. Most urgent first.</p>
            {recs.data?.length === 0 && <Empty>Nothing to decide. Start the flood simulation, or wait for a citizen SOS.</Empty>}
            <div className="queue">
              {recs.data?.map((r) => (
                <RecommendationCard key={r.id} rec={r} sos={all.find((s) => s.id === r.sos_request_id)} onRoute={setRoutes} onDone={refresh} />
              ))}
            </div>
          </Panel>
        </div>
      )}
      {tab === 'Requests' && <Requests rows={all} onDone={refresh} />}
      {tab === 'Disasters and shelters' && <Disasters rows={situation.data?.disasters ?? []} shelters={situation.data?.shelters ?? []} onDone={refresh} />}
      {tab === 'News and alerts' && <div className="split even"><div className="stack"><OutsideNews /><AddNews /><NewsList canJudge /></div><Alerts /></div>}
      {tab === 'Audit trail' && <LogFeed />}
    </>
  );
}

function SimulationPanel() {
  const { data: run, error, reload } = useData<Simulation | null>('/simulations/latest');
  const [pace, setPace] = useState(4);
  const action = useAction();
  const running = run?.status === 'RUNNING';
  const start = (e: FormEvent) => {
    e.preventDefault();
    action.run(() => request('/simulations', 'POST', { seconds_per_step: pace })).then(reload);
  };
  return (
    <Panel title="Flood simulation" icon={<Waves size={18} color="var(--accent-cyan)" />} extra={run && <span className="dim">{words(run.status)}, {run.events.length} of {run.total_events} events</span>}>
      <form className="row end" onSubmit={start}>
        <NumberField label="Seconds between events" value={pace} onChange={setPace} max={60} step={0.1} />
        <button className="btn-primary" disabled={running || action.busy}><Play size={16} /> Start flood</button>
      </form>
      <p className="dim">Starting again resets hospital, shelter and team numbers. The audit trail is kept.</p>
      <ErrorNote text={error || action.error} />
      <ol className="feed short" reversed>
        {[...(run?.events ?? [])].reverse().map((e) => <li key={e.id}><span className="dim">Minute {e.sim_minute}</span> {e.description}</li>)}
      </ol>
    </Panel>
  );
}

function Requests({ rows, onDone }: { rows: Sos[]; onDone: () => void }) {
  const { busy, error, run } = useAction();
  return (
    <Panel title="SOS requests" icon={<AlertOctagon size={18} color="var(--accent-red)" />}>
      <ErrorNote text={error} />
      {rows.length === 0 && <Empty>No SOS requests yet.</Empty>}
      {rows.length > 0 && (
        <div className="scroll">
          <table>
            <thead><tr><th>No.</th><th>Emergency</th><th>Reported severity</th><th>People</th><th>Note</th><th>Status</th><th>Action</th></tr></thead>
            <tbody>
              {rows.map((s) => (
                <tr key={s.id}>
                  <td>{s.id}</td><td>{words(s.emergency_type)}</td><td><Badge value={s.severity} /></td><td>{s.people}</td><td>{s.note}</td><td><Badge value={s.status} /></td>
                  <td>{s.status === 'DISPATCHED' && <button className="btn-secondary" disabled={busy} onClick={() => run(() => request(`/sos/${s.id}/resolve`, 'POST')).then(onDone)}>Mark resolved</button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}

function Disasters({ rows, shelters, onDone }: { rows: Disaster[]; shelters: Shelter[]; onDone: () => void }) {
  const [form, setForm] = useState({ type: 'FLOOD' as (typeof TYPES)[number], severity: 'MEDIUM' as Severity, lat: 17.735, lon: 83.275, radius_km: 1.5, water_level_m: 1 });
  const { busy, error, run } = useAction();
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change });
  const submit = (e: FormEvent) => { e.preventDefault(); run(() => request('/disasters', 'POST', form)).then(onDone); };
  return (
    <div className="split even">
      <div className="stack">
      <Panel title="Active disasters">
        {rows.length === 0 && <Empty>No active disaster.</Empty>}
        {rows.map((d) => <DisasterEditor key={`${d.id}-${d.severity}-${d.radius_km}-${d.water_level_m}`} disaster={d} onDone={onDone} />)}
      </Panel>
      <WeatherPanel />
      <Panel title="Shelter numbers">
        {shelters.map((s) => <ShelterEditor key={`${s.id}-${s.capacity}-${s.occupancy}`} shelter={s} onDone={onDone} />)}
      </Panel>
      </div>
      <Panel title="Create a disaster record">
        <p className="dim">Click the map to set the centre.</p>
        <SituationMap picked={[form.lat, form.lon]} onPick={([lat, lon]) => set({ lat, lon })} />
        <form className="fields" onSubmit={submit}>
          <Pick label="Type" value={form.type} options={TYPES} onChange={(type) => set({ type })} />
          <Pick label="Severity" value={form.severity} options={SEVERITIES} onChange={(severity) => set({ severity })} />
          <NumberField label="Radius (km)" value={form.radius_km} min={0.1} max={20} step={0.1} onChange={(radius_km) => set({ radius_km })} />
          <NumberField label="Water level (m)" value={form.water_level_m} max={20} step={0.1} onChange={(water_level_m) => set({ water_level_m })} />
          <button className="btn-primary" disabled={busy}>Create disaster</button>
        </form>
        <ErrorNote text={error} />
      </Panel>
    </div>
  );
}

function DisasterEditor({ disaster, onDone }: { disaster: Disaster; onDone: () => void }) {
  const [severity, setSeverity] = useState(disaster.severity);
  const [radius, setRadius] = useState(disaster.radius_km);
  const [level, setLevel] = useState(disaster.water_level_m);
  const { busy, error, run } = useAction();
  const patch = (body: object) => run(() => request(`/disasters/${disaster.id}`, 'PATCH', body)).then(onDone);
  return (
    <form className="fields rec" onSubmit={(e) => { e.preventDefault(); patch({ severity, radius_km: radius, water_level_m: level }); }}>
      <h3>{words(disaster.type)} #{disaster.id} {disaster.simulated && '(simulation)'}</h3>
      <Pick label="Severity" value={severity} options={SEVERITIES} onChange={setSeverity} />
      <NumberField label="Radius (km)" value={radius} min={0.1} max={20} step={0.1} onChange={setRadius} />
      <NumberField label="Water level (m)" value={level} max={20} step={0.1} onChange={setLevel} />
      <button className="btn-primary" disabled={busy}>Save changes</button>
      <button type="button" className="btn-secondary" disabled={busy} onClick={() => patch({ status: 'CLOSED' })}>Close disaster</button>
      <ErrorNote text={error} />
    </form>
  );
}

function ShelterEditor({ shelter, onDone }: { shelter: Shelter; onDone: () => void }) {
  const [capacity, setCapacity] = useState(shelter.capacity);
  const [occupancy, setOccupancy] = useState(shelter.occupancy);
  const { busy, error, run } = useAction();
  const save = (e: FormEvent) => { e.preventDefault(); run(() => request(`/shelters/${shelter.id}`, 'PUT', { capacity, occupancy })).then(onDone); };
  return (
    <form className="fields rec" onSubmit={save}>
      <h3>{shelter.name} {shelter.flooded && <Badge value="FLOODED" />}</h3>
      <NumberField label="Capacity" value={capacity} max={10000} onChange={setCapacity} />
      <NumberField label="People inside" value={occupancy} max={10000} onChange={setOccupancy} />
      <button className="btn-primary" disabled={busy}>Save</button>
      <ErrorNote text={error} />
    </form>
  );
}

function WeatherPanel() {
  const { data, error, reload } = useData<Weather | null>('/weather');
  const action = useAction();
  return (
    <Panel title="Rain forecast" icon={<CloudRain size={18} color="var(--accent-cyan)" />}>
      <p>{data ? `${data.rain_24h_mm} mm expected in 24 hours. From ${data.source}, ${new Date(data.fetched_at).toLocaleString()}.` : 'No forecast yet.'}</p>
      <p className="dim">Real weather for the map area. It affects real disaster records only, never a simulation.</p>
      <ErrorNote text={error || action.error} />
      <button className="btn-secondary" disabled={action.busy} onClick={() => action.run(() => request('/weather/refresh', 'POST')).then(reload)}>Get the latest forecast</button>
    </Panel>
  );
}

function OutsideNews() {
  const [result, setResult] = useState<NewsRefresh>();
  const { busy, error, run } = useAction();
  return (
    <Panel title="Outside news">
      <p className="dim">Reads public disaster feeds and sends matching items to the news agent.</p>
      <button className="btn-secondary" disabled={busy} onClick={() => run(async () => setResult(await request<NewsRefresh>('/news/refresh', 'POST')))}>Check outside news</button>
      <ErrorNote text={error} />
      {result && <p className="note" role="status">Read {result.items_read} items, added {result.added} new ones that mention {result.keywords.join(' or ')}. {result.failed.join(' ')}</p>}
    </Panel>
  );
}

function AddNews() {
  const [source, setSource] = useState('');
  const [content, setContent] = useState('');
  const { busy, error, run } = useAction();
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (await run(() => request('/news', 'POST', { source, content }))) setContent('');
  };
  return (
    <Panel title="Add a report for checking">
      <form className="stack" onSubmit={submit}>
        <label>Source<input required maxLength={100} value={source} onChange={(e) => setSource(e.target.value)} /></label>
        <label>Report<textarea required maxLength={2000} value={content} onChange={(e) => setContent(e.target.value)} /></label>
        <ErrorNote text={error} />
        <button className="btn-primary" disabled={busy}>Send to the news agent</button>
      </form>
    </Panel>
  );
}
