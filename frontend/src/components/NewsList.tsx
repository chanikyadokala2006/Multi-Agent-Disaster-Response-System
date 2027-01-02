import { Newspaper } from 'lucide-react';
import { request, useAction, useData } from '../api';
import type { News } from '../types';
import { Badge, Empty, ErrorNote, LongList, Panel } from './ui';

export default function NewsList({ canJudge = false }: { canJudge?: boolean }) {
  const { data = [], error, reload } = useData<News[]>('/news');
  const action = useAction();
  const judge = (id: number, status: string) =>
    action.run(() => request(`/news/${id}/verdict`, 'POST', { status })).then(reload);
  return (
    <Panel title="Disaster news" icon={<Newspaper size={18} color="var(--accent-cyan)" />}>
      <p className="dim">Corroborated, unverified and disputed come from the news agent. Only an official can mark a report verified or false.</p>
      <ErrorNote text={error || action.error} />
      {data.length === 0 && <Empty>No news reports yet.</Empty>}
      <LongList rows={data} text={(n) => `${n.source} ${n.content} ${n.verification_status}`}>{(shown) => <ul className="list">
        {shown.map((n) => (
          <li key={n.id}>
            <div className="row between"><strong>{n.source}</strong><Badge value={n.verification_status} /></div>
            <p>{n.content}{n.url && <> <a href={n.url} target="_blank" rel="noreferrer">Open source</a></>}</p>
            <p className="dim">Agent check: {n.reasons}</p>
            {canJudge && !['VERIFIED', 'FALSE'].includes(n.verification_status) && (
              <div className="row">
                <button className="btn-secondary" disabled={action.busy} onClick={() => judge(n.id, 'VERIFIED')}>Mark verified</button>
                <button className="btn-secondary" disabled={action.busy} onClick={() => judge(n.id, 'FALSE')}>Mark false</button>
              </div>
            )}
          </li>
        ))}
      </ul>}</LongList>
    </Panel>
  );
}
