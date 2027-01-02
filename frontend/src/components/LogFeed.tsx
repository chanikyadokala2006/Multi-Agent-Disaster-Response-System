import { Terminal } from 'lucide-react';
import { useData } from '../api';
import { readable, time, words } from '../logic';
import type { AuditEntry } from '../types';
import { Empty, ErrorNote, Panel } from './ui';

export default function LogFeed() {
  const { data: logs = [], error } = useData<AuditEntry[]>('/audit?limit=300');
  return (
    <Panel title="Audit trail" icon={<Terminal size={18} color="var(--accent-cyan)" />} extra={<span className="dim">Newest first</span>}>
      <ErrorNote text={error} />
      <div className="feed" tabIndex={0} aria-label="Audit trail entries">
        {logs.length === 0 && <Empty>Nothing recorded yet.</Empty>}
        {logs.map((log) => (
          <div key={log.id} className="log">
            <span className="dim">{time(log.timestamp)}</span>
            <strong>{log.who}</strong>
            <span>{words(log.action)} <span className="dim">{readable(log.details)}</span></span>
          </div>
        ))}
      </div>
    </Panel>
  );
}
