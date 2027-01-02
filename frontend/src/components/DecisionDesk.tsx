import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { request, useAction, useData } from '../api';
import { claimNow, disasterSize, duration, freePlaces, recKey, recLevel, recTitle, toOpen, words } from '../logic';
import type { AiStatus, Overview, Recommendation, Situation, Sos } from '../types';
import DecisionDetail from './DecisionDetail';
import SituationMap from './SituationMap';
import { Badge, Empty, ErrorNote } from './ui';

interface Props { situation?: Situation; requests: Sos[]; recs?: Recommendation[]; onDone: () => void }

/** The main screen: briefing, ranked list, one open decision and the map that belongs to it. */
export default function DecisionDesk({ situation, requests, recs, onDone }: Props) {
  const { data: ai } = useData<AiStatus>('/ai/status');
  const [chosen, setChosen] = useState('');
  const [now, setNow] = useState(Date.now);
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 5000); return () => clearInterval(t); }, []);

  const list = recs ?? [];
  const loaded = useMemo(() => Date.now(), [recs]); // the server sends the seconds left, so clocks need not agree
  const claimOf = (r?: Recommendation) => claimNow(r, (now - loaded) / 1000);
  const rec = toOpen(list, chosen, claimOf); // after a decision, the next most urgent opens by itself
  const claiming = useAction();
  const claim = (r: Recommendation) => claiming.run(() => request(`/recommendations/${r.id}/claim`, 'POST')).then((ok) => { onDone(); return ok; });
  const pick = (r: Recommendation) => { setChosen(recKey(r)); if (!claimOf(r)) claim(r); };

  // Someone who has just decided is at work, so the next decision becomes theirs. A page that only stands open claims nothing.
  const decided = useRef({ key: '', at: 0 });
  const shown = rec ? recKey(rec) : '';
  useEffect(() => {
    if (!rec || decided.current.key === shown || Date.now() - decided.current.at > 10000 || claimOf(rec)) return;
    // If someone else was faster, the next one opens and this runs again. Choosing it keeps it open when the time is over.
    claim(rec).then((ok) => { if (ok) { decided.current.at = 0; setChosen((c) => c || shown); } });
  }, [shown]);

  const sosOf = (r?: Recommendation) => requests.find((s) => s.id === r?.sos_request_id);
  const open = useMemo(() => requests.filter((s) => !['RESOLVED', 'CLOSED', 'REJECTED'].includes(s.status)), [requests]);
  const routes = useMemo(() => {
    if (!rec || (rec.kind !== 'SOS_RESPONSE' && rec.kind !== 'REDIRECT')) return [];
    const { hospital, hospital_route, shelter, shelter_route } = rec.content;
    return [...(hospital_route ? [{ path: hospital_route.path, label: `To ${hospital?.name}` }] : []),
      ...(shelter_route ? [{ path: shelter_route.path, label: `To ${shelter?.name}` }] : [])];
  }, [rec]);

  return (
    <>
      <Briefing situation={situation} />
      {ai?.enabled && <AskAgents service={ai.service!} />}
      <div className="desk">
        <section className="glass-panel list-panel" aria-label="Decisions waiting">
          <h2>Decisions waiting <span className="count">{list.length}</span></h2>
          {recs && list.length === 0 && <Empty>Nothing is waiting. New SOS requests appear here with a plan from the agents.</Empty>}
          <ul>
            {list.map((r) => {
              const since = sosOf(r)?.submitted_at ?? r.created_at;
              const held = claimOf(r);
              return (
                <li key={recKey(r)}>
                  <button className="queue-item" aria-current={r === rec ? 'true' : undefined} onClick={() => pick(r)}>
                    <span className="queue-title">{recTitle(r, sosOf(r))}</span>
                    <span className="row"><Badge value={recLevel(r)} />
                      <span className="dim">waiting {duration((now - Date.parse(r.kind === 'REDIRECT' ? r.created_at : since)) / 1000)}</span>
                      {r.content.gaps.length > 0 && <span className="gap-mark">Gap</span>}
                    </span>
                    {held && <span className="dim">{held.mine ? 'You are handling this' : `Being handled by ${held.name}`}</span>}
                  </button>
                </li>
              );
            })}
          </ul>
        </section>
        <section className="glass-panel panel">
          {rec ? <DecisionDetail rec={rec} all={list} sos={sosOf(rec)} ai={ai} onDone={onDone} claim={claimOf(rec)} onDecided={() => { decided.current = { key: recKey(rec), at: Date.now() }; setChosen(''); }}
            onClaim={() => claim(rec)} onRelease={() => claiming.run(() => request('/claim', 'DELETE')).then(onDone)} claimError={claiming.error} />
            : <Empty>When a decision is waiting, the plan and the agents' reasons open here.</Empty>}
        </section>
        <section className="glass-panel map-panel" aria-label="Map">
          <SituationMap situation={situation} requests={open} routes={routes} selected={rec?.sos_request_id ?? undefined} />
        </section>
      </div>
    </>
  );
}

/** The official asks the coordinator agent a question in their own words. It can read everything and change nothing. */
function AskAgents({ service }: { service: string }) {
  const [question, setQuestion] = useState('');
  const [reply, setReply] = useState<{ question: string; answer: string; tools: string[] }>();
  const { busy, error, run } = useAction();
  const ask = (e: FormEvent) => {
    e.preventDefault();
    run(async () => setReply({ question, ...await request<{ answer: string; tools: string[] }>('/ai/ask', 'POST', { question }) }));
  };
  return (
    <section className="glass-panel ask" aria-label="Ask the agents">
      <form onSubmit={ask}>
        <label htmlFor="ask">Ask the agents</label>
        <input id="ask" value={question} maxLength={500} placeholder="What should I decide first, and why?" onChange={(e) => setQuestion(e.target.value)} />
        <button className="btn-primary" disabled={busy || question.trim().length < 2}>{busy ? 'Thinking' : 'Ask'}</button>
      </form>
      <ErrorNote text={error} />
      {reply && !busy && (
        <div role="status">
          <p className="dim">{reply.question}</p>
          <p>{reply.answer}</p>
          <p className="dim">Looked at: {reply.tools.map((t) => t.replace('read_', '')).join(', ') || 'nothing'}. Written by AI using {service}. It can be wrong.</p>
        </div>
      )}
    </section>
  );
}

function Briefing({ situation }: { situation?: Situation }) {
  const { data, error } = useData<Overview>('/overview');
  const teams = situation?.teams ?? [];
  const dry = situation?.hospitals.filter((h) => !h.flooded) ?? [];
  const sum = (values: number[]) => values.reduce((a, b) => a + b, 0);
  const facts = [
    ['Rescue teams free', `${teams.filter((t) => t.status === 'AVAILABLE').length} of ${teams.length}`],
    ['Ambulances free', sum(dry.map((h) => h.ambulances))],
    ['Beds and ICU free', `${sum(dry.map((h) => h.available_beds))} and ${sum(dry.map((h) => h.icu_capacity))}`],
    ['Shelter places free', sum((situation?.shelters ?? []).filter((s) => !s.flooded).map(freePlaces))],
    ['Usual decision time', data?.median_decision_seconds == null ? 'No decisions yet' : duration(data.median_decision_seconds)],
  ];
  return (
    <section className="glass-panel briefing" aria-label="Briefing">
      <div>
        <h2>Briefing</h2>
        <ErrorNote text={error} />
        {situation?.disasters.map((d) => (
          <p key={d.id} className="dim">{words(d.type)}, {words(d.severity).toLowerCase()} severity, {disasterSize(d)}{d.simulated && ', test data'}</p>
        ))}
        {data?.brief.length === 0 && <p className="calm">{situation?.disasters.length ? 'No requests are waiting.' : 'No active disaster and no requests waiting.'}</p>}
        <ul>{data?.brief.map((line) => <li key={line.text} className={line.level}>{line.text}</li>)}</ul>
      </div>
      <dl>{facts.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
    </section>
  );
}
