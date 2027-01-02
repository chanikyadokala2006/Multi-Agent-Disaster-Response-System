import { describe, expect, it } from 'vitest';
import { agentSays, aiState, disasterSize, duration, explain, importButton, isShort, matching, planSteps, recKey, recSteps, recTitle, readable, redirectSteps, rivals, words } from './logic';
import type { Plan, Recommendation } from './types';

const plan: Plan = {
  priority: 'CRITICAL', score: 95, score_parts: {}, needs_boat: true, shortages: [], gaps: [],
  team: { id: 1, name: 'Boat Team 1', distance_km: 1.2 }, hospital: { id: 1, name: 'Riverside', bed_field: 'icu_capacity' },
  ambulance_from: { id: 2, name: 'Eastgate' }, hospital_route: null, shelter: { id: 1, name: 'Town Hall' }, shelter_people: 2,
  shelter_route: { path: [], distance_km: 3.1, flooded_km: 1.4 }, kit_from: null,
};

describe('readable', () => {
  it('writes saved details as plain text without empty values', () => {
    expect(readable('{"sos_request_id": 7, "kind": "SOS_RESPONSE", "disaster_id": null, "replaces": [], "agents": ["RescueAgent", "MedicalAgent"]}'))
      .toBe('SOS request ID: 7. Kind: SOS response. Agents: RescueAgent, MedicalAgent');
  });
  it('leaves ordinary text and broken data as they are', () => {
    expect(readable('The danger zone grows: 2.6 m of water')).toBe('The danger zone grows: 2.6 m of water');
    expect(readable('{"cut off')).toBe('{"cut off');
    expect(readable('42')).toBe('42');
  });
});

describe('planSteps', () => {
  it('lists every action an approval triggers, including flooded road', () => {
    expect(planSteps(plan)).toEqual([
      'Send Boat Team 1, 1.2 km away, by boat', 'Send an ambulance from Eastgate', 'Reserve an ICU bed at Riverside',
      'Hold 2 places at Town Hall, 3.1 km by road (1.4 km in the danger zone)']);
  });
  it('leaves out what the plan does not have', () => {
    expect(planSteps({ ...plan, team: null, hospital: null, ambulance_from: null, shelter: null })).toEqual([]);
  });
});

it('names each kind of recommendation', () => {
  const rec = { id: 1, sos_request_id: 7, disaster_id: null, status: 'PENDING', created_at: '', kind: 'SOS_RESPONSE', content: plan };
  expect(recTitle(rec as Recommendation)).toBe('SOS #7');
});

it('flags hospitals that are running short', () => {
  const h = { id: 1, name: '', lat: 0, lon: 0, available_beds: 9, icu_capacity: 0, ambulances: 1, medical_kits: 9, flooded: false, kits_per_day: 2, fuel_per_day: 1, counted_at: null };
  expect(isShort(h)).toBe(false);
  expect(isShort({ ...h, medical_kits: 4 })).toBe(true);
});

it('turns codes into words', () => expect(words('UNDER_REVIEW')).toBe('Under review'));

it('explains an agent finding in plain lines', () => {
  expect(explain({ score: 95, score_parts: { 'severity CRITICAL': 70, 'type MEDICAL': 15 }, needs_boat: true, team: null, gaps: [],
    route: { path: [], distance_km: 3, flooded_km: 1 } })).toEqual([
    ['Score', '95'], ['Score parts', 'severity CRITICAL +70, type MEDICAL +15'], ['Needs boat', 'yes'], ['Team', 'none'],
    ['Route', '3 km, 1 km of it in the danger zone']]);
});

it('describes a redirect, including when no new place exists', () => {
  const base = { score: 101, gaps: [], shelter_people: 2, hospital_route: null, shelter_route: null, from_hospital: null, hospital: null };
  const from_shelter = { id: 1, name: 'Riverbank School' };
  expect(redirectSteps({ ...base, from_shelter, shelter: { id: 3, name: 'College Campus' } })).toEqual([
    'Tell them not to go to Riverbank School, which is now in the danger zone', 'Hold 2 places at College Campus']);
  expect(redirectSteps({ ...base, from_shelter, shelter: null })).toHaveLength(1);
});

describe('decision list', () => {
  const rec = (id: number, sos: number, team: number | null) => ({ id, sos_request_id: sos, disaster_id: null, status: 'PENDING', created_at: '',
    kind: 'SOS_RESPONSE', content: { ...plan, team: team && { id: team, name: '', distance_km: 1 } } }) as Recommendation;
  it('keeps the same key when a plan is replaced', () => expect(recKey(rec(1, 7, 1))).toBe(recKey(rec(20, 7, 2))));
  it('warns which other requests want the same team', () => {
    const all = [rec(1, 7, 1), rec(2, 8, 1), rec(3, 9, 2), rec(4, 10, null)];
    expect(rivals(all[0], all)).toEqual([8]);
    expect(rivals(all[3], all)).toEqual([]);
  });
});

it('says what each agent found, including failures and gaps', () => {
  expect(agentSays('RescueAgent', { score: 90, needs_boat: true, team: null })).toBe('Urgency 90 of 100. No boat is free.');
  expect(agentSays('MedicalAgent', { required: false })).toBe('No hospital in this plan.');
  expect(agentSays('ResourceAgent', { shortages: ['A: beds 0', 'A: ICU 1', 'B: beds 2'] })).toBe('Low stock. A: beds 0, ICU 1. B: beds 2.');
  expect(agentSays('MedicalAgent', { failed: true })).toContain('by hand');
});

it('writes short durations', () => expect([5, 90, 3900].map(duration)).toEqual(['5 s', '2 min', '1 h 5 min']));

it('says where a plan without AI reasons comes from', () => {
  const ai = { enabled: true, service: 'Groq', state: 'idle' as const, message: '', sos_id: 4, finished_with: [5] };
  expect(aiState({ ...ai, enabled: false }, 4)).toContain('No AI key');
  expect(aiState(ai, 4)).toContain('checking this plan now');
  expect(aiState(ai, 5)).toContain('all their tries');
  expect(aiState({ ...ai, state: 'error', message: 'Free limit.' }, 6)).toContain('Free limit.');
});

it('says why someone is sent another way', () => {
  const base = { score: 101, gaps: [], shelter_people: 2, hospital_route: null, shelter_route: null, from_hospital: null, hospital: null };
  const town = { id: 2, name: 'Town Hall' }, road_closed = { hospital: false, shelter: true };
  expect(redirectSteps({ ...base, from_shelter: town, shelter: town, road_closed })).toEqual(['Send them a new route to Town Hall, because a road on the way is closed']);
  expect(redirectSteps({ ...base, from_shelter: town, shelter: { id: 3, name: 'College Campus' }, road_closed })[0]).toBe('Tell them that the road to Town Hall is closed');
});

it('describes a disaster in the measure that fits it', () => {
  const d = { water_level_m: 2, magnitude: 6, radius_km: 1.5 };
  expect(['FLOOD', 'EARTHQUAKE', 'WILDFIRE'].map((type) => disasterSize({ ...d, type }))).toEqual([
    'water 2 m, 1.5 km around the centre', 'magnitude 6, 1.5 km around the centre', '1.5 km around the centre']);
});

it('lists a restock order with the time that is left', () => {
  const rec = { id: 1, sos_request_id: null, disaster_id: null, status: 'PENDING', created_at: '', kind: 'RESTOCK',
    content: { gaps: [], orders: [{ place: 'Town Hall', item: 'water', unit: 'litres', amount: 700, hours_left: 5 }] } };
  expect(recSteps(rec as Recommendation)).toEqual(['Order 700 litres of water for Town Hall, which has about 5 h left']);
});

describe('data from files', () => {
  it('names what the button does', () => {
    expect(importButton('hospitals', 1, 0)).toBe('Save 1 hospital');
    expect(importButton('teams', 20, 5)).toBe('Remove 5 and save 20 rescue teams');
  });
  it('finds rows by every word', () => {
    const rows = ['North Hospital', 'South Hospital', 'Town Hall'];
    expect(matching(rows, (r) => r, ' hosp south')).toEqual(['South Hospital']);
    expect(matching(rows, (r) => r, ' ')).toBe(rows);
  });
});
