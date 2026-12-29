import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { Recommendation } from '../types';
import RecommendationCard from './RecommendationCard';

const rec = (gaps: string[]): Recommendation => ({
  id: 9, sos_request_id: 7, disaster_id: null, status: 'PENDING', created_at: '', kind: 'SOS_RESPONSE',
  content: {
    priority: 'HIGH', score: 60, score_parts: {}, needs_boat: false, shortages: [], gaps, hospital: null, ambulance_from: null,
    hospital_route: null, shelter: null, shelter_people: 0, shelter_route: null, kit_from: null,
    team: { id: 1, name: 'Road Team 1', distance_km: 2 } } });
const send = vi.fn();
const button = (name: string) => screen.getByRole('button', { name }) as HTMLButtonElement;

beforeEach(() => {
  send.mockReset().mockResolvedValue({ ok: true, status: 200, json: async () => ({}) });
  vi.stubGlobal('fetch', send);
});
afterEach(cleanup);

it('sends an approval only when the official clicks', async () => {
  const done = vi.fn();
  render(<RecommendationCard rec={rec([])} onRoute={() => {}} onDone={done} />);
  expect(send).not.toHaveBeenCalled();
  fireEvent.click(button('Approve'));
  await waitFor(() => expect(done).toHaveBeenCalled());
  expect(send.mock.calls[0][0]).toBe('/api/recommendations/9/decision');
  expect(JSON.parse(send.mock.calls[0][1].body).approve).toBe(true);
});

it('needs a reason to reject and an accepted gap to approve', () => {
  render(<RecommendationCard rec={rec(['No ambulance available'])} onRoute={() => {}} onDone={() => {}} />);
  expect(button('Approve').disabled).toBe(true);
  expect(button('Reject').disabled).toBe(true);
  fireEvent.click(screen.getByRole('checkbox'));
  fireEvent.change(screen.getByRole('textbox'), { target: { value: 'Duplicate request' } });
  expect(button('Approve').disabled).toBe(false);
  expect(button('Reject').disabled).toBe(false);
});
