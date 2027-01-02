import { Users } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { request, useAction, useData } from '../api';
import type { Official } from '../types';
import { ErrorNote, Panel } from './ui';

/** For the admin: who can decide on requests. */
export default function Officials() {
  const { data: rows = [], error, reload } = useData<Official[]>('/officials');
  const [added, setAdded] = useState('');
  const [removing, setRemoving] = useState<number>();
  const action = useAction();
  const add = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const body = Object.fromEntries(new FormData(form)) as { name: string; email: string };
    setAdded('');
    if (await action.run(() => request('/officials', 'POST', body))) {
      form.reset();
      setAdded(`${body.name} can now log in as ${body.email}. Tell them the first password yourself.`);
      reload();
    }
  };
  const remove = async (id: number) => {
    setAdded('');
    await action.run(() => request(`/officials/${id}`, 'DELETE'));
    setRemoving(undefined);
    reload();
  };
  return (
    <div className="split even">
      <Panel title="Officials" icon={<Users size={18} color="var(--accent-cyan)" />}>
        <p className="dim">Everyone here sees all requests and can decide on them. Opening a request marks it, so that two people do not work on the same one.</p>
        <ErrorNote text={error || action.error} />
        <ul className="list">
          {rows.map((o) => (
            <li key={o.id} className="row between">
              <span><strong>{o.name}</strong> <span className="dim">{o.email}{o.admin && ', admin'}</span></span>
              {!o.admin && (removing === o.id
                ? <span className="row"><button className="btn-danger" disabled={action.busy} onClick={() => remove(o.id)}>Remove {o.name}</button>
                  <button className="btn-secondary" onClick={() => setRemoving(undefined)}>Cancel</button></span>
                : <button className="btn-secondary small" onClick={() => setRemoving(o.id)}>Remove access</button>)}
            </li>
          ))}
        </ul>
      </Panel>
      <Panel title="Add an official">
        <form className="stack" onSubmit={add}>
          <label>Name<input name="name" required maxLength={100} autoComplete="off" /></label>
          <label>Email<input name="email" type="email" required maxLength={200} autoComplete="off" /></label>
          <label>First password (at least 8 characters)<input name="password" type="password" required minLength={8} maxLength={200} autoComplete="new-password" /></label>
          <button className="btn-primary" disabled={action.busy}>Add official</button>
        </form>
        {added && <p className="note note-ok" role="status">{added}</p>}
      </Panel>
    </div>
  );
}
