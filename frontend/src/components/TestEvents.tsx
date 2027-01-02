import type { Simulation } from '../types';
import { Badge } from './ui';

export const SCENARIOS = ['HUDHUD_2014', 'GULAB_2021', 'FLOOD', 'EARTHQUAKE', 'WILDFIRE'] as const;
export type Scenario = (typeof SCENARIOS)[number];
export const SCENARIO_NAMES: Record<Scenario, string> = {
  HUDHUD_2014: 'Cyclone Hudhud, October 2014 (real)',
  GULAB_2021: 'Cyclone Gulab floods, September 2021 (real)',
  FLOOD: 'Flood (invented)', EARTHQUAKE: 'Earthquake (invented)', WILDFIRE: 'Wildfire (invented)',
};
export const isReal = (scenario: Scenario) => scenario.endsWith('_2014') || scenario.endsWith('_2021');

export function ScenarioPick({ value, onChange }: { value: Scenario; onChange: (v: Scenario) => void }) {
  return (
    <label>Disaster
      <select value={value} onChange={(e) => onChange(e.target.value as Scenario)}>
        {SCENARIOS.map((s) => <option key={s} value={s}>{SCENARIO_NAMES[s]}</option>)}
      </select>
    </label>
  );
}

/** The events of a test, the newest first. Each one says whether it is real, and where it comes from. */
export default function TestEvents({ events }: { events: Simulation['events'] }) {
  return (
    <ol className="feed" reversed>
      {[...events].reverse().map((e) => (
        <li key={e.id}>
          <Badge value={e.real ? 'REAL' : 'INVENTED'} /> <span className="dim">{e.time ?? `Minute ${e.sim_minute}`}</span> {e.description}
          {(e.note || e.source) && (
            <p className="dim">
              {e.note}{e.source && e.url && <> {e.real ? 'Source' : 'Based on'}: <a href={e.url} target="_blank" rel="noreferrer">{e.source}</a></>}
            </p>
          )}
        </li>
      ))}
    </ol>
  );
}
