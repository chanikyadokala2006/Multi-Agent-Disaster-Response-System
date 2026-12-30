import { Megaphone } from 'lucide-react';
import { download, useAction, useData } from '../api';
import { time } from '../logic';
import type { Alert } from '../types';
import { Empty, ErrorNote, Panel } from './ui';

export default function Alerts({ canExport = false }: { canExport?: boolean }) {
  const action = useAction();
  const { data = [], error } = useData<Alert[]>('/alerts');
  return (
    <Panel title="Official alerts" icon={<Megaphone size={18} color="var(--accent-amber)" />}>
      <ErrorNote text={error || action.error} />
      {data.length === 0 && <Empty>No official alerts yet. Alerts appear here after an official approves them.</Empty>}
      <ul className="list">
        {data.map((a) => (
          <li key={a.id}><p>{a.message}</p><span className="dim">{time(a.issued_at)}, {a.recipient_user_id ? 'sent to one citizen' : 'public'}</span>
            {canExport && !a.recipient_user_id && <button className="btn-secondary small" disabled={action.busy} title="Common Alerting Protocol, the format that phone networks and broadcasters read"
              onClick={() => action.run(() => download(`/alerts/${a.id}/cap`, `alert-${a.id}.cap.xml`))}>Download as CAP file</button>}
          </li>
        ))}
      </ul>
    </Panel>
  );
}
