# Design notes

## Requirements

| ID | Status | Notes |
|---|---|---|
| FR-01 Login and roles | Built | Four roles, checked on the server. Public sign-up creates citizens only. |
| FR-02 Dashboards by role | Built | The government screen opens on a briefing and one ranked list of decisions. |
| FR-03 Disaster records | Built | Found automatically from four public sources. Officials confirm, update and close, or add one by hand as a backup. |
| FR-04 SOS requests | Built | |
| FR-05 Map | Built | Leaflet. Shows disasters, shelters, hospitals, rescue teams and closed roads. |
| FR-06 Hospital capacity | Built | Beds, ICU, ambulances, medical kits and fuel. |
| FR-07 Shelter capacity | Built | Places are held on approval, and officials can edit the numbers. |
| FR-08 Severity assessment | Built | Fixed scoring rules: water for floods and cyclones, magnitude for earthquakes, size for fires. Measured rain, wind or shaking counts if it points to something worse. Uses the rain forecast for real floods and cyclones. |
| FR-09 Shelters and routes | Built | Shortest-path search. Uses real OpenStreetMap roads for part of Visakhapatnam. Avoids closed roads. One-way streets are ignored. |
| FR-10 Resource shortages | Built | Suggests transfers; they happen only after approval. |
| FR-11 Rescue and medical agents | Built | |
| FR-12 News checking | Partly | Pattern rules check water level, magnitude, flooded, collapsed, on fire and full claims. With a key, an AI agent also reads the report. It cannot overturn a conflict that the rules found. Reads public feeds. |
| FR-13 Coordinator | Built | LangGraph, agents run in parallel. |
| FR-14 Real-time updates | Built | WebSockets. |
| FR-15 Approval | Built | The official can approve, change or reject. Several officials share one list. |
| FR-16 Simulation | Built | Replays of Cyclone Hudhud and the Cyclone Gulab floods, and invented flood, earthquake and wildfire stories, with saved timelines. It is a testing tool on its own tab, not the main feature. |
| FR-17 Audit trail | Built | |

## Objectives from the project introduction and the review slides

| Asked for | Status | How it works here |
|---|---|---|
| Situation reports for decision-makers | Built | **Report** page, from live records and fixed sentences. Print it or save it as text. |
| Predict the effect before the peak | Partly | **What if it grows?** works out which hospitals, shelters, roads and plans a bigger disaster would hit. The official chooses the size; it does not forecast the disaster itself. Automatic detection can record a cyclone before it arrives: in the replay, Hudhud about a day before. |
| Roadblocks and rerouting | Built | An official closes a road. All plans avoid it, and people already on their way get a new route after approval. |
| Turn messages into categorised requests | Built | A triage agent drafts, an official confirms. The rules read English; with an AI key other languages work too. Messages are pasted in, because no SMS or social media service is connected. |
| Forecast when supplies run out | Built | Water, fuel and medical kits. The resource agent recommends an order below 24 hours. |
| Officials can review, modify or authorise | Built | **Change this plan** offers only free, safe options. The changed plan still needs approval. |
| Flood, fire and earthquake scenarios | Built | Two more scenarios replay real disasters. Every event is marked real or invented. See `REAL_EVENTS.md`. |
| Alerts for citizens and field teams | Built | Citizens get alerts. Teams, hospitals and shelters see their orders on the Medical dashboard. |
| Common Alerting Protocol | Built as a file | CAP 1.2 download for public alerts, always marked Test or Exercise. Nothing is sent. Not checked with an outside validator. |
| Evaluation measures | Partly | The report shows planning time, decision time, approvals, changes and known gaps. |

## Where the design conflicted or was silent

1. **One recommendation or one per agent?** The sequence diagram stores one combined recommendation, the ER diagram stores one per agent. The prototype stores both: four agent rows for the record, and one combined row, which is the only one that can be approved.
2. **Missing tables.** The ER diagram has no rescue teams or supplies. I added a rescue team table and a medical kits column on hospitals.
3. **Other added tables:** login sessions, simulation runs and simulation events. Added columns are marked `GUESS` in `backend/app/models/tables.py`.
4. **Who receives an alert?** An SOS alert goes only to the citizen who asked, to protect privacy (NFR-12). A change of disaster severity goes to everyone.
5. **Re-planning.** When conditions change, waiting plans are recalculated, and an outdated plan cannot be approved.
6. **Unmet needs.** If a plan is missing something, such as a free boat, the official must tick a box to accept it.
7. **News.** The agent can say corroborated, unverified or disputed. Only an official can say verified or false (Chapter 3.10).
8. **Scores.** All scores and limits are prototype values, not official emergency standards. They are at the top of `backend/app/agents/specialists.py`.
9. **Places that flood after approval.** The agents recommend a new hospital or shelter, and the official approves the change. The new route starts from the original SOS location, because the app does not track people on the move.
10. **Old data.** After 30 days, finished requests lose their note and exact location. The period is a guess; NFR-12 asks for a policy but gives no number. Requests still marked dispatched are kept.
11. **Wrong passwords.** Five wrong tries block that account from that address for five minutes.
12. **Danger zones.** Every disaster is a circle. Places inside it are not used, and roads inside it cost six times their length. Only water needs a boat. On dry land a boat team goes only if it is at least 5 km nearer than a road team.
13. **Water use.** Each person in a shelter uses 15 litres a day, the usual humanitarian minimum. Fuel and kit use are entered by the hospital. All starting stocks are invented.
14. **Requests made from messages** belong to a "Public messages" account that nobody can log in to. The official answer is shown on the Messages page to send back by hand.
15. **Tests and real requests.** A test scenario refuses to start while a real request is open, because it would close it.
16. **Covered area.** Requests are accepted inside a box of about 27 by 34 km around Visakhapatnam, shown as a dashed line. Hospitals, shelters and roads outside it are unknown to the app, so a plan there would be wrong.
17. **Data from files.** A file is checked as a whole and saved in one step, or not at all. Rows with problems are left out only if the official ticks that. Missing numbers become 0 with a warning, never an invented value. All hospitals, shelters or teams cannot be replaced while a team is on its way. A test scenario puts imported places back to the numbers in their file.
18. **Many places.** With more than 25 suitable places, the agents compare routes to the 25 nearest in a straight line. The AI agents see the 12 nearest.
19. **Several officials.** One official would become the bottleneck, so officials share one list and claim requests. Splitting the requests equally or by area was not chosen, because requests get stuck when one official is away or one area is hit hardest. A claim lasts two minutes, which is a guess. It is a short hold in memory and is not in the audit trail; the decision itself is, with the official's name. A page that only stands open claims nothing. A request that nobody has claimed can still be decided directly.
20. **Admin.** Chapter 3 has no admin role, so the admin is a government official with one extra right. Removing access keeps the account, because past decisions point to it. There is no page for changing a password yet.
21. **Finding disasters.** The design names no source. The WatchAgent, which is an addition to the agents in Chapter 4, uses four that are free and need no key. It records a disaster when a strong value is measured or two sources agree. The limits for rain and wind are those of the India Meteorological Department. Expected shaking uses a published formula (Allen, Wald and Worden, 2012) that was made for other kinds of ground. The distances of 300 and 500 km for cyclones and 30 km for fires are guesses.
22. **A found disaster has no place yet.** The sources describe the whole city. Treating all of it as dangerous would rule out every hospital and shelter, so a found disaster has no danger area until an official marks one. It closes nothing until then, and citizens see it only after an official confirms it.
23. **Fires from satellites.** NASA FIRMS would show smaller fires, but it needs a key, and the steel plant and the refinery in the city could look like fires. It is not used.

## Differences from Chapter 3

- The agents reason with an AI model when a key is set, and always sit on top of fixed rules. The rules answer at once, check every AI choice, and take over if the AI service fails.
- Without Docker the database is SQLite. The backend tests also pass on PostgreSQL 16.
- Without Docker there is no PostGIS, so the same location checks run in Python. A test confirms both give the same answers.

## How the AI team works

1. **Coordinator.** Reads the request and chooses which specialists to ask, with a question for each. After their answers it can ask one more round, then it writes the advice.
2. **Specialists.** Rescue, medical, evacuation and supplies work in parallel in LangGraph. Each one chooses its tools and gives a choice with a reason. The tools can only read.
3. **Safety rules.** A choice is used only if it is on the rules' list of safe options. Refused choices are shown to the official.
4. **Disagreement.** The AI may suggest less help, for example no hospital, but it cannot take help away. The page shows the difference, and the official can leave out the hospital or shelter with one button. The team then gets a medical kit to treat the person on the spot.
5. **Official.** If the AI team changes a plan, the old one can no longer be approved.
6. **Untrusted text.** Messages from the public are marked as information, not instructions. Even if a message fooled an agent, the agent could only pick from safe options or raise a priority.
7. **Limits.** Each request gets at most three reviews, so changing conditions cannot use up the free plan.

## How the screen helps the official decide

- The coordinator writes a briefing of at most six lines, from fixed rules: what is waiting, who is critical, and what is running out.
- Every decision shows what approval will do, what is not covered, and one line from each agent.
- If the agents replace a plan while it is open, the screen says so, clears the gap tick and pauses **Approve** for 1.5 seconds. The server also refuses an approval of an old plan.
- The screen shows the median time from a request to its decision. Times measured with the test flood are not evidence of real response times.

## Not built yet

- An AI agent for the severity of a disaster and for supply forecasts. Those still use fixed rules.
- A measurement of how good the AI agents' advice is. The automatic tests use a scripted model, so they check the program, not the quality of a real model.
- Receiving or sending text messages, or phone notifications. Messages are pasted in and alerts appear inside the app.
- Water sensors. Rain, wind and earthquakes are read live, but an official types the water level.
- The app must run as a single server process.

## What changed from the first version

The first version was a dashboard with simulated vehicles, no login, no database and no approval step. Its look, folder layout, ports and Docker files were kept. Automatic dispatch was removed because it breaks NFR-10. Unused packages were removed, the frontend was moved to TypeScript as Chapter 3 says, and Docker now starts the development website instead of an Nginx image on a port that was not mapped.

## Look and layout

- The app uses its own React components and one plain CSS file, `frontend/src/index.css`. There is no component library.
- All colours are named at the top of that file, once for light and once for dark. Light is the default because it is easier to read on a projector.
- Red means critical, amber means attention, green means fine or approve. Blue is for things you can press. Each status also has a word or letter, so nobody has to rely on colour.
- The font is Public Sans, which was made for government websites. It is part of the app, so it also works without internet.
- The street map on the login page is made from the same OpenStreetMap roads that the agents use. The route on it is an example.
