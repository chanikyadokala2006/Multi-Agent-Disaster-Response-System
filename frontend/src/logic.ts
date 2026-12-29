import type { Hospital, Plan, Recommendation, Redirect, Role, Shelter } from './types';

export const ROLE_TITLES: Record<Role, string> = {
  GOVERNMENT: 'Government', MEDICAL: 'Medical', CITIZEN: 'Citizen', NEWS: 'News',
};

export const words = (code: string) => {
  const text = code.replace(/_/g, ' ').toLowerCase();
  return text.charAt(0).toUpperCase() + text.slice(1);
};

export const time = (iso: string) =>
  new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });

export const people = (n: number) => (n === 1 ? '1 person' : `${n} people`);

export const freePlaces = (s: Shelter) => s.capacity - s.occupancy;

export const isShort = (h: Hospital) => h.available_beds < 3 || h.medical_kits < 5 || h.ambulances < 1;

/** The actions an approval would trigger, one plain sentence each. */
export function planSteps(plan: Plan): string[] {
  const steps: string[] = [];
  if (plan.team) steps.push(`Send ${plan.team.name}, ${plan.team.distance_km} km away${plan.needs_boat ? ', by boat' : ''}`);
  if (plan.ambulance_from) steps.push(`Send an ambulance from ${plan.ambulance_from.name}`);
  if (plan.hospital) steps.push(`Reserve ${plan.hospital.bed_field === 'icu_capacity' ? 'an ICU bed' : 'a bed'} at ${plan.hospital.name}`);
  if (plan.shelter && plan.shelter_route) {
    const wet = plan.shelter_route.flooded_km;
    steps.push(`Hold ${plan.shelter_people} place(s) at ${plan.shelter.name}, ${plan.shelter_route.distance_km} km by road`
      + (wet ? ` (${wet} km flooded)` : ''));
  }
  if (plan.kit_from) steps.push(`Send a supply kit from ${plan.kit_from.name}`);
  return steps;
}

/** What changes when a hospital or shelter in an approved plan has flooded. */
export function redirectSteps(r: Redirect): string[] {
  const steps: string[] = [];
  if (r.from_hospital) steps.push(`Tell them not to go to ${r.from_hospital.name}, which is now flooded`);
  if (r.hospital) steps.push(`Reserve ${r.hospital.bed_field === 'icu_capacity' ? 'an ICU bed' : 'a bed'} at ${r.hospital.name}`);
  if (r.from_shelter) steps.push(`Tell them not to go to ${r.from_shelter.name}, which is now flooded`);
  if (r.shelter) steps.push(`Hold ${r.shelter_people} place(s) at ${r.shelter.name}`);
  return steps;
}

export function recTitle(rec: Recommendation): string {
  if (rec.kind === 'REDIRECT') return `Change the approved plan for SOS #${rec.sos_request_id}`;
  if (rec.kind === 'SOS_RESPONSE') return `Response to SOS #${rec.sos_request_id}`;
  if (rec.kind === 'DISASTER_ASSESSMENT') return `Change severity to ${words(rec.content.severity)}`;
  return 'Move resources between hospitals';
}

/** Turn one agent's finding into short "label: value" lines an official can read. */
export function explain(finding: object): [string, string][] {
  const show = (v: unknown): string => {
    if (v === null || v === undefined) return 'none';
    if (typeof v === 'boolean') return v ? 'yes' : 'no';
    if (Array.isArray(v)) return v.map(show).join('; ');
    if (typeof v !== 'object') return String(v);
    const o = v as Record<string, unknown>;
    if ('distance_km' in o && 'flooded_km' in o) return `${o.distance_km} km, ${o.flooded_km} km of it flooded`;
    if ('name' in o) return String(o.name);
    if ('item' in o) return `${o.amount} ${words(String(o.item)).toLowerCase()} from ${o.from} to ${o.to}`;
    return Object.entries(o).map(([k, n]) => `${k} +${n}`).join(', ');
  };
  return Object.entries(finding)
    .filter(([, v]) => !(Array.isArray(v) && v.length === 0))
    .map(([k, v]) => [words(k), show(v)]);
}
