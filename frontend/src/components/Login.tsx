import { Shield } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { request, useAction } from '../api';
import type { Session } from '../types';
import { ErrorNote } from './ui';

export default function Login({ onLogin }: { onLogin: (s: Session) => void }) {
  const [creating, setCreating] = useState(false);
  const { busy, error, run } = useAction();
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const body = Object.fromEntries(new FormData(e.currentTarget));
    run(async () => onLogin(await request<Session>(creating ? '/auth/register' : '/auth/login', 'POST', body)));
  };
  return (
    <main className="login">
      <section className="login-side">
        <div>
          <h1><span>Agents prepare the plan.</span> <span>An official decides.</span></h1>
          <p>Rescue, medical, evacuation and supply agents work out a response to every call for help in Visakhapatnam. Nothing is sent until a person approves it.</p>
          <p className="credit">Street map © OpenStreetMap contributors</p>
        </div>
      </section>
      <form onSubmit={submit}>
        <div className="brand">
          <div className="brand-mark"><Shield size={22} color="#fff" /></div>
          <div><h2>Aegis Command</h2><p>Student prototype, not for real emergencies.</p></div>
        </div>
        {creating && <label>Name<input name="name" required maxLength={100} autoComplete="name" /></label>}
        <label>Email<input name="email" type="email" required autoComplete="username" /></label>
        <label>Password
          <input name="password" type="password" required minLength={creating ? 8 : 1} autoComplete={creating ? 'new-password' : 'current-password'} />
        </label>
        <ErrorNote text={error} />
        <button className="btn-primary" disabled={busy}>{creating ? 'Create citizen account' : 'Log in'}</button>
        <button type="button" className="btn-secondary" onClick={() => setCreating(!creating)}>
          {creating ? 'I already have an account' : 'Create a citizen account'}
        </button>
      </form>
    </main>
  );
}
