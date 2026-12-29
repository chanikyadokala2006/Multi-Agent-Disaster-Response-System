import type { Hospital, Plan, Recommendation, Role, Shelter } from './types';

export const ROLE_TITLES: Record<Role, string> = {
  GOVERNMENT: 'Government', MEDICAL: 'Medical', CITIZEN: 'Citizen', NEWS: 'News',
};

export const words = (code: string) => {
  const text = code.replace(/_/g, ' ').toLowerCase();
  return text.charAt(0).toUpperCase() + text.slice(1);
};

export const time = (iso: string) =>
  new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });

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

export function recTitle(rec: Recommendation): string {
  if (rec.kind === 'SOS_RESPONSE') return `Response to SOS #${rec.sos_request_id}`;
  if (rec.kind === 'DISASTER_ASSESSMENT') return `Change severity to ${words(rec.content.severity)}`;
  return 'Move resources between hospitals';
}
