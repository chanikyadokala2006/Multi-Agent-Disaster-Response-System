import { ClipboardList } from 'lucide-react';
import { useData } from '../api';
import { people, words } from '../logic';
import type { FieldOrder } from '../types';
import { Badge, Empty, ErrorNote, Panel } from './ui';

/** What teams, hospitals and shelters must do now. Only approved plans appear here. */
export default function FieldOrders() {
  const { data, error } = useData<FieldOrder[]>('/field-orders');
  return (
    <Panel title="Approved orders in progress" icon={<ClipboardList size={18} color="var(--accent-emerald)" />}>
      <ErrorNote text={error} />
      {data?.length === 0 && <Empty>No orders now. They appear here when an official approves a plan.</Empty>}
      <ul className="list">
        {data?.map((o) => (
          <li key={o.sos_request_id}>
            <div className="row between"><strong>SOS #{o.sos_request_id}: {words(o.emergency_type)}, {people(o.people)}</strong><Badge value={o.severity} /></div>
            {o.note && <p>{o.note}</p>}
            <ul className="steps">
              {o.team && <li>{o.team}: go to {o.lat.toFixed(4)}, {o.lon.toFixed(4)}{o.needs_boat && ', boat needed'}</li>}
              {o.ambulance_from && <li>{o.ambulance_from}: send an ambulance</li>}
              {o.hospital && <li>{o.hospital.name}: expect a patient, {o.hospital.icu ? 'ICU bed' : 'bed'} reserved</li>}
              {o.shelter && <li>{o.shelter}: expect {people(o.shelter_people)}</li>}
              {o.kit_from && <li>{o.kit_from}: send a supply kit</li>}
            </ul>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
