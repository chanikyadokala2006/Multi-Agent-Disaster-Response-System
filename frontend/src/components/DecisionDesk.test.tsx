import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { Claim, Recommendation } from '../types';
import DecisionDesk from './DecisionDesk';

vi.mock('./SituationMap', () => ({ default: () => null }));

const rec = (sos: number, claim: Claim | null = null): Recommendation => ({
  id: sos * 10, sos_request_id: sos, disaster_id: null, status: 'PENDING', created_at: '', kind: 'SOS_RESPONSE', claim,
  content: { priority: 'HIGH', score: 60, score_parts: {}, needs_boat: false, shortages: [], gaps: [], hospital: null, ambulance_from: null,
    hospital_route: null, shelter: null, shelter_people: 0, shelter_route: null, kit_from: null, team: { id: sos, name: `Team ${sos}`, distance_km: 2 } } });
const ravis: Claim = { name: 'Ravi', mine: false, seconds_left: 90 };
const send = vi.fn();
const claims = () => send.mock.calls.filter(([url, o]) => o.method === 'POST' && url.endsWith('/claim')).map(([url]) => url);
const desk = (recs: Recommendation[]) => <DecisionDesk requests={[]} recs={recs} onDone={() => {}} />;
const open = () => screen.getByRole('article').querySelector('h3')!.textContent;

beforeEach(() => {
  send.mockReset().mockResolvedValue({ ok: true, status: 200, json: async () => undefined });
  vi.stubGlobal('fetch', send);
});
afterEach(cleanup);

it('opens the most urgent request that nobody handles, and marks it only after a click', async () => {
  render(desk([rec(1, ravis), rec(2), rec(3)]));
  expect(open()).toBe('SOS #2');
  expect(screen.getByText('Being handled by Ravi')).toBeTruthy();
  expect(claims()).toEqual([]);
  fireEvent.click(screen.getByRole('button', { name: /SOS #3/ }));
  await waitFor(() => expect(claims()).toEqual(['/api/recommendations/30/claim']));
  expect(open()).toBe('SOS #3');
});

it('takes the next free request after a decision', async () => {
  const view = render(desk([rec(1), rec(2, ravis), rec(3)]));
  fireEvent.click(screen.getByRole('button', { name: 'Approve' }));
  await waitFor(() => expect(send.mock.calls.some(([url]) => url.endsWith('/10/decision'))).toBe(true));
  await screen.findByRole('button', { name: 'Approve' });
  view.rerender(desk([rec(2, ravis), rec(3)]));
  await waitFor(() => expect(claims()).toEqual(['/api/recommendations/30/claim']));
});
