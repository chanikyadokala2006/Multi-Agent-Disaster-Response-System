import { describe, expect, it } from 'vitest';
import { isShort, planSteps, recTitle, words } from './logic';
import type { Plan, Recommendation } from './types';

const plan: Plan = {
  priority: 'CRITICAL', score: 95, score_parts: {}, needs_boat: true, shortages: [], gaps: [],
  team: { id: 1, name: 'Boat Team 1', distance_km: 1.2 }, hospital: { id: 1, name: 'Riverside', bed_field: 'icu_capacity' },
  ambulance_from: { id: 2, name: 'Eastgate' }, hospital_route: null, shelter: { id: 1, name: 'Town Hall' }, shelter_people: 2,
  shelter_route: { path: [], distance_km: 3.1, flooded_km: 1.4 }, kit_from: null,
};

describe('planSteps', () => {
  it('lists every action an approval triggers, including flooded road', () => {
    expect(planSteps(plan)).toEqual([
      'Send Boat Team 1, 1.2 km away, by boat', 'Send an ambulance from Eastgate', 'Reserve an ICU bed at Riverside',
      'Hold 2 place(s) at Town Hall, 3.1 km by road (1.4 km flooded)']);
  });
  it('leaves out what the plan does not have', () => {
    expect(planSteps({ ...plan, team: null, hospital: null, ambulance_from: null, shelter: null })).toEqual([]);
  });
});

it('names each kind of recommendation', () => {
  const rec = { id: 1, sos_request_id: 7, disaster_id: null, status: 'PENDING', created_at: '', kind: 'SOS_RESPONSE', content: plan };
  expect(recTitle(rec as Recommendation)).toBe('Response to SOS #7');
});

it('flags hospitals that are running short', () => {
  const h = { id: 1, name: '', lat: 0, lon: 0, available_beds: 9, icu_capacity: 0, ambulances: 1, medical_kits: 9 };
  expect(isShort(h)).toBe(false);
  expect(isShort({ ...h, medical_kits: 4 })).toBe(true);
});

it('turns codes into words', () => expect(words('UNDER_REVIEW')).toBe('Under review'));
