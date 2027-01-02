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

it('warns and pauses approval when the plan changes while it is open', async () => {
  const view = render(<DecisionDetail rec={rec([])} all={[]} onDone={() => {}} />);
  view.rerender(<DecisionDetail rec={rec([], 12)} all={[]} onDone={() => {}} />);
  expect(screen.getByRole('status').textContent).toContain('plan has changed');
  expect(button('Approve').disabled).toBe(true);
  view.rerender(<DecisionDetail rec={rec([], 12)} all={[]} onDone={() => {}} />); // a refresh must not leave it stuck
  await new Promise((r) => setTimeout(r, 1600));
  expect(button('Approve').disabled).toBe(false);
});

it('shows what the AI agents advised, changed and were not allowed to do', () => {
  const plan = rec([]);
  if (plan.kind !== 'SOS_RESPONSE') throw new Error('wrong kind');
  plan.content.ai = { service: 'Groq', summary: 'Send Boat Team 2.', changed: ['Team: Boat Team 2 instead of Boat Team 1'], refused: ['Riverbank School was suggested but not used'], agents: {} };
  render(<DecisionDetail rec={plan} all={[]} onDone={() => {}} />);
  expect(screen.getByText('Send Boat Team 2.')).toBeTruthy();
  expect(screen.getByText(/instead of Boat Team 1/)).toBeTruthy();
  expect(screen.getByText(/stopped by the safety rules/)).toBeTruthy();
});

it('lets the official pick another team, but only after looking at what is free', async () => {
  const options = { team: [{ id: 1, name: 'Road Team 1', distance_km: 2, closed: false }, { id: 2, name: 'Road Team 2', distance_km: 3, closed: false }], hospital: [], shelter: [], kit_from: [] };
  send.mockResolvedValue({ ok: true, status: 200, json: async () => options });
  const done = vi.fn();
  render(<DecisionDetail rec={rec([])} all={[]} onDone={done} />);
  fireEvent.click(button('Change this plan'));
  const pick = await screen.findByLabelText('Rescue team');
  expect(button('Use these').disabled).toBe(true);
  fireEvent.change(pick, { target: { value: '2' } });
  fireEvent.click(button('Use these'));
  await waitFor(() => expect(done).toHaveBeenCalled());
  const post = send.mock.calls.find(([, o]) => o.method === 'POST')!;
  expect([post[0], JSON.parse(post[1].body)]).toEqual(['/api/recommendations/9/change', { team: 2 }]);
});

it('never says that the AI agrees when it does not, and offers to leave the hospital out', async () => {
  const plan = rec([]);
  if (plan.kind !== 'SOS_RESPONSE') throw new Error('wrong kind');
  plan.content.ai = { service: 'Groq', summary: '', changed: [], refused: [], agents: {}, disagrees: [{ about: 'hospital', text: 'The AI medical agent thinks that no hospital is needed.' }] };
  render(<DecisionDetail rec={plan} all={[]} onDone={() => {}} />);
  expect(screen.queryByText(/nothing to change/)).toBeNull();
  fireEvent.click(button('Leave out the hospital and ambulance'));
  await waitFor(() => expect(send.mock.calls.some(([url, o]) => url.endsWith('/9/change') && o.body === '{"hospital":0}')).toBe(true));
});

it('blocks the decision while another official is handling it', () => {
  const view = render(<DecisionDetail rec={rec([])} all={[]} onDone={() => {}} onClaim={() => {}} claim={{ name: 'Ravi', mine: false, seconds_left: 50 }} />);
  expect(screen.getByRole('status').textContent).toContain('Being handled by Ravi');
  fireEvent.change(screen.getByRole('textbox'), { target: { value: 'Duplicate request' } });
  expect([button('Approve').disabled, button('Reject').disabled]).toEqual([true, true]);
  expect(screen.queryByRole('button', { name: 'Change this plan' })).toBeNull();
  view.rerender(<DecisionDetail rec={rec([])} all={[]} onDone={() => {}} onClaim={() => {}} />); // the two minutes are over
  expect(button('Approve').disabled).toBe(false);
  expect(button('Handle this')).toBeTruthy();
});
