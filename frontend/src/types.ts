export type Role = 'GOVERNMENT' | 'MEDICAL' | 'CITIZEN' | 'NEWS';
export type Severity = 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';
export type Point = [number, number];

export interface Session { token: string; name: string; role: Role }
export interface Disaster {
  id: number; type: string; severity: Severity; lat: number; lon: number; status: string;
  radius_km: number; water_level_m: number; simulated: boolean;
}
export interface Hospital {
  id: number; name: string; lat: number; lon: number;
  available_beds: number; icu_capacity: number; ambulances: number; medical_kits: number; flooded: boolean;
}
export interface Shelter { id: number; name: string; lat: number; lon: number; capacity: number; occupancy: number; flooded: boolean }
export interface Team { id: number; name: string; lat: number; lon: number; has_boat: boolean; status: string }
export interface Situation { disasters: Disaster[]; hospitals: Hospital[]; shelters: Shelter[]; teams?: Team[] }
export interface Sos {
  id: number; lat: number; lon: number; emergency_type: string; severity: Severity; status: string;
  people: number; note: string; submitted_at: string;
}
export interface Route { path: Point[]; distance_km: number; flooded_km: number }
interface Named { id: number; name: string }
export interface Plan {
  priority: Severity; score: number; score_parts: Record<string, number>; needs_boat: boolean;
  team: (Named & { distance_km: number }) | null;
  hospital: (Named & { bed_field: string }) | null; ambulance_from: Named | null; hospital_route: Route | null;
  shelter: Named | null; shelter_people: number; shelter_route: Route | null; kit_from: Named | null;
  shortages: string[]; gaps: string[]; ai?: AiAdvice;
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
}
/** What the AI team said about a plan. Missing when there is no key, or when conditions changed since. */
export interface AiAdvice {
  service: string; summary: string; changed: string[]; refused: string[];
  agents: Record<string, { question: string; tools: string[]; reason: string }>;
}
export interface AiStatus {
  enabled: boolean; service: string | null; state: 'idle' | 'working' | 'error'; message: string; sos_id: number | null; finished_with: number[];
}
export interface Overview {
  brief: { level: 'critical' | 'high'; text: string }[]; decided_24h: number; median_decision_seconds: number | null;
}
export interface Weather { rain_24h_mm: number; source: string; fetched_at: string }
export interface NewsRefresh { items_read: number; added: number; keywords: string[]; failed: string[] }
export interface RoadMap { source: string; lines: [Point, Point][] }
interface RecBase { id: number; sos_request_id: number | null; disaster_id: number | null; status: string; created_at: string }
export type Recommendation = RecBase & (
  | { kind: 'SOS_RESPONSE'; content: Plan }
  | { kind: 'REDIRECT'; content: Redirect }
  | { kind: 'DISASTER_ASSESSMENT'; content: Assessment }
  | { kind: 'REALLOCATION'; content: Reallocation });
export interface Alert { id: number; message: string; issued_at: string; recipient_user_id: number | null }
export interface News { id: number; source: string; content: string; verification_status: string; reasons: string; created_at: string; url: string | null }
export interface AuditEntry { id: number; who: string; action: string; details: string; timestamp: string }
export interface Simulation {
  id: number; status: string; total_events: number;
  events: { id: number; sim_minute: number; description: string }[];
}
