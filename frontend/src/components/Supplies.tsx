import { Droplets } from 'lucide-react';
import { request, useAction, useData } from '../api';
import { duration, time, words } from '../logic';
import type { Supplies } from '../types';
import { ErrorNote, LongList, Panel } from './ui';

/** How long water, fuel and medical kits will last, and what is on order. */
export function SupplyList() {
  const { data, error, reload } = useData<Supplies>('/supplies');
  const action = useAction();
  const rows = data?.forecast ?? [];
  const soonest = rows.length > 30 ? [...rows].sort((a, b) => (a.hours_left ?? Infinity) - (b.hours_left ?? Infinity) || 0) : rows;
  return (
    <Panel title="When supplies run out" icon={<Droplets size={18} color="var(--accent-cyan)" />}>
      <p className="dim">Water is counted at 15 litres a person each day. Below one day, the resource agent asks an official to order more.</p>
      <ErrorNote text={error || action.error} />
      {!!data?.orders.length && (
        <ul className="list">
          {data.orders.map((o) => (
            <li key={o.id} className="row between"><span>On order for {o.place}: {o.amount} {o.item === 'medical kits' ? o.item : `litres of ${o.item}`}, since {time(o.created_at)}</span>
              <button className="btn-secondary small" disabled={action.busy} onClick={() => action.run(() => request(`/supplies/orders/${o.id}/delivered`, 'POST')).then(reload)}>Mark delivered</button></li>
          ))}
        </ul>
      )}
      <LongList rows={soonest} text={(f) => `${f.place} ${words(f.item)}`}>{(shown) => <div className="scroll">
        <table>
          <thead><tr><th>Place</th><th>Supply</th><th>Left</th><th>Used per day</th><th>Lasts</th></tr></thead>
          <tbody>
            {shown.map((f) => (
              <tr key={`${f.place}-${f.item}`}>
                <td>{f.place}</td><td>{words(f.item)}</td><td>{f.left} {f.unit}</td><td>{f.per_day}</td>
                <td className={f.hours_left !== null && f.hours_left < 24 ? 'danger' : ''}>{f.hours_left === null ? 'Not used now' : f.hours_left >= 72 ? `${Math.floor(f.hours_left / 24)} days` : duration(f.hours_left * 3600)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>}</LongList>
    </Panel>
  );
}
