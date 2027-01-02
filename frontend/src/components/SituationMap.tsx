import L from 'leaflet';
import { useEffect, useRef, useState } from 'react';
import { request } from '../api';
import { freePlaces, inArea, OUTSIDE } from '../logic';
import type { Point, RoadMap, Situation, Sos } from '../types';

interface Props {
  situation?: Situation;
  requests?: Sos[];
  routes?: { path: Point[]; label: string }[];
  selected?: number; // SOS number to stand out
  picked?: Point | null;
  onPick?: (p: Point) => void;
}

const ZONES: Record<string, string> = { FLOOD: '#0ea5e9', CYCLONE: '#14b8a6', EARTHQUAKE: '#a855f7', WILDFIRE: '#f97316' };
const COLORS = { closure: '#b45309', hospital: '#be123c', shelter: '#047857', team: '#0369a1', sos: '#c2410c', me: '#7e22ce' };

/** A lettered marker, so types can be told apart without colour. Text is set as text, never as HTML. */
function pin(at: Point, letter: string, color: string, title: string, big = false) {
  const el = document.createElement('div');
  el.className = big ? 'pin pin-big' : 'pin';
  el.style.background = color;
  el.textContent = letter;
  const tip = document.createElement('span');
  tip.textContent = title;
  return L.marker(at, { icon: L.divIcon({ html: el, className: '', iconSize: big ? [34, 34] : [24, 24] }), title, alt: title, zIndexOffset: big ? 1000 : 0 }).bindPopup(tip);
}

function dot(at: Point, color: string, title: string, renderer: L.Canvas) {
  const tip = document.createElement('span');
  tip.textContent = title;
  return L.circleMarker(at, { renderer, pane: 'dots', radius: 6, color: '#fff', weight: 1, fillColor: color, fillOpacity: 0.95, bubblingMouseEvents: false }).bindPopup(tip);
}

const MANY = 200; // places on the map

export default function SituationMap({ situation, requests = [], routes = [], selected, picked, onPick }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map>();
  const layer = useRef<L.LayerGroup>();
  const dots = useRef<L.Canvas>();
  const pick = useRef<(p: Point) => void>();
  const [outside, setOutside] = useState(false);
  pick.current = (p) => { const ok = inArea(p, situation?.area); setOutside(!ok); if (ok) onPick?.(p); };
  const [roads, setRoads] = useState<RoadMap>();

  useEffect(() => { request<RoadMap>('/roads').then(setRoads, () => {}); }, []); // roads do not change while the app runs

  useEffect(() => {
    const m = L.map(box.current!, { zoomSnap: 0.25 }).fitBounds([[17.698, 83.24], [17.758, 83.322]]);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 18, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(m);
    m.createPane('dots').style.zIndex = '450';
    dots.current = L.canvas({ pane: 'dots' });
    m.on('click', (e) => pick.current?.([+e.latlng.lat.toFixed(5), +e.latlng.lng.toFixed(5)]));
    layer.current = L.layerGroup().addTo(m);
    map.current = m;
    return () => { m.remove(); };
  }, []);

  const edge = situation?.area.join();
  useEffect(() => {
    if (!edge || !map.current) return;
    const [south, west, north, east] = edge.split(',').map(Number);
    const line = L.rectangle([[south, west], [north, east]], { className: 'area-edge', weight: 2, dashArray: '8 8', fill: false, interactive: false }).addTo(map.current);
    return () => { line.remove(); };
  }, [edge]);

  useEffect(() => {
    if (!roads || !map.current) return;
    const lines = L.polyline(roads.lines, { color: '#7f8ea3', weight: 1, opacity: 0.45, interactive: false, renderer: L.canvas() }).addTo(map.current);
    return () => { lines.remove(); };
  }, [roads]);

  useEffect(() => {
    const g = layer.current!;
    g.clearLayers();
    // Lettered markers are slow and cover each other when there are hundreds, so then the places become dots
    const many = (situation?.hospitals.length ?? 0) + (situation?.shelters.length ?? 0) + (situation?.teams?.length ?? 0) + requests.length > MANY;
    const marker = (at: Point, letter: string, color: string, title: string, big = false) => (many && !big && letter !== 'X' ? dot(at, color, title, dots.current!) : pin(at, letter, color, title, big));
    situation?.disasters.filter((d) => d.area_known).forEach((d) => L.circle([d.lat, d.lon], {
      radius: d.radius_km * 1000, color: ZONES[d.type], fillColor: ZONES[d.type], fillOpacity: 0.22, interactive: false }).addTo(g));
    routes.forEach((r) => {
      L.polyline(r.path, { color: '#0b0f16', weight: 9, opacity: 0.8 }).addTo(g);
      L.polyline(r.path, { color: '#fbbf24', weight: 4 }).bindTooltip(r.label).addTo(g);
    });
    situation?.hospitals.forEach((h) => marker([h.lat, h.lon], 'H', COLORS.hospital,
      `${h.name}${h.flooded ? ' (in the danger zone)' : ''}: ${h.available_beds} beds, ${h.icu_capacity} ICU, ${h.ambulances} ambulances`).addTo(g));
    situation?.shelters.forEach((s) => marker([s.lat, s.lon], 'S', COLORS.shelter,
      `${s.name}${s.flooded ? ' (in the danger zone)' : ''}: ${freePlaces(s)} of ${s.capacity} places free`).addTo(g));
    situation?.teams?.forEach((t) => marker([t.lat, t.lon], 'T', COLORS.team, `${t.name}: ${t.status.toLowerCase()}`).addTo(g));
    requests.forEach((r) => marker([r.lat, r.lon], '!', COLORS.sos, `SOS #${r.id}: ${r.emergency_type}, ${r.severity}`, r.id === selected).addTo(g));
    situation?.closures?.forEach((c) => marker([c.lat, c.lon], '-', COLORS.closure, `Road closed: ${c.reason}`).addTo(g));
    if (picked) marker(picked, 'X', COLORS.me, 'The place you chose').addTo(g);
  }, [situation, requests, routes, selected, picked]);

  const chosen = requests.find((r) => r.id === selected);
  const view = JSON.stringify([...(chosen ? [[chosen.lat, chosen.lon]] : []), ...routes.flatMap((r) => r.path)]);
  useEffect(() => { // bring the chosen request and its routes into view if they lie outside
    const m = map.current;
    const points: Point[] = JSON.parse(view);
    if (!m || !points.length) return;
    const needed = L.latLngBounds(points);
    if (!m.getBounds().pad(-0.03).contains(needed)) m.fitBounds(m.getBounds().extend(needed).pad(0.03));
  }, [view]);

  return (
    <div>
      <div ref={box} className="map" aria-label="Situation map" />
      <p className="legend">
        <span><b style={{ background: COLORS.hospital }}>H</b>Hospital</span><span><b style={{ background: COLORS.shelter }}>S</b>Shelter</span>
        {situation?.teams && <span><b style={{ background: COLORS.team }}>T</b>Rescue team</span>}
        {requests.length > 0 && <span><b style={{ background: COLORS.sos }}>!</b>SOS</span>}
        {!!situation?.closures?.length && <span><b style={{ background: COLORS.closure }}>-</b>Closed road</span>}
        <span>Coloured circles are danger zones. The app only works inside the dashed line. Grey lines are {roads?.source === 'simulated' ? 'invented roads' : 'real roads'}.</span>
      </p>
      {outside && onPick && <p className="note note-warn" role="alert">{OUTSIDE}</p>}
    </div>
  );
}
