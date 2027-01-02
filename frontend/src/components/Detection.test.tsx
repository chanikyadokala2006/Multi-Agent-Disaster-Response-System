// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import type { Detected, Detection, Disaster } from '../types';
import { FoundDisaster, summary } from './Detection';

const sent = vi.hoisted(() => vi.fn(async () => ({})));
vi.mock('../api', async (original) => ({ ...(await original<typeof import('../api')>()), request: sent }));
afterEach(() => { cleanup(); sent.mockClear(); });

const source = { name: 'USGS', watches: 'Earthquakes', ok: true, text: '' };
const calm: Detection = { minutes: 5, checked_at: '2027-01-02T05:00:00Z', watching: [], recorded: [], sources: [source] };
const found: Detected = {
  id: 1, type: 'FLOOD', status: 'RECORDED', severity: 'HIGH', headline: '130 mm of rain fell in 24 hours', signs_now: true, simulated: false, disaster_id: 4,
  signs: [{ source: 'Open-Meteo', text: '130 mm of rain', url: 'https://open-meteo.com/' }], suggested_area: { lat: 17.7, lon: 83.3, radius_km: 0.8, calls: 3 } };
const flood: Disaster = { id: 4, type: 'FLOOD', severity: 'HIGH', lat: 17.74, lon: 83.26, status: 'ACTIVE', radius_km: 12, water_level_m: 0, magnitude: 0, simulated: false, area_known: false, confirmed: false };

test('the summary never says all is calm when sources are silent', () => {
  expect(summary(calm)).toContain('Nothing dangerous near');
  expect(summary({ ...calm, sources: [source, { ...source, ok: false }] })).toContain('a source did not answer');
  expect(summary({ ...calm, sources: [{ ...source, ok: false }] })).toContain('No source can be reached');
  expect(summary({ ...calm, checked_at: null })).toContain('first check');
});

test('a test disaster is not reported as a real finding', () => {
  expect(summary({ ...calm, recorded: [{ ...found, simulated: true }] })).toContain('Nothing dangerous');
  expect(summary({ ...calm, recorded: [found] })).toContain('Found a flood');
});

test('an official first says whether it is real', async () => {
  render(<FoundDisaster disaster={flood} found={found} place={[17.7, 83.2]} onPlace={() => {}} onDone={() => {}} />);
  expect(screen.queryByText('Where is it?')).toBeNull();
  fireEvent.click(screen.getByText('False alarm'));
  await waitFor(() => expect(sent).toHaveBeenCalledWith('/disasters/4', 'PATCH', { status: 'CLOSED' }));
});

test('then the calls for help suggest the danger area', async () => {
  const onPlace = vi.fn();
  render(<FoundDisaster disaster={{ ...flood, confirmed: true }} found={found} place={[17.7, 83.3]} onPlace={onPlace} onDone={() => {}} />);
  fireEvent.click(screen.getByText('Use the area around 3 calls for help'));
  expect(onPlace).toHaveBeenCalledWith([17.7, 83.3]);
  fireEvent.click(screen.getByText('Mark the danger area at the X'));
  await waitFor(() => expect(sent).toHaveBeenCalledWith('/disasters/4', 'PATCH', { lat: 17.7, lon: 83.3, radius_km: 0.8, water_level_m: 0.5 }));
});
