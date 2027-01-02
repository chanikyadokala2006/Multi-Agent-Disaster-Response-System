import { AlertOctagon, Play, Waves } from 'lucide-react';
import { useState, type FormEvent, type ReactNode } from 'react';
import { loadSession, request, useAction, useData } from '../api';
import Alerts from '../components/Alerts';
import DecisionDesk from '../components/DecisionDesk';
import { DetectionPanel, FoundDisaster, useDetection } from '../components/Detection';
import { Closures, WhatIfPanel } from '../components/DisasterTools';
import ImportPanel, { FromFile } from '../components/ImportPanel';
import LogFeed from '../components/LogFeed';
import Messages from '../components/Messages';
import NewsList from '../components/NewsList';
import Officials from '../components/Officials';
import Sections from '../components/Sections';
import ReportPanel from '../components/ReportPanel';
import SituationMap from '../components/SituationMap';
import { SupplyList } from '../components/Supplies';
import TestEvents, { isReal, SCENARIO_NAMES, ScenarioPick, type Scenario } from '../components/TestEvents';
import { Badge, Empty, ErrorNote, LongList, NumberField, Panel, Pick } from '../components/ui';
import { words } from '../logic';
import type { Disaster, ImportKind, NewsRefresh, Point, Recommendation, Severity, Shelter, Simulation, Situation, Sos } from '../types';

const SEVERITIES = ['LOW', 'MEDIUM', 'HIGH', 'CRITICAL'] as const;
const TYPES = ['FLOOD', 'CYCLONE', 'EARTHQUAKE', 'WILDFIRE'] as const;
const NONE: Sos[] = [];
const TABS = ['Decisions', 'Messages', 'Requests', 'Disasters and roads', 'Shelters and supplies', 'News and alerts', 'Import data', 'Report', 'Audit trail', 'Officials', 'Testing'] as const;

export default function Government() {
  const [tab, setTab] = useState<(typeof TABS)[number]>('Decisions');
  const [kind, setKind] = useState<ImportKind>('hospitals');
  const fromFile = (k: ImportKind) => <FromFile onClick={() => { setKind(k); setTab('Import data'); }} />;
  const situation = useData<Situation>('/situation');
  const sos = useData<Sos[]>('/sos');
  const recs = useData<Recommendation[]>('/recommendations');
  const refresh = () => { situation.reload(); sos.reload(); recs.reload(); };
  const tabs = TABS.filter((t) => t !== 'Officials' || loadSession()?.admin);
  const testing = situation.data?.disasters.some((d) => d.simulated);
  const unchecked = situation.data?.disasters.filter((d) => !d.confirmed) ?? [];

  return (
    <div className="workspace">
      <div className="side">
        <Sections names={tabs} current={tab} counts={{ Decisions: recs.data?.length }} onChoose={setTab} />
        {testing && <p className="test-strip"><strong>Test scenario active.</strong> This is practice, not a real emergency.</p>}
        {unchecked.map((d) => (
          <div key={d.id} className="found-strip" role="alert">
            <p><strong>{words(d.type)} found automatically{d.simulated && ' (test)'}.</strong> Please check it.</p>
            {tab !== 'Disasters and roads' && <button className="btn-secondary small" onClick={() => setTab('Disasters and roads')}>Open</button>}
          </div>
        ))}
      </div>
      <div className="content">
      <ErrorNote text={situation.error || sos.error || recs.error} />
      {tab === 'Decisions' && <DecisionDesk situation={situation.data} requests={sos.data ?? NONE} recs={recs.data} onDone={refresh} />}
      {tab === 'Requests' && <Requests rows={sos.data ?? NONE} onDone={refresh} extra={fromFile('requests')} />}
      {tab === 'Messages' && <Messages situation={situation.data} onDone={refresh} extra={fromFile('messages')} />}
      {tab === 'Import data' && <ImportPanel kind={kind} onKind={setKind} onDone={refresh} />}
      {tab === 'Disasters and roads' && <Disasters situation={situation.data} onDone={refresh} extra={fromFile('disasters')} closuresExtra={fromFile('closures')} />}
      {tab === 'Shelters and supplies' && (
        <div className="split even">
          <Panel title="Shelter numbers" extra={fromFile('shelters')}>
            <p className="dim">Saving makes the agents check every open plan again.</p>
            <LongList rows={situation.data?.shelters ?? []} text={(s) => s.name}>{(rows) => rows.map((s) => <ShelterEditor key={`${s.id}-${s.capacity}-${s.occupancy}`} shelter={s} onDone={refresh} />)}</LongList>
          </Panel>
          <SupplyList />
        </div>)}
      {tab === 'Report' && <ReportPanel />}
      {tab === 'News and alerts' && <div className="split even"><div className="stack"><OutsideNews /><AddNews extra={fromFile('news')} /><NewsList canJudge /></div><Alerts canExport /></div>}
      {tab === 'Audit trail' && <LogFeed />}
      {tab === 'Officials' && <Officials />}
      {tab === 'Testing' && <SimulationPanel active={!!testing} onDone={refresh} />}
      </div>
    </div>
  );
}

function SimulationPanel({ active, onDone }: { active: boolean; onDone: () => void }) {
  const { data: run, error, reload } = useData<Simulation | null>('/simulations/latest');
  const [pace, setPace] = useState(4);
  const [scenario, setScenario] = useState<Scenario>('HUDHUD_2014');
  const action = useAction();
  const running = run?.status === 'RUNNING';
  const [ended, setEnded] = useState('');
  const end = () => action.run(async () => {
    const r = await request<{ numbers_restored: boolean; requests_kept: number }>('/simulations/end', 'POST');
    setEnded(r.numbers_restored ? 'The test has ended. Its disaster, requests and closed roads are cleared, and the numbers are back to their start.'
      : 'The test has ended and its own records are cleared. Real disasters and requests are kept, so hospital and shelter numbers were not changed.');
  }).then(() => { reload(); onDone(); });
  const start = (e: FormEvent) => {
    e.preventDefault();
    setEnded('');
    action.run(() => request('/simulations', 'POST', { seconds_per_step: pace, scenario })).then(reload);
  };
  return (
    <Panel title="Test scenarios" icon={<Waves size={18} color="var(--accent-cyan)" />} extra={run && <span className="dim">{SCENARIO_NAMES[run.scenario as Scenario]}: {words(run.status).toLowerCase()}, {run.events.length} of {run.total_events} events</span>}>
      <form className="row end" onSubmit={start}>
        <ScenarioPick value={scenario} onChange={setScenario} />
        <NumberField label="Seconds between events" value={pace} onChange={setPace} max={60} step={0.1} />
        <button className="btn-primary" disabled={running || action.busy}><Play size={16} /> Start test</button>
        {(running || active) && <button type="button" className="btn-danger" disabled={action.busy} onClick={end}>End test</button>}
      </form>
      <p>{isReal(scenario) ? 'Replays a real disaster in Visakhapatnam from weather reports and news. Single calls for help were never published, so those are invented and marked.'
        : 'Plays an invented one-hour disaster.'} It checks that the agents, approvals and alerts work together. Every decision still needs you, on the Decisions page.</p>
      <p className="dim">The disaster stays after the last event, so that you can finish your decisions. <strong>End test</strong> stops the events and closes the test disaster with every request made for it. Starting and ending put hospital, shelter and team numbers back. The audit trail is kept.</p>
      {ended && <p className="note note-ok" role="status">{ended}</p>}
      <ErrorNote text={error || action.error} />
      {!!run?.events.length && (
        <TestEvents events={run.events} />
      )}
    </Panel>
  );
}

function Requests({ rows, onDone, extra }: { rows: Sos[]; onDone: () => void; extra: ReactNode }) {
  const { busy, error, run } = useAction();
  return (
    <Panel title="SOS requests" icon={<AlertOctagon size={18} color="var(--accent-red)" />} extra={extra}>
      <ErrorNote text={error} />
      {rows.length === 0 && <Empty>No SOS requests yet.</Empty>}
      {rows.length > 0 && <LongList rows={rows} text={(s) => `#${s.id} ${words(s.emergency_type)} ${s.severity} ${s.note} ${words(s.status)}`}>{(shown) => (
        <div className="scroll">
          <table>
            <thead><tr><th>No.</th><th>Emergency</th><th>Reported severity</th><th>People</th><th>Note</th><th>Status</th><th>Action</th></tr></thead>
            <tbody>
              {shown.map((s) => (
                <tr key={s.id}>
                  <td>{s.id}</td><td>{words(s.emergency_type)}</td><td><Badge value={s.severity} /></td><td>{s.people}</td><td>{s.note}</td><td><Badge value={s.status} /></td>
                  <td>{s.status === 'DISPATCHED' && <button className="btn-secondary" disabled={busy} onClick={() => run(() => request(`/sos/${s.id}/resolve`, 'POST')).then(onDone)}>Mark resolved</button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}</LongList>}
    </Panel>
  );
}

function Disasters({ situation, onDone, extra, closuresExtra }: { situation?: Situation; onDone: () => void; extra: ReactNode; closuresExtra: ReactNode }) {
  const rows = situation?.disasters ?? [];
  const detection = useDetection();
  const [place, setPlace] = useState<Point>([17.735, 83.275]);
  const done = () => { onDone(); detection.reload(); };
  const foundFor = (d: Disaster) => detection.data?.recorded.find((r) => r.disaster_id === d.id);
  return (
    <div className="stack">
      <DetectionPanel {...detection} />
      <div className="split even">
        <div className="stack">
          <Panel title="Map">
            <p className="dim">Click the map to move the purple X. It sets the place of a danger area or a closed road.</p>
            <SituationMap situation={situation} picked={place} onPick={setPlace} />
          </Panel>
          <ByHand place={place} onDone={done} extra={extra} />
        </div>
        <div className="stack">
          <Panel title="Disasters happening now">
            {rows.length === 0 && <Empty>None right now. When the app finds one, it appears here by itself.</Empty>}
            {rows.map((d) => {
              const found = foundFor(d);
              return (
                <div key={d.id} className="stack">
                  {found && (!d.confirmed || !d.area_known) && <FoundDisaster disaster={d} found={found} place={place} onPlace={setPlace} onDone={done} />}
                  {d.confirmed && d.area_known && <DisasterEditor key={`${d.id}-${d.severity}-${d.radius_km}-${d.water_level_m}-${d.magnitude}`} disaster={d} why={found?.headline} onDone={done} />}
                </div>
              );
            })}
          </Panel>
          <Closures rows={situation?.closures ?? []} place={place} onDone={onDone} extra={closuresExtra} />
        </div>
      </div>
    </div>
  );
}

/** A backup for what the sources cannot see, such as a burst dam or a building fire. */
function ByHand({ place, onDone, extra }: { place: Point; onDone: () => void; extra: ReactNode }) {
  const [form, setForm] = useState({ type: 'FLOOD' as (typeof TYPES)[number], severity: 'MEDIUM' as Severity, radius_km: 1.5, water_level_m: 1, magnitude: 5.5 });
  const { busy, error, run } = useAction();
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const water = form.type === 'FLOOD' || form.type === 'CYCLONE';
    run(() => request('/disasters', 'POST', { ...form, lat: place[0], lon: place[1], water_level_m: water ? form.water_level_m : 0, magnitude: form.type === 'EARTHQUAKE' ? form.magnitude : 0 })).then(onDone);
  };
  return (
    <details className="glass-panel panel">
      <summary>Did the app miss a disaster? Add it by hand</summary>
      <p className="dim">You normally do not need this. Use it for what the sources cannot see, such as a burst dam or a building fire. Put the purple X on the place first. "How far" is the distance from the X to the edge of the danger.</p>
      <form className="fields" onSubmit={submit}>
        <Pick label="What happened?" value={form.type} options={TYPES} onChange={(type) => set({ type })} />
        <Pick label="How serious?" value={form.severity} options={SEVERITIES} onChange={(severity) => set({ severity })} />
        <NumberField label="How far? (km)" value={form.radius_km} min={0.1} max={20} step={0.1} onChange={(radius_km) => set({ radius_km })} />
        <Strength type={form.type} water={form.water_level_m} magnitude={form.magnitude} onChange={set} />
        <div className="row wide"><button className="btn-primary" disabled={busy}>Add disaster</button>{extra}</div>
      </form>
      <ErrorNote text={error} />
    </details>
  );
}

/** Water for floods and cyclones, magnitude for earthquakes, nothing for a fire. */
function Strength({ type, water, magnitude, onChange }: { type: string; water: number; magnitude: number; onChange: (v: { water_level_m: number } | { magnitude: number }) => void }) {
  if (type === 'EARTHQUAKE') return <NumberField label="Earthquake magnitude" value={magnitude} max={10} step={0.1} onChange={(v) => onChange({ magnitude: v })} />;
  if (type === 'WILDFIRE') return null;
  return <NumberField label="Water depth (m)" value={water} max={20} step={0.1} onChange={(v) => onChange({ water_level_m: v })} />;
}

function DisasterEditor({ disaster, why, onDone }: { disaster: Disaster; why?: string; onDone: () => void }) {
  const [severity, setSeverity] = useState(disaster.severity);
  const [radius, setRadius] = useState(disaster.radius_km);
  const [strength, setStrength] = useState({ water_level_m: disaster.water_level_m, magnitude: disaster.magnitude });
  const { busy, error, run } = useAction();
  const patch = (body: object) => run(() => request(`/disasters/${disaster.id}`, 'PATCH', body)).then(onDone);
  return (
    <div className="stack">
    <form className="fields rec" onSubmit={(e) => { e.preventDefault(); patch({ severity, radius_km: radius, ...strength }); }}>
      <h3>{words(disaster.type)} #{disaster.id} {disaster.simulated && '(test)'}</h3>
      {why && <p className="dim wide">Found automatically. {why}.</p>}
      <Pick label="How serious?" value={severity} options={SEVERITIES} onChange={setSeverity} />
      <NumberField label="How far? (km)" value={radius} min={0.1} max={20} step={0.1} onChange={setRadius} />
      <Strength type={disaster.type} water={strength.water_level_m} magnitude={strength.magnitude} onChange={(v) => setStrength({ ...strength, ...v })} />
      <div className="row wide">
        <button className="btn-primary" disabled={busy}>Save changes</button>
        <button type="button" className="btn-secondary" disabled={busy} onClick={() => patch({ status: 'CLOSED' })}>Mark as over</button>
      </div>
      <ErrorNote text={error} />
    </form>
    <WhatIfPanel disaster={disaster} />
    </div>
  );
}

function ShelterEditor({ shelter, onDone }: { shelter: Shelter; onDone: () => void }) {
  const [capacity, setCapacity] = useState(shelter.capacity);
  const [occupancy, setOccupancy] = useState(shelter.occupancy);
  const [water, setWater] = useState<number>(NaN); // left empty, the forecast keeps counting down
  const { busy, error, run } = useAction();
  const save = (e: FormEvent) => { e.preventDefault(); run(() => request(`/shelters/${shelter.id}`, 'PUT', { capacity, occupancy, ...(!Number.isNaN(water) && { water_l: water }) })).then(onDone); };
  return (
    <form className="fields rec" onSubmit={save}>
      <h3>{shelter.name} {shelter.flooded && <Badge value="IN_DANGER_ZONE" />}</h3>
      <NumberField label="Capacity" value={capacity} max={10000} onChange={setCapacity} />
      <NumberField label="People inside" value={occupancy} max={10000} onChange={setOccupancy} />
      <label>Water in stock (l)<input type="number" min={0} max={1000000} step="any" placeholder="Optional" value={Number.isNaN(water) ? '' : water} onChange={(e) => setWater(e.target.valueAsNumber)} /></label>
      <button className="btn-secondary" disabled={busy}>Save</button>
      <ErrorNote text={error} />
    </form>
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

function AddNews({ extra }: { extra: ReactNode }) {
  const [source, setSource] = useState('');
  const [content, setContent] = useState('');
  const { busy, error, run } = useAction();
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (await run(() => request('/news', 'POST', { source, content }))) setContent('');
  };
  return (
    <Panel title="Add a report for checking" extra={extra}>
      <form className="stack" onSubmit={submit}>
        <label>Source<input required maxLength={100} value={source} onChange={(e) => setSource(e.target.value)} /></label>
        <label>Report<textarea required maxLength={2000} value={content} onChange={(e) => setContent(e.target.value)} /></label>
        <ErrorNote text={error} />
        <button className="btn-primary" disabled={busy}>Send to the news agent</button>
      </form>
    </Panel>
  );
}
