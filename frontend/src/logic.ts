import type { AiStatus, Claim, Hospital, ImportKind, Plan, Point, Recommendation, Redirect, Role, Shelter, Situation, Sos } from './types';

export const ROLE_TITLES: Record<Role, string> = {
  GOVERNMENT: 'Government', MEDICAL: 'Medical', CITIZEN: 'Citizen', NEWS: 'News',
};

export const words = (code: string) => {
  if (code === 'SMS') return code;
  const text = code.replace(/_/g, ' ').toLowerCase();
  return text.charAt(0).toUpperCase() + text.slice(1);
};

/** Details that were saved as data, such as {"kind": "SOS_RESPONSE", "disaster_id": null}, as plain text. Empty values are left out. */
export function readable(details: string): string {
  let data: unknown;
  try { data = JSON.parse(details); } catch { return details; }
  if (typeof data !== 'object' || data === null || Array.isArray(data)) return details;
  const text = (v: unknown): string => (Array.isArray(v) ? v.map(text).join(', ') : typeof v === 'object' && v ? JSON.stringify(v) : /^[A-Z]+(_[A-Z]+)*$/.test(String(v)) ? words(String(v)).replace(/\bsos\b/gi, 'SOS') : String(v));
  return Object.entries(data).filter(([, v]) => v !== null && v !== '' && !(Array.isArray(v) && v.length === 0))
    .map(([k, v]) => `${words(k).replace(/\b(id|sos)\b/gi, (w) => w.toUpperCase())}: ${text(v)}`).join('. ');
}

/** The time, with the day in front when it was not today. */
export const time = (iso: string) => {
  const at = new Date(iso);
  const clock = at.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  return at.toDateString() === new Date().toDateString() ? clock : `${at.toLocaleDateString([], { day: 'numeric', month: 'short' })} ${clock}`;
};

export const OUTSIDE = 'This place is outside the area that this prototype covers, which is part of Visakhapatnam. Choose a place inside the dashed line on the map.';
export const inArea = ([lat, lon]: Point, area?: Situation['area']) =>
  !area || (lat >= area[0] && lat <= area[2] && lon >= area[1] && lon <= area[3]);

/** The size of a disaster in the measure that fits its type. */
export function disasterSize(d: { type: string; water_level_m: number; magnitude: number; radius_km: number; area_known?: boolean }): string {
  if (d.area_known === false) return 'danger area not marked yet';
  const strength = d.type === 'EARTHQUAKE' ? `magnitude ${d.magnitude}, ` : d.type === 'WILDFIRE' ? '' : `water ${d.water_level_m} m, `;
  return `${strength}${d.radius_km} km around the centre`;
}

export const people = (n: number) => (n === 1 ? '1 person' : `${n} people`);

export const freePlaces = (s: Shelter) => s.capacity - s.occupancy;

export const isShort = (h: Hospital) => h.available_beds < 3 || h.medical_kits < 5 || h.ambulances < 1;

/** The actions an approval would trigger, one plain sentence each. */
export function planSteps(plan: Plan): string[] {
  const steps: string[] = [];
  if (plan.team) steps.push(`Send ${plan.team.name}, ${plan.team.distance_km} km away${plan.needs_boat ? ', by boat' : plan.team.has_boat ? ', by road without its boat' : ''}`);
  if (plan.ambulance_from) steps.push(`Send an ambulance from ${plan.ambulance_from.name}`);
  if (plan.hospital) steps.push(`Reserve ${plan.hospital.bed_field === 'icu_capacity' ? 'an ICU bed' : 'a bed'} at ${plan.hospital.name}`);
  if (plan.shelter && plan.shelter_route) {
    const wet = plan.shelter_route.flooded_km;
    steps.push(`Hold ${plan.shelter_people} ${plan.shelter_people === 1 ? 'place' : 'places'} at ${plan.shelter.name}, ${plan.shelter_route.distance_km} km by road`
      + (plan.shelter_route.closed ? ' (road closed)' : wet ? ` (${wet} km in the danger zone)` : ''));
  }
  if (plan.kit_from) steps.push(`Send a supply kit from ${plan.kit_from.name}`);
  return steps;
}

/** What changes when a place in an approved plan is no longer safe, or its road is closed. */
export function redirectSteps(r: Redirect): string[] {
  const steps: string[] = [];
  const same = { hospital: r.hospital?.id === r.from_hospital?.id, shelter: r.shelter?.id === r.from_shelter?.id };
  const warn = (place: 'hospital' | 'shelter', name: string) => steps.push(!r.road_closed?.[place] ? `Tell them not to go to ${name}, which is now in the danger zone`
    : same[place] ? `Send them a new route to ${name}, because a road on the way is closed` : `Tell them that the road to ${name} is closed`);
  if (r.from_hospital) warn('hospital', r.from_hospital.name);
  if (r.hospital && !same.hospital) steps.push(`Reserve ${r.hospital.bed_field === 'icu_capacity' ? 'an ICU bed' : 'a bed'} at ${r.hospital.name}`);
  if (r.from_shelter) warn('shelter', r.from_shelter.name);
  if (r.shelter && !same.shelter) steps.push(`Hold ${r.shelter_people} ${r.shelter_people === 1 ? 'place' : 'places'} at ${r.shelter.name}`);
  return steps;
}

/** The same decision keeps its key when the agents replace the plan, so the official does not lose their place. */
export const recKey = (rec: Recommendation) => `${rec.kind}-${rec.sos_request_id ?? rec.disaster_id ?? 'all'}`;

/** The claim as it stands `passed` seconds after the server sent it, or nothing when its time is over. */
export function claimNow(rec: Recommendation | undefined, passed: number): Claim | undefined {
  const left = rec?.claim ? rec.claim.seconds_left - Math.max(0, passed) : 0;
  return left > 0 ? { ...rec!.claim!, seconds_left: left } : undefined;
}

/** What to open: the official's own choice, else what they already handle, else the most urgent one that nobody handles. */
export function toOpen(list: Recommendation[], chosen: string, claimOf: (r: Recommendation) => Claim | undefined): Recommendation | undefined {
  return list.find((r) => recKey(r) === chosen) ?? list.find((r) => claimOf(r)?.mine) ?? list.find((r) => !claimOf(r)) ?? list[0];
}

export function recTitle(rec: Recommendation, sos?: Sos): string {
  if (rec.kind === 'REDIRECT') return `SOS #${rec.sos_request_id}: new route or place needed`;
  if (rec.kind === 'SOS_RESPONSE') return `SOS #${rec.sos_request_id}${sos ? `: ${words(sos.emergency_type).toLowerCase()}, ${people(sos.people)}` : ''}`;
  if (rec.kind === 'DISASTER_ASSESSMENT') return `Change severity to ${words(rec.content.severity).toLowerCase()}`;
  if (rec.kind === 'RESTOCK') return 'Order supplies before they run out';
  return 'Move resources between hospitals';
}

/** Everything an approval would trigger, one plain sentence each. */
export function recSteps(rec: Recommendation): string[] {
  switch (rec.kind) {
    case 'SOS_RESPONSE': return planSteps(rec.content);
    case 'REDIRECT': return redirectSteps(rec.content);
    case 'REALLOCATION': return rec.content.transfers.map((t) => `Move ${t.amount} ${words(t.item).toLowerCase()} from ${t.from} to ${t.to}`);
    case 'RESTOCK': return rec.content.orders.map((o) => `Order ${o.amount} ${o.unit === o.item ? '' : `${o.unit} of `}${o.item} for ${o.place}, which has about ${duration(o.hours_left * 3600)} left`);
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
  if (minutes < 60) return `${minutes} min`;
  return minutes % 60 ? `${Math.floor(minutes / 60)} h ${minutes % 60} min` : `${minutes / 60} h`;
}

/** ["Hilltop Hospital: beds 0", "Hilltop Hospital: ICU 1"] becomes one entry per hospital. */
function shortages(items: string[]): string {
  const byPlace = new Map<string, string[]>();
  for (const item of items) {
    const [place, what] = item.split(': ');
    byPlace.set(place, [...(byPlace.get(place) ?? []), what]);
  }
  return byPlace.size ? `Low stock. ${[...byPlace].map(([place, what]) => `${place}: ${what.join(', ')}`).join('. ')}.` : 'No shortages.';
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
      return `${f.level ? `${words(f.level)} urgency, ${f.score} points of 100` : `Urgency ${f.score} of 100`}. ${f.team ? `${f.team.name} is the best free ${f.needs_boat ? 'boat team' : 'team'}, ${f.team.distance_km} km away.` : `No ${f.needs_boat ? 'boat' : 'team'} is free.`}`;
    case 'MedicalAgent':
      if (!f.required) return 'No hospital in this plan.';
      return f.hospital ? `${f.hospital.name} is the best safe hospital with a bed, ${f.route.distance_km} km by road.` : 'No safe hospital has a bed.';
    case 'EvacuationAgent':
      if (!f.required) return 'No shelter in this plan.';
      return f.shelter ? `${f.shelter.name} has room for ${people(f.people)}, ${f.route.distance_km} km by road, ${f.route.flooded_km} km of it in the danger zone.` : `No safe shelter has room for ${people(f.people)}.`;
    case 'ResourceAgent':
      return f.shortages ? shortages(f.shortages) : `Checked ${f.forecast.length} stocks and how fast they are used.`;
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
    if ('distance_km' in o && 'flooded_km' in o) return `${o.distance_km} km, ${o.flooded_km} km of it in the danger zone${o.closed ? ', road closed' : ''}`;
    if ('hours_left' in o) return `${o.item} at ${o.place}: ${o.left ?? o.amount} ${o.unit}, ${o.hours_left === null ? 'not used now' : `${o.hours_left} hours`}`;
    if ('name' in o) return String(o.name);
    if ('item' in o) return `${o.amount} ${words(String(o.item)).toLowerCase()} from ${o.from} to ${o.to}`;
    return Object.entries(o).map(([k, n]) => `${k} +${n}`).join(', ');
  };
  return Object.entries(finding)
    .filter(([, v]) => !(Array.isArray(v) && v.length === 0))
    .map(([k, v]) => [words(k), show(v)]);
}

interface Name { one: string; more: string }
export const KINDS: Record<ImportKind, Name & { title: string }> = {
  hospitals: { title: 'Hospitals', one: 'hospital', more: 'hospitals' },
  shelters: { title: 'Shelters', one: 'shelter', more: 'shelters' },
  teams: { title: 'Rescue teams', one: 'rescue team', more: 'rescue teams' },
  requests: { title: 'SOS requests', one: 'SOS request', more: 'SOS requests' },
  messages: { title: 'Public messages', one: 'message', more: 'messages' },
  news: { title: 'News reports', one: 'news report', more: 'news reports' },
  disasters: { title: 'Disasters', one: 'disaster', more: 'disasters' },
  closures: { title: 'Closed roads', one: 'closed road', more: 'closed roads' },
};
export const count = (n: number, name: Name) => `${n} ${n === 1 ? name.one : name.more}`;

/** The button names exactly what will happen. */
export const importButton = (kind: ImportKind, rows: number, removed: number) =>
  (removed ? `Remove ${removed} and save ${count(rows, KINDS[kind])}` : `Save ${count(rows, KINDS[kind])}`);

/** The rows with every searched word in their text. */
export const matching = <T,>(rows: T[], text: (row: T) => string, search: string): T[] => {
  const wanted = search.toLowerCase().split(/\s+/).filter(Boolean);
  return wanted.length ? rows.filter((r) => { const t = text(r).toLowerCase(); return wanted.every((w) => t.includes(w)); }) : rows;
};
