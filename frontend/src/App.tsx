import { useEffect, useState } from 'react';
import { Live, loadSession, request, saveSession, useLiveConnection } from './api';
import Alerts from './components/Alerts';
import Login from './components/Login';
import Navbar from './components/Navbar';
import NewsList from './components/NewsList';
import Citizen from './pages/Citizen';
import Government from './pages/Government';
import Medical from './pages/Medical';
import type { Role, Session } from './types';

const PAGES: Record<Role, () => JSX.Element> = {
  GOVERNMENT: Government,
  MEDICAL: Medical,
  CITIZEN: Citizen,
  NEWS: () => <div className="split even"><NewsList /><Alerts /></div>,
};

export default function App() {
  const [session, setSession] = useState<Session | null>(loadSession);
  const { tick, connected } = useLiveConnection(session?.token);
  const change = (s: Session | null) => { saveSession(s); setSession(s); };

  useEffect(() => {
    const out = () => change(null);
    window.addEventListener('signed-out', out);
    return () => window.removeEventListener('signed-out', out);
  }, []);

  if (!session) return <Login onLogin={change} />;
  const Page = PAGES[session.role];
  return (
    <Live.Provider value={tick}>
      <Navbar connected={connected} session={session} onLogout={() => { request('/auth/logout', 'POST').catch(() => {}); change(null); }} />
      <main className="page"><Page /></main>
    </Live.Provider>
  );
}
