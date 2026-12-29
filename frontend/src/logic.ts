import type { AiStatus, Hospital, Plan, Recommendation, Redirect, Role, Shelter, Sos } from './types';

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
    steps.push(`Hold ${plan.shelter_people} ${plan.shelter_people === 1 ? 'place' : 'places'} at ${plan.shelter.name}, ${plan.shelter_route.distance_km} km by road`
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
  if (r.shelter) steps.push(`Hold ${r.shelter_people} ${r.shelter_people === 1 ? 'place' : 'places'} at ${r.shelter.name}`);
  return steps;
}

/** The same decision keeps its key when the agents replace the plan, so the official does not lose their place. */
export const recKey = (rec: Recommendation) => `${rec.kind}-${rec.sos_request_id ?? rec.disaster_id ?? 'all'}`;

export function recTitle(rec: Recommendation, sos?: Sos): string {
  if (rec.kind === 'REDIRECT') return `SOS #${rec.sos_request_id}: new destination needed`;
  if (rec.kind === 'SOS_RESPONSE') return `SOS #${rec.sos_request_id}${sos ? `: ${words(sos.emergency_type).toLowerCase()}, ${people(sos.people)}` : ''}`;
  if (rec.kind === 'DISASTER_ASSESSMENT') return `Change severity to ${words(rec.content.severity).toLowerCase()}`;
  return 'Move resources between hospitals';
}

/** Everything an approval would trigger, one plain sentence each. */
export function recSteps(rec: Recommendation): string[] {
  switch (rec.kind) {
    case 'SOS_RESPONSE': return planSteps(rec.content);
    case 'REDIRECT': return redirectSteps(rec.content);
    case 'REALLOCATION': return rec.content.transfers.map((t) => `Move ${t.amount} ${words(t.item).toLowerCase()} from ${t.from} to ${t.to}`);
    default: return [
      `Change severity from ${words(rec.content.current_severity).toLowerCase()} to ${words(rec.content.severity).toLowerCase()} and send a public alert`,
      ...(rec.content.flooded_facilities.length ? [`Warn people away from ${rec.content.flooded_facilities.join(', ')}`] : [])];
  }
}

export const recLevel = (rec: Recommendation): string =>
  rec.kind === 'SOS_RESPONSE' ? rec.content.priority : rec.kind === 'REDIRECT' ? 'CRITICAL' : 'ADVICE';

/** Other waiting requests that would lose their team if this one is approved. */
export function rivals(rec: Recommendation, all: Recommendation[]): number[] {
  if (rec.kind !== 'SOS_RESPONSE' || !rec.content.team) return [];
  const team = rec.content.team.id;
  return all.flatMap((r) => (r.kind === 'SOS_RESPONSE' && r.id !== rec.id && r.content.team?.id === team ? [r.sos_request_id!] : []));
}

export function duration(seconds: number): string {
  if (seconds < 60) return `${Math.max(0, Math.round(seconds))} s`;
  const minutes = Math.round(seconds / 60);
  return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

/** ["Hilltop Hospital: beds 0", "Hilltop Hospital: ICU 1"] becomes one entry per hospital. */
function shortages(items: string[]): string {
  const byPlace = new Map<string, string[]>();
  for (const item of items) {
    const [place, what] = item.split(': ');
    byPlace.set(place, [...(byPlace.get(place) ?? []), what]);
  }
  return byPlace.size ? `Running short. ${[...byPlace].map(([place, what]) => `${place}: ${what.join(', ')}`).join('. ')}.` : 'No shortages.';
}

/** Where a plan without AI reasons comes from, and whether AI reasons are on the way. */
export function aiState(ai: AiStatus, sosId: number): string {
  if (!ai.enabled) return 'This plan comes from fixed rules. No AI key is set.';
  if (ai.finished_with.includes(sosId)) return 'This plan comes from the rules. The AI agents have used all their tries for this request.';
  if (ai.state === 'error') return `This plan comes from the rules. ${ai.message}`;
  return ai.sos_id === sosId ? 'The AI agents are checking this plan now. You can already use the rules\' plan below.'
    : 'Waiting for the AI agents. You can already use the rules\' plan below.';
}

type Finding = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

/** One sentence for each agent, so the reasons can be read without opening anything. */
export function agentSays(agent: string, f: Finding): string {
  if (f.failed) return 'Could not answer. Check this part by hand.';
  switch (agent) {
    case 'RescueAgent':
      return `Urgency ${f.score} of 100. ${f.team ? `${f.team.name} is the nearest free ${f.needs_boat ? 'boat' : 'team'}, ${f.team.distance_km} km away.` : `No ${f.needs_boat ? 'boat' : 'team'} is free.`}`;
    case 'MedicalAgent':
      if (!f.required) return 'No hospital care needed.';
      return f.hospital ? `${f.hospital.name} is the best dry hospital with a bed, ${f.route.distance_km} km by road.` : 'No dry hospital has a bed.';
    case 'EvacuationAgent':
      if (!f.required) return 'No shelter needed.';
      return f.shelter ? `${f.shelter.name} has room for ${people(f.people)}, ${f.route.distance_km} km by road, ${f.route.flooded_km} km of it flooded.` : `No dry shelter has room for ${people(f.people)}.`;
    case 'ResourceAgent':
      return shortages(f.shortages);
    case 'AssessmentAgent':
      return `Scores the disaster ${f.score} of 100, which means ${words(f.severity).toLowerCase()} severity.`;
    default: return '';
  }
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
