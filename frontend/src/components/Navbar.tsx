import { LogOut, Shield } from 'lucide-react';
import { ROLE_TITLES } from '../logic';
import type { Session } from '../types';

export default function Navbar({ connected, session, onLogout }: { connected: boolean; session: Session; onLogout: () => void }) {
  return (
    <header className="glass-panel navbar">
      <div className="brand">
        <div className="brand-mark"><Shield size={24} color="#fff" /></div>
        <div>
          <h1>AEGIS COMMAND</h1>
          <p>{ROLE_TITLES[session.role]} dashboard. Student prototype, not for real emergencies.</p>
        </div>
      </div>
      <div className="row">
        <span className="live">
          <span className="pulse-dot" style={{ backgroundColor: connected ? 'var(--accent-emerald)' : 'var(--accent-red)' }} />
          {connected ? 'Live' : 'Reconnecting'}
        </span>
        <span>{session.name}</span>
        <button className="btn-secondary" onClick={onLogout}><LogOut size={16} /> Log out</button>
      </div>
    </header>
  );
}
