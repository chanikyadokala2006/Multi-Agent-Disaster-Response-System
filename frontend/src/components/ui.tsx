import type { ReactNode } from 'react';
import { words } from '../logic';

export function Panel({ title, icon, extra, children }: { title: string; icon?: ReactNode; extra?: ReactNode; children: ReactNode }) {
  return (
    <section className="glass-panel panel">
      <div className="panel-head">
        <h2>{icon}{title}</h2>
        {extra}
      </div>
      {children}
    </section>
  );
}

const TONES: Record<string, string> = {
  CRITICAL: 'critical', REJECTED: 'critical', DISPUTED: 'critical', FALSE: 'critical', IN_DANGER_ZONE: 'critical',
  ADVICE: 'plain', HIGH: 'high', UNDER_REVIEW: 'high', UNVERIFIED: 'high', DEPLOYED: 'high', RUNNING_SHORT: 'high',
  NEW: 'high', DISPATCHED: 'active', REQUEST_MADE: 'active', RESOLVED: 'active', CORROBORATED: 'active', VERIFIED: 'active', AVAILABLE: 'active',
};

export const Badge = ({ value }: { value: string }) => <span className={`badge badge-${TONES[value] ?? 'plain'}`}>{words(value)}</span>;

export const ErrorNote = ({ text }: { text: string }) => (text ? <p className="note note-error" role="alert">{text}</p> : null);

export const Empty = ({ children }: { children: ReactNode }) => <p className="empty">{children}</p>;

export function Pick<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: readonly T[]; onChange: (v: T) => void }) {
  return (
    <label>{label}
      <select value={value} onChange={(e) => onChange(e.target.value as T)}>
        {options.map((o) => <option key={o} value={o}>{words(o)}</option>)}
      </select>
    </label>
  );
}

export function NumberField({ label, value, onChange, min = 0, max, step = 1 }: { label: string; value: number; onChange: (v: number) => void; min?: number; max?: number; step?: number }) {
  return (
    <label>{label}
      <input type="number" required value={Number.isNaN(value) ? '' : value} min={min} max={max} step={step}
        onChange={(e) => onChange(e.target.valueAsNumber)} />
    </label>
  );
}
