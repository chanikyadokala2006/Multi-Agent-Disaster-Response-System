export type Role = 'GOVERNMENT' | 'MEDICAL' | 'CITIZEN' | 'NEWS';
export type Severity = 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';
export type Point = [number, number];

export interface Session { token: string; name: string; role: Role; admin?: boolean }
export interface Official { id: number; name: string; email: string; admin: boolean }
/** An official is handling this decision. It goes back to the list when the time is over. */
export interface Claim { name: string; mine: boolean; seconds_left: number }
export interface Disaster {
  id: number; type: string; severity: Severity; lat: number; lon: number; status: string;
  radius_km: number; water_level_m: number; magnitude: number; simulated: boolean;
  area_known: boolean; confirmed: boolean; // both false when the app has just found it by itself
}
/** Signs of a disaster in the outside sources. */
export interface Detected {
  id: number; type: string; status: string; severity: Severity; headline: string; signs_now: boolean; simulated: boolean; disaster_id: number | null;
  signs: { source: string; text: string; url: string | null }[];
  suggested_area: { lat: number; lon: number; radius_km: number; calls: number } | null;
}
export interface Detection {
  minutes: number; checked_at: string | null; watching: Detected[]; recorded: Detected[];
  sources: { name: string; watches: string; ok: boolean | null; text: string }[];
}
export interface Hospital {
  id: number; name: string; lat: number; lon: number;
  available_beds: number; icu_capacity: number; ambulances: number; medical_kits: number;
  kits_per_day: number; fuel_per_day: number; counted_at: string | null; flooded: boolean; // flooded: inside any danger zone
}
export interface Shelter { id: number; name: string; lat: number; lon: number; capacity: number; occupancy: number; flooded: boolean }
export interface Team { id: number; name: string; lat: number; lon: number; has_boat: boolean; status: string }
export interface Situation { disasters: Disaster[]; hospitals: Hospital[]; shelters: Shelter[]; teams?: Team[]; closures: Closure[]; area: [number, number, number, number] } // area: south, west, north, east
export interface Closure { id: number; lat: number; lon: number; radius_km: number; reason: string; created_at: string }
export interface Sos {
  id: number; lat: number; lon: number; emergency_type: string; severity: Severity; status: string;
  people: number; note: string; submitted_at: string; directions?: { to: string; path: Point[] }[];
}
export interface Route { path: Point[]; distance_km: number; flooded_km: number; closed?: boolean }
export type PlanPart = 'team' | 'hospital' | 'shelter' | 'kit_from';
export type PlanOptions = Record<PlanPart, { id: number; name: string; distance_km: number; closed: boolean }[]>;
interface Named { id: number; name: string }
export interface Plan {
  priority: Severity; score: number; score_parts: Record<string, number>; needs_boat: boolean;
  team: (Named & { distance_km: number; has_boat?: boolean }) | null;
  hospital: (Named & { bed_field: string }) | null; ambulance_from: Named | null; hospital_route: Route | null;
  shelter: Named | null; shelter_people: number; shelter_route: Route | null; kit_from: Named | null;
  shortages: string[]; gaps: string[]; ai?: AiAdvice; chosen_by_official?: (PlanPart | 'no_hospital' | 'no_shelter')[];
}
export interface Assessment {
  score: number; score_parts: Record<string, number>; severity: Severity; current_severity: Severity;
  flooded_facilities: string[]; gaps: string[];
}
export interface Reallocation {
  shortages: string[]; gaps: string[];
  transfers: { item: string; amount: number; from: string; to: string }[];
}
export interface Redirect {
  score: number; gaps: string[]; shelter_people: number;
  from_hospital: Named | null; hospital: (Named & { bed_field: string }) | null; hospital_route: Route | null;
  from_shelter: Named | null; shelter: Named | null; shelter_route: Route | null;
  road_closed?: { hospital: boolean; shelter: boolean };
}
export interface SupplyOrder { place: string; item: string; unit: string; amount: number; hours_left: number }
export interface Restock { gaps: string[]; orders: SupplyOrder[] }
export interface Supplies {
  forecast: { place_type: string; place_id: number; place: string; item: string; unit: string; left: number; per_day: number; hours_left: number | null }[];
  orders: { id: number; place: string; item: string; amount: number; created_at: string }[];
}
export interface PublicMessage {
  id: number; channel: string; content: string; status: string; sos_request_id: number | null; created_at: string; replies: string[];
  draft: {
    asks_for_help: boolean; emergency_type: string; severity: Severity; people: number; place: { lat: number; lon: number; name: string } | null;
    missing: string[]; same_as: number | null; place_words?: string; summary?: string; read_by?: string;
  };
}
export interface WhatIf {
  severity: [Severity, Severity]; hospitals_lost: { name: string; free_beds: number; free_icu_beds: number }[];
  shelters_lost: { name: string; people: number }[]; people_to_move: number; safe_places_free: number; places_missing: number;
  road_km_in_zone: [number, number]; road_km_total: number; plans_changed: number[]; new_gaps: { sos_request_id: number; gaps: string[] }[];
  approved_to_move: number[]; next_at_risk: { name: string; km_from_edge: number }[];
}
export interface Report { made_at: string; sections: { title: string; lines: string[] }[] }
export interface FieldOrder {
  sos_request_id: number; lat: number; lon: number; emergency_type: string; severity: Severity; people: number; note: string; needs_boat: boolean;
  team: string | null; ambulance_from: string | null; kit_from: string | null; hospital: { name: string; icu: boolean } | null;
  shelter: string | null; shelter_people: number;
}
/** What the AI team said about a plan. Missing when there is no key, or when conditions changed since. */
export interface AiAdvice {
  service: string; summary: string; changed: string[]; refused: string[]; disagrees?: { about: 'hospital' | 'shelter'; text: string }[]; // missing in advice from before version 4
  agents: Record<string, { question: string; tools: string[]; reason: string }>;
}
export interface AiStatus {
  enabled: boolean; service: string | null; state: 'idle' | 'working' | 'error'; message: string; sos_id: number | null; finished_with: number[];
}
export interface Overview {
  brief: { level: 'critical' | 'high'; text: string }[]; decided_24h: number; median_decision_seconds: number | null;
}
export interface NewsRefresh { items_read: number; added: number; keywords: string[]; failed: string[] }
export interface RoadMap { source: string; lines: [Point, Point][] }
interface RecBase { id: number; sos_request_id: number | null; disaster_id: number | null; status: string; created_at: string; claim?: Claim | null }
export type Recommendation = RecBase & (
  | { kind: 'SOS_RESPONSE'; content: Plan }
  | { kind: 'REDIRECT'; content: Redirect }
  | { kind: 'DISASTER_ASSESSMENT'; content: Assessment }
  | { kind: 'REALLOCATION'; content: Reallocation }
  | { kind: 'RESTOCK'; content: Restock });
export interface Alert { id: number; message: string; issued_at: string; recipient_user_id: number | null }
export interface News { id: number; source: string; content: string; verification_status: string; reasons: string; created_at: string; url: string | null }
export interface AuditEntry { id: number; who: string; action: string; details: string; timestamp: string }
export interface Simulation {
  id: number; status: string; scenario: string; total_events: number;
  events: { id: number; sim_minute: number; description: string; time: string | null; real: boolean; source: string | null; url: string | null; note: string }[];
}

export type ImportKind = 'hospitals' | 'shelters' | 'teams' | 'disasters' | 'closures' | 'requests' | 'messages' | 'news';
export interface ImportGuide {
  kinds: Record<ImportKind, { limit: number; fields: { name: string; label: string; needed: boolean; example: string | number; choices: string[] }[] }>;
  places: Record<'hospitals' | 'shelters' | 'teams', { total: number; sample: number }>;
}
export interface FileCheck {
  rows: number; ready: number; new: number; updated: number; bad: number; problems: { row: number; text: string }[];
  columns: { column: string; field: string }[]; unused: string[]; defaults: { field: string; value: string | number; new: number; all: number }[]; sample: Record<string, string | number>[];
}
export interface ImportResult { kind: ImportKind; file: string; saved: number; updated: number; removed: number; skipped: number }
