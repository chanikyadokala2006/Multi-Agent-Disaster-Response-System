// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, expect, test } from 'vitest';
import TestEvents from './TestEvents';

afterEach(cleanup);

test('every event says whether it is real or invented, with its source', () => {
  render(<TestEvents events={[
    { id: 1, sim_minute: 0, description: 'Cyclone begins', time: '12 Oct 2014, 08:30', real: true, source: 'IMD', url: 'https://example.org/', note: 'Size is an estimate.' },
    { id: 2, sim_minute: 50, description: 'SOS #1', time: '12 Oct 2014, 09:20', real: false, source: 'Al Jazeera', url: 'https://example.org/a', note: 'Roofs were lost.' },
    { id: 3, sim_minute: 55, description: 'Written story', time: null, real: false, source: null, url: null, note: '' }]} />);
  const [written, sos, cyclone] = screen.getAllByRole('listitem').map((li) => li.textContent);
  expect(cyclone).toContain('Real 12 Oct 2014, 08:30');
  expect(cyclone).toContain('Size is an estimate. Source: IMD');
  expect(sos).toContain('Invented');
  expect(sos).toContain('Based on: Al Jazeera');
  expect(written).toBe('Invented Minute 55 Written story');
});
