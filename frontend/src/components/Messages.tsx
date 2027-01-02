import { MessageSquare } from 'lucide-react';
import { useState, type FormEvent, type ReactNode } from 'react';
import { request, useAction, useData } from '../api';
import { time, words } from '../logic';
import type { Point, PublicMessage, Severity, Situation } from '../types';
import SituationMap from './SituationMap';
import { Badge, Empty, ErrorNote, NumberField, Panel, Pick } from './ui';

const CHANNELS = ['SMS', 'CALL', 'SOCIAL_MEDIA'] as const;
const TYPES = ['MEDICAL', 'TRAPPED', 'EVACUATION', 'SUPPLIES'] as const;
const SEVERITIES = ['LOW', 'MEDIUM', 'HIGH', 'CRITICAL'] as const;

/** Messages in people's own words. The triage agent drafts a request, the official checks it and makes it real. */
export default function Messages({ situation, onDone, extra }: { situation?: Situation; onDone: () => void; extra: ReactNode }) {
  const { data, error, reload } = useData<PublicMessage[]>('/messages');
  const [chosen, setChosen] = useState<number>();
  const waiting = (data ?? []).filter((m) => m.status === 'NEW').sort((a, b) => Number(b.draft.asks_for_help) - Number(a.draft.asks_for_help)
    || SEVERITIES.indexOf(b.draft.severity) - SEVERITIES.indexOf(a.draft.severity) || a.id - b.id);
  const done = (data ?? []).filter((m) => m.status !== 'NEW');
  const open = waiting.find((m) => m.id === chosen) ?? waiting[0];
  const refresh = () => { reload(); onDone(); };
  return (
    <div className="split even">
      <div className="stack">
        <AddMessages onDone={reload} extra={extra} />
        <Panel title={`Waiting to be checked (${waiting.length})`}>
          <ErrorNote text={error} />
          {data && waiting.length === 0 && <Empty>No messages are waiting.</Empty>}
          <ul className="pick-list">
            {waiting.map((m) => (
              <li key={m.id}>
                <button className="queue-item" aria-current={m === open ? 'true' : undefined} onClick={() => setChosen(m.id)}>
                  <span>{m.content}</span>
                  <span className="row">{m.draft.asks_for_help ? <><Badge value={m.draft.severity} /><span className="dim">{words(m.draft.emergency_type)}</span></> : <span className="dim">Does not ask for help</span>}
                    <span className="dim">{words(m.channel)}, {time(m.created_at)}</span>
                    {m.draft.same_as && <span className="gap-mark">Looks like message #{m.draft.same_as}</span>}</span>
                </button>
              </li>
            ))}
          </ul>
        </Panel>
        {done.length > 0 && (
          <Panel title="Handled">
            <ul className="list">
              {done.slice(0, 20).map((m) => (
                <li key={m.id}>
                  <div className="row between"><span>{m.content || 'Text deleted after 30 days.'}</span><Badge value={m.status} /></div>
                  {m.sos_request_id && <p className="dim">SOS #{m.sos_request_id}. {m.replies.length ? 'Answer to send back by hand:' : 'The answer appears here after the plan is approved.'}</p>}
                  {m.replies.map((r) => <p key={r} className="quote">{r}</p>)}
                </li>
              ))}
            </ul>
          </Panel>
        )}
      </div>
      {open && <Draft key={`${open.id}-${open.draft.read_by ?? ''}`} message={open} situation={situation} onDone={refresh} />}
    </div>
  );
}

function AddMessages({ onDone, extra }: { onDone: () => void; extra: ReactNode }) {
  const [channel, setChannel] = useState<(typeof CHANNELS)[number]>('SMS');
  const [text, setText] = useState('');
  const { busy, error, run } = useAction();
  const lines = text.split('\n').map((l) => l.trim()).filter(Boolean);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (await run(() => request('/messages', 'POST', { channel, messages: lines }))) { setText(''); onDone(); }
  };
  return (
    <Panel title="Add public messages" icon={<MessageSquare size={18} color="var(--accent-cyan)" />} extra={extra}>
      <form className="stack" onSubmit={submit}>
        <Pick label="Where they came from" value={channel} options={CHANNELS} onChange={setChannel} />
        <label>Messages, one on each line<textarea required rows={4} value={text} placeholder="Please help, 5 people stuck on the roof near Town Hall" onChange={(e) => setText(e.target.value)} /></label>
        <ErrorNote text={error} />
        <button className="btn-primary" disabled={busy || !lines.length || lines.length > 50}>{busy ? 'Reading' : 'Read these messages'}</button>
        {lines.length > 50 && <p className="note note-warn">Add at most 50 messages at a time, or use a file for more.</p>}
      </form>
    </Panel>
  );
}

function Draft({ message, situation, onDone }: { message: PublicMessage; situation?: Situation; onDone: () => void }) {
  const { draft } = message;
  const [type, setType] = useState(draft.emergency_type as (typeof TYPES)[number]);
  const [severity, setSeverity] = useState<Severity>(draft.severity);
  const [people, setPeople] = useState(draft.people);
  const [place, setPlace] = useState<Point | null>(draft.place && [draft.place.lat, draft.place.lon]);
  const { busy, error, run } = useAction();
  const act = (path: string, body?: object) => run(() => request(`/messages/${message.id}/${path}`, 'POST', body)).then((ok) => { if (ok) onDone(); });
  const send = (e: FormEvent) => {
    e.preventDefault();
    if (place) act('request', { lat: place[0], lon: place[1], emergency_type: type, severity, people, note: message.content.slice(0, 500) });
  };
  return (
    <Panel title={`Check message #${message.id}`}>
      <p className="quote">{message.content}</p>
      {draft.summary && <p className="advice">{draft.summary}</p>}
      <p className="dim">{draft.read_by ? `Read by AI using ${draft.read_by}. It can be wrong.` : 'Filled in by the triage agent from words in the message.'}
        {draft.place && ` Place: ${draft.place.name}.`}{!draft.place && draft.place_words && ` The message says: ${draft.place_words}.`}</p>
      {draft.missing.length > 0 && <p className="note note-warn">The message does not say the {draft.missing.join(' or the ')}. Please check.</p>}
      <SituationMap situation={situation} picked={place} onPick={setPlace} />
      <form className="fields fields-three" onSubmit={send}>
        <Pick label="What is wrong?" value={type} options={TYPES} onChange={setType} />
        <Pick label="How serious?" value={severity} options={SEVERITIES} onChange={setSeverity} />
        <NumberField label="People" value={people} min={1} max={50} onChange={setPeople} />
        <button className="btn-danger wide" disabled={busy || !place}>{place ? 'Make this an SOS request' : 'Click the map to set the place'}</button>
        <div className="row wide">
          <button type="button" className="btn-secondary" disabled={busy} onClick={() => act('dismiss')}>Not a request</button>
          <button type="button" className="btn-secondary" disabled={busy} onClick={() => act('dismiss?to_news=true')}>Send to news check</button>
        </div>
      </form>
      <ErrorNote text={error} />
    </Panel>
  );
}
