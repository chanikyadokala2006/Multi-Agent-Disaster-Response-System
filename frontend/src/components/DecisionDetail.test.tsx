import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { Recommendation } from '../types';
import DecisionDetail from './DecisionDetail';

const rec = (gaps: string[], id = 9): Recommendation => ({
  id, sos_request_id: 7, disaster_id: null, status: 'PENDING', created_at: '', kind: 'SOS_RESPONSE',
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
  render(<DecisionDetail rec={rec([])} all={[]} onDone={done} />);
  const posts = () => send.mock.calls.filter(([, options]) => options.method === 'POST');
  expect(posts()).toHaveLength(0);
  fireEvent.click(button('Approve'));
  await waitFor(() => expect(done).toHaveBeenCalled());
  expect(posts()[0][0]).toBe('/api/recommendations/9/decision');
  expect(JSON.parse(posts()[0][1].body).approve).toBe(true);
});

it('needs a reason to reject and an accepted gap to approve', () => {
  render(<DecisionDetail rec={rec(['No ambulance available'])} all={[]} onDone={() => {}} />);
  expect(button('Approve').disabled).toBe(true);
  expect(button('Reject').disabled).toBe(true);
  fireEvent.click(screen.getByRole('checkbox'));
  fireEvent.change(screen.getByRole('textbox'), { target: { value: 'Duplicate request' } });
  expect(button('Approve').disabled).toBe(false);
  expect(button('Reject').disabled).toBe(false);
});

it('warns and pauses approval when the plan changes while it is open', () => {
  const view = render(<DecisionDetail rec={rec([])} all={[]} onDone={() => {}} />);
  view.rerender(<DecisionDetail rec={rec([], 12)} all={[]} onDone={() => {}} />);
  expect(screen.getByRole('status').textContent).toContain('updated this plan');
  expect(button('Approve').disabled).toBe(true);
});
