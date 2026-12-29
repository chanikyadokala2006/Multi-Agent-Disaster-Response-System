import { useEffect, useRef, useState } from 'react';
import { request, useAction, useData } from '../api';
import { agentSays, explain, people, recKey, recLevel, recSteps, recTitle, rivals, words } from '../logic';
import type { Recommendation, Sos } from '../types';
import { Badge, ErrorNote } from './ui';

interface Props { rec: Recommendation; all: Recommendation[]; sos?: Sos; onDone: () => void }

/** One decision: what will happen, what is missing, what each agent found, and the two buttons. */
export default function DecisionDetail({ rec, all, sos, onDone }: Props) {
  const [note, setNote] = useState('');
  const [accept, setAccept] = useState(false);
  const [changed, setChanged] = useState(false);
  const [settling, setSettling] = useState(false);
  const { busy, error, run } = useAction();
  const { data: findings } = useData<Record<string, object>>(`/recommendations/${rec.id}/agents`);
  const shown = useRef({ key: recKey(rec), id: rec.id });

  // If the agents replace the plan while it is open, say so and pause the button, so nobody approves it unread.
  useEffect(() => {
    const before = shown.current;
    shown.current = { key: recKey(rec), id: rec.id };
    if (before.id === rec.id) return;
    setAccept(false);
    if (before.key !== shown.current.key) { setNote(''); setChanged(false); return; }
    setChanged(true);
    setSettling(true);
    const timer = setTimeout(() => setSettling(false), 1500);
    return () => clearTimeout(timer);
  }, [rec]);

  const { gaps } = rec.content;
  const others = rivals(rec, all);
  const decide = (approve: boolean) =>
    run(() => request(`/recommendations/${rec.id}/decision`, 'POST', { approve, note, accept_gaps: accept })).then(onDone);

  return (
    <article className="decision" aria-label="Selected decision">
      <div className="row between">
        <h3>{recTitle(rec, sos)}</h3>
        <Badge value={recLevel(rec)} />
      </div>
      {sos && <p className="quote">{sos.note || 'No details given.'} <span className="dim">Reported as {words(sos.severity).toLowerCase()}.</span></p>}
      {changed && <p className="note note-warn" role="status">Conditions changed and the agents updated this plan. Check it again.</p>}

      <h4>If you approve</h4>
      <ul className="steps">{recSteps(rec).map((s) => <li key={s}>{s}</li>)}</ul>
      {others.length > 0 && <p className="dim">SOS {others.map((n) => `#${n}`).join(', ')} also {others.length === 1 ? 'needs' : 'need'} this team. The agents will plan again for {others.length === 1 ? 'it' : 'them'}.</p>}
      {gaps.length > 0 && (
        <div className="note note-warn">
          <strong>Not covered:</strong> {gaps.join('. ')}.
          <label className="check"><input type="checkbox" checked={accept} onChange={(e) => setAccept(e.target.checked)} /> I accept this gap</label>
        </div>
      )}

      <div className="actions">
        <button className="btn-approve" disabled={busy || settling || (gaps.length > 0 && !accept)} onClick={() => decide(true)}>Approve</button>
        <label className="grow">Reason <span className="dim">needed to reject</span>
          <input value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
        </label>
        <button className="btn-danger" disabled={busy || !note.trim()} onClick={() => decide(false)}>Reject</button>
      </div>
      <ErrorNote text={error} />

      <h4>What the agents found</h4>
      <div className="agents">
        {findings && Object.entries(findings).map(([agent, finding]) => (
          <details key={agent}>
            <summary><strong>{agent.replace('Agent', '')}</strong><span>{agentSays(agent, finding)}</span></summary>
            <dl>{explain(finding).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
          </details>
        ))}
      </div>
      {sos && <p className="dim">{people(sos.people)} at {sos.lat.toFixed(4)}, {sos.lon.toFixed(4)}</p>}
    </article>
  );
}
