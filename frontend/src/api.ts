import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import type { Session } from './types';

// sessionStorage keeps one login per browser tab, so four tabs can show four roles at once.
const KEY = 'aegis-session';
export const loadSession = (): Session | null => JSON.parse(sessionStorage.getItem(KEY) || 'null');
export const saveSession = (s: Session | null) =>
  s ? sessionStorage.setItem(KEY, JSON.stringify(s)) : sessionStorage.removeItem(KEY);

export class ApiError extends Error {
  constructor(message: string, readonly status: number) { super(message); }
}

export async function request<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      method,
      headers: { 'Content-Type': body instanceof Blob ? 'application/octet-stream' : 'application/json', Authorization: `Bearer ${loadSession()?.token ?? ''}` },
      body: body === undefined || body instanceof Blob ? body : JSON.stringify(body),
    });
  } catch {
    throw new ApiError('Cannot reach the server. Check that it is running.', 0);
  }
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = Array.isArray(data.detail) ? data.detail.map((d: { msg: string }) => d.msg).join('. ') : data.detail;
    if (res.status === 401 && loadSession()) window.dispatchEvent(new Event('signed-out'));
    throw new ApiError(detail || `Request failed (${res.status})`, res.status);
  }
  return data as T;
}

/** Save an answer of the server as a file. A plain link would not send the login token. */
export async function download(path: string, name: string): Promise<void> {
  const res = await fetch(`/api${path}`, { headers: { Authorization: `Bearer ${loadSession()?.token ?? ''}` } });
  if (!res.ok) throw new ApiError((await res.json().catch(() => ({}))).detail || `Download failed (${res.status})`, res.status);
  saveFile(await res.blob(), name);
}

export function saveFile(content: Blob, name: string): void {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(content);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 10000);
}

/** A number that grows each time the server says something changed. */
export const Live = createContext(0);

export function useLiveConnection(token: string | undefined) {
  const [tick, setTick] = useState(0);
  const [connected, setConnected] = useState(false);
  useEffect(() => {
    if (!token) return;
    let socket: WebSocket;
    let retry = 0;
    let soon = 0;
    let stopped = false;
    const bump = () => { clearTimeout(soon); soon = window.setTimeout(() => setTick((t) => t + 1), 150); };
    const open = () => {
      socket = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`);
      socket.onopen = () => socket.send(token);
      socket.onmessage = () => { setConnected(true); bump(); };
      socket.onclose = () => {
        if (stopped) return;
        setConnected(false);
        retry = window.setTimeout(open, 2000);
      };
    };
    open();
    const fallback = setInterval(bump, 20000); // still refresh if live updates are blocked
    return () => { stopped = true; clearTimeout(retry); clearTimeout(soon); clearInterval(fallback); socket.close(); };
  }, [token]);
  return { tick, connected };
}

/** Load a path now and again after every live update. Old data stays visible if a refresh fails. */
export function useData<T>(path: string): { data: T | undefined; error: string; reload: () => void } {
  const tick = useContext(Live);
  const [data, setData] = useState<T>();
  const [error, setError] = useState('');
  const latest = useRef(0);
  const reload = useCallback(() => {
    const mine = ++latest.current;
    request<T>(path).then(
      (d) => { if (mine === latest.current) { setData(d); setError(''); } },
      (e) => { if (mine === latest.current) setError(e.message); });
  }, [path]);
  useEffect(reload, [reload, tick]);
  return { data, error, reload };
}

/** Run a button action, showing its error and blocking double clicks. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const run = async (work: () => Promise<unknown>) => {
    setBusy(true);
    setError('');
    try { await work(); return true; } catch (e) { setError((e as Error).message); return false; } finally { setBusy(false); }
  };
  return { busy, error, run };
}
