# Design notes

## Requirements

| ID | Status | Notes |
|---|---|---|
| FR-01 Login and roles | Built | Four roles, checked on the server. Public sign-up creates citizens only. |
| FR-02 Dashboards by role | Built | |
| FR-03 Disaster records | Built | Create, update, close. |
| FR-04 SOS requests | Built | |
| FR-05 Map | Built | Leaflet. Shows disasters, shelters, hospitals and rescue teams. |
| FR-06 Hospital capacity | Built | Beds, ICU, ambulances and medical kits. |
| FR-07 Shelter capacity | Partly | Places are held on approval. There is no form to edit a shelter by hand. |
| FR-08 Severity assessment | Built | Fixed scoring rules. |
| FR-09 Shelters and routes | Partly | Real shortest-path search, but over simulated roads. |
| FR-10 Resource shortages | Built | Suggests transfers; they happen only after approval. |
| FR-11 Rescue and medical agents | Built | |
| FR-12 News checking | Partly | Pattern rules check water level, flooded and full claims. No language model. |
| FR-13 Coordinator | Built | LangGraph, agents run in parallel. |
| FR-14 Real-time updates | Built | WebSockets. |
| FR-15 Approval | Built | |
| FR-16 Simulation | Built | One flood scenario with a saved timeline. |
| FR-17 Audit trail | Built | |

## Where the design conflicted or was silent

1. **One recommendation or one per agent?** The sequence diagram stores one combined recommendation, the ER diagram stores one per agent. The prototype stores both: four agent rows for the record, and one combined row, which is the only one that can be approved.
2. **Missing tables.** The ER diagram has no rescue teams or supplies. I added a rescue team table and a medical kits column on hospitals.
3. **Other added tables:** login sessions, simulation runs and simulation events. Added columns are marked `GUESS` in `backend/app/models/tables.py`.
4. **Who receives an alert?** An SOS alert goes only to the citizen who asked, to protect privacy (NFR-12). A change of disaster severity goes to everyone.
5. **Re-planning.** When conditions change, waiting plans are recalculated, and an outdated plan cannot be approved.
6. **Unmet needs.** If a plan is missing something, such as a free boat, the official must tick a box to accept it.
7. **News.** The agent can say corroborated, unverified or disputed. Only an official can say verified or false (Chapter 3.10).
8. **Scores.** All scores and limits are prototype values, not official emergency standards. They are at the top of `backend/app/agents/specialists.py`.
9. **Flood shape.** A flood is a circle. Flooded roads need a boat and cost six times their length.

## Differences from Chapter 3

- Agents use fixed rules, not a language model. Results are repeatable and need no API key.
- Without Docker the database is SQLite. The backend tests also pass on PostgreSQL 16.
- Locations are latitude and longitude columns, not PostGIS geometry.
- Tables are created at startup. Alembic migrations are not set up.

## Not built yet

- PostGIS and Alembic.
- Real weather, road and news services.
- Re-checking plans that were already approved. For example, a hospital that floods after a patient was sent there raises no warning.
- Limits on repeated login attempts, and a data retention policy (NFR-12).
- The app must run as a single server process.

## What changed from the first version

The first version was a dashboard with simulated vehicles, no login, no database and no approval step. Its look, folder layout, ports and Docker files were kept. Automatic dispatch was removed because it breaks NFR-10. Unused packages were removed, the frontend was moved to TypeScript as Chapter 3 says, and Docker now starts the development website instead of an Nginx image on a port that was not mapped.
