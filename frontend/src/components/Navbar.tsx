import { LogOut, Moon, Shield, Sun } from 'lucide-react';
import { useState } from 'react';
import { ROLE_TITLES } from '../logic';
import type { Session } from '../types';

function ThemeButton() {
  const [dark, setDark] = useState(document.documentElement.dataset.theme === 'dark');
  const name = dark ? 'Use light colours' : 'Use dark colours';
  const change = () => {
    const theme = dark ? 'light' : 'dark';
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem('theme', theme); } catch { /* private window: the choice lasts until the page closes */ }
    setDark(!dark);
  };
  return <button className="btn-secondary btn-icon" aria-label={name} title={name} onClick={change}>{dark ? <Sun size={17} /> : <Moon size={17} />}</button>;
}

export default function Navbar({ connected, session, onLogout }: { connected: boolean; session: Session; onLogout: () => void }) {
  return (
    <header className="navbar">
      <div className="brand">
        <div className="brand-mark"><Shield size={22} color="#fff" /></div>
        <div>
          <h1>Aegis Command</h1>
          <p>{ROLE_TITLES[session.role]} dashboard. Student prototype, not for real emergencies.</p>
        </div>
      </div>
      <div className="row">
        <span className="live"><span className={connected ? 'pulse-dot' : 'pulse-dot off'} />{connected ? 'Live' : 'Reconnecting'}</span>
        <span className="who">{session.name}</span>
        <ThemeButton />
        <button className="btn-secondary" aria-label="Log out" onClick={onLogout}><LogOut size={17} /><span className="btn-text">Log out</span></button>
      </div>
    </header>
  );
}
