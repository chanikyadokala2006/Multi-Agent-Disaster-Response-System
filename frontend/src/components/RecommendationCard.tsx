import { useEffect, useState } from 'react';
import { request, useAction } from '../api';
import { explain, people, planSteps, recTitle, redirectSteps, words } from '../logic';
import type { Point, Recommendation, Sos } from '../types';
import { Badge, ErrorNote } from './ui';

interface Props { rec: Recommendation; sos?: Sos; onRoute: (r: { path: Point[]; label: string }[]) => void; onDone: () => void }

export default function RecommendationCard({ rec, sos, onRoute, onDone }: Props) {
  const [note, setNote] = useState('');
  const [accept, setAccept] = useState(false);
  const [why, setWhy] = useState<Record<string, object>>();
  const { busy, error, run } = useAction();
  const { gaps } = rec.content;
  const plan = rec.kind === 'SOS_RESPONSE' || rec.kind === 'REDIRECT' ? rec.content : null;

  useEffect(() => () => onRoute([]), [onRoute]);

  const decide = (approve: boolean) =>
    run(() => request(`/recommendations/${rec.id}/decision`, 'POST', { approve, note, accept_gaps: accept })).then(onDone);
  const showRoutes = () => onRoute([
    ...(plan?.hospital_route ? [{ path: plan.hospital_route.path, label: `To ${plan.hospital?.name}` }] : []),
    ...(plan?.shelter_route ? [{ path: plan.shelter_route.path, label: `To ${plan.shelter?.name}` }] : [])]);

  const steps = rec.kind === 'SOS_RESPONSE' ? planSteps(rec.content)
    : rec.kind === 'REDIRECT' ? redirectSteps(rec.content)
    : rec.kind === 'REALLOCATION' ? rec.content.transfers.map((t) => `Move ${t.amount} ${words(t.item).toLowerCase()} from ${t.from} to ${t.to}`)
      : [`Change severity from ${words(rec.content.current_severity)} to ${words(rec.content.severity)} and send a public alert`,
        ...(rec.content.flooded_facilities.length ? [`Warn people away from ${rec.content.flooded_facilities.join(', ')}`] : [])];

  return (
    <article className="rec">
      <div className="row between">
        <h3>{recTitle(rec)}</h3>
        {rec.kind === 'SOS_RESPONSE' && <Badge value={rec.content.priority} />}
        {rec.kind === 'REDIRECT' && <Badge value="PLACE_FLOODED" />}
      </div>
      {sos && <p className="dim">{words(sos.emergency_type)}, reported as {words(sos.severity).toLowerCase()}, {people(sos.people)}. {sos.note}</p>}
      <p>If you approve:</p>
      <ul className="steps">{steps.map((s) => <li key={s}>{s}</li>)}</ul>
      {gaps.length > 0 && (
        <div className="note note-warn">
          <strong>Not covered:</strong> {gaps.join('. ')}.
          <label className="check"><input type="checkbox" checked={accept} onChange={(e) => setAccept(e.target.checked)} /> I accept this gap</label>
        </div>
      )}
      <label>Note <span className="dim">(needed to reject)</span>
        <input value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
      </label>
      <ErrorNote text={error} />
      <div className="row">
        <button className="btn-primary" disabled={busy || (gaps.length > 0 && !accept)} onClick={() => decide(true)}>Approve</button>
        <button className="btn-danger" disabled={busy || !note.trim()} onClick={() => decide(false)}>Reject</button>
        {(plan?.hospital_route || plan?.shelter_route) && <button className="btn-secondary" onClick={showRoutes}>Show routes</button>}
        <button className="btn-secondary" aria-expanded={!!why} disabled={busy}
          onClick={() => (why ? setWhy(undefined) : run(async () => setWhy(await request(`/recommendations/${rec.id}/agents`))))}>
          {why ? 'Hide reasons' : 'Why?'}
        </button>
      </div>
      {why && Object.entries(why).map(([agent, finding]) => (
        <div key={agent} className="why">
          <h4>{agent.replace('Agent', ' agent')}</h4>
          <dl>{explain(finding).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
        </div>
      ))}
    </article>
  );
}
