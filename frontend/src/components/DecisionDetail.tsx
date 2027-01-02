import { useEffect, useRef, useState } from 'react';
import { request, useAction, useData } from '../api';
import { agentSays, aiState, duration, explain, people, recKey, recLevel, recSteps, recTitle, rivals, words } from '../logic';
import type { AiStatus, Claim, Recommendation, Sos } from '../types';
import PlanChange from './PlanChange';
import { Badge, ErrorNote } from './ui';

interface Props { rec: Recommendation; all: Recommendation[]; sos?: Sos; ai?: AiStatus; onDone: () => void;
  claim?: Claim; claimError?: string; onClaim?: () => void; onRelease?: () => void; onDecided?: () => void;
}

/** One decision: what will happen, what is missing, what each agent found, and the two buttons. */
export default function DecisionDetail({ rec, all, sos, ai, onDone, claim, claimError = '', onClaim, onRelease, onDecided }: Props) {
  const [note, setNote] = useState('');
  const [accept, setAccept] = useState(false);
  const [changed, setChanged] = useState(false);
  const [settling, setSettling] = useState(false);
  const { busy, error, run } = useAction();
  const { data: findings } = useData<Record<string, object>>(`/recommendations/${rec.id}/agents`);
  const key = recKey(rec);
  const shown = useRef({ key, id: rec.id });

  // If the agents replace the plan while it is open, say so. Another plan or request pauses the button, so nobody approves it unread.
  useEffect(() => {
    const before = shown.current;
    shown.current = { key, id: rec.id };
    if (before.id === rec.id) return;
    setAccept(false);
    setChanged(before.key === key);
    if (before.key !== key) setNote('');
    setSettling(true);
    const timer = setTimeout(() => setSettling(false), 1500);
    return () => clearTimeout(timer);
  }, [rec.id, key]); // not `rec`: a refresh of the same plan must not cancel the timer

  const { gaps } = rec.content;
  const advice = rec.kind === 'SOS_RESPONSE' ? rec.content.ai : undefined;
  const chosen = rec.kind === 'SOS_RESPONSE' ? rec.content.chosen_by_official : undefined;
  const others = rivals(rec, all);
  const taken = !!claim && !claim.mine; // the server refuses it too
  const decide = (approve: boolean) =>
    run(() => request(`/recommendations/${rec.id}/decision`, 'POST', { approve, note, accept_gaps: accept })).then((ok) => { if (ok) onDecided?.(); onDone(); });

  return (
    <article className="decision" aria-label="Selected decision">
      <div className="row between">
        <h3>{recTitle(rec, sos)}</h3>
        <Badge value={recLevel(rec)} />
      </div>
      {onClaim && <Handling claim={claim} error={claimError} onClaim={onClaim} onRelease={onRelease} />}
      {sos && <p className="quote">{sos.note ? `The request says: ${sos.note}` : 'The request has no details.'} <span className="dim">The sender called it {words(sos.severity).toLowerCase()}.</span></p>}
      {changed && <p className="note note-warn" role="status">This plan has changed. Check it again.</p>}

      {advice?.summary && <p className="advice"><strong>AI advice:</strong> {advice.summary}</p>}
      {advice && advice.refused.length > 0 && <p className="note note-warn">Part of this advice was stopped by the safety rules. {advice.refused.join('. ')}. Go by the list below.</p>}
      {!advice && rec.kind === 'SOS_RESPONSE' && ai && !chosen?.length && <p className="dim">{aiState(ai, rec.sos_request_id!)}</p>}

      <h4>What happens if you approve</h4>
      <ul className="steps">{recSteps(rec).map((s) => <li key={s}>{s}</li>)}</ul>
      {advice?.disagrees?.map((d) => (
        <div key={d.about} className="note note-warn">
          <p>{d.text}</p>
          <button className="btn-secondary small" disabled={busy || taken} onClick={() => run(() => request(`/recommendations/${rec.id}/change`, 'POST', { [d.about]: 0 })).then(onDone)}>
            {d.about === 'shelter' ? 'Leave out the shelter' : 'Leave out the hospital and ambulance'}</button>
        </div>
      ))}
      {!!chosen?.length && <p className="dim">Chosen by an official: {chosen.map((c) => (c === 'kit_from' ? 'supplies' : words(c).toLowerCase())).join(', ')}. The agents filled in the rest.</p>}
      {rec.kind === 'SOS_RESPONSE' && !taken && <PlanChange key={key} recId={rec.id} plan={rec.content} onDone={onDone} />}
      {others.length > 0 && <p className="dim">SOS {others.map((n) => `#${n}`).join(', ')} also {others.length === 1 ? 'needs' : 'need'} this team. The agents will plan again for {others.length === 1 ? 'it' : 'them'}.</p>}
      {gaps.length > 0 && (
        <div className="note note-warn">
          <strong>Not covered:</strong> {gaps.join('. ')}.
          <label className="check"><input type="checkbox" checked={accept} onChange={(e) => setAccept(e.target.checked)} /> I accept this gap</label>
        </div>
      )}

      <div className="actions">
        <button className="btn-approve" disabled={busy || taken || settling || (gaps.length > 0 && !accept)} onClick={() => decide(true)}>Approve</button>
        <label className="grow">Reason <span className="dim">needed to reject</span>
          <input value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
        </label>
        <button className="btn-danger" disabled={busy || taken || !note.trim()} onClick={() => decide(false)}>Reject</button>
      </div>
      <ErrorNote text={error} />

      <h4>Why the agents suggest this</h4>
      <div className="agents">
        {findings && Object.entries(findings).map(([agent, finding]) => (
          <details key={agent}>
            <summary><strong>{agent.replace('Agent', '')}</strong><span>{advice?.agents[agent] ? `AI: ${advice.agents[agent].reason}` : agentSays(agent, finding)}</span></summary>
            <dl>
              {advice?.agents[agent] && <>
                <div><dt>Was asked</dt><dd>{advice.agents[agent].question}</dd></div>
                <div><dt>Looked at</dt><dd>{advice.agents[agent].tools.map((t) => words(t.replace(/^(list|read)_/, '')).toLowerCase()).join(', ') || 'only the request'}</dd></div>
                <div><dt>Rules found</dt><dd>{agentSays(agent, finding)}</dd></div>
              </>}
              {explain(finding).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
            </dl>
          </details>
        ))}
      </div>
      {advice && (
        <div className="dim">
          {advice.changed.length > 0 && <p>The AI agents changed the first plan. {advice.changed.join('. ')}.</p>}
          {advice.changed.length + advice.refused.length === 0 && advice.disagrees?.length === 0 && <p>The AI agents found nothing to change in this plan.</p>}
          <p>Lines that start with "AI" were written by {advice.service} and can be wrong. The other lines come from fixed rules.</p>
        </div>
      )}
      {sos && <p className="dim">{people(sos.people)} at {sos.lat.toFixed(4)}, {sos.lon.toFixed(4)}</p>}
    </article>
  );
}

/** Who is handling this decision. Without an answer in two minutes it goes back to the list for everyone. */
function Handling({ claim, error, onClaim, onRelease }: { claim?: Claim; error: string; onClaim: () => void; onRelease?: () => void }) {
  if (claim && !claim.mine) return <p className="note note-warn" role="status">Being handled by {claim.name}. If they do not decide, you can take it in {duration(claim.seconds_left)}.</p>;
  return (
    <div>
      <div className="row">
        <span className="dim">{claim ? `You are handling this for ${duration(claim.seconds_left)}.` : 'Nobody is handling this.'}</span>
        <button className="btn-secondary small" onClick={onClaim}>{claim ? 'I need more time' : 'Handle this'}</button>
        {claim && <button className="btn-secondary small" onClick={onRelease}>Put it back</button>}
      </div>
      <ErrorNote text={error} />
    </div>
  );
}
