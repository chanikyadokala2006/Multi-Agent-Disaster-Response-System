# Flood scenario test results

Run 2026-12-29T10:13:48+00:00 UTC, commit 05fab86, sqlite, Python 3.13.18, Linux x86_64, 4 cores.

All places, people and events are simulated. A script played the official's part.

## Checks

| Check | Result | Detail |
|---|---|---|
| The simulation finished | Pass | 18 of 18 events |
| Every SOS got a recommendation | Pass | 11 of 11 |
| Every SOS got a human decision | Pass | {'DISPATCHED': 3, 'RESOLVED': 7, 'REJECTED': 1} |
| Every alert has an approved recommendation and a named official | Pass | 12 alerts |
| Rejected recommendations produced no alert | Pass | 1 rejected |
| Every decision and alert is in the audit trail | Pass | 128 entries |
| Nobody was sent to a flooded hospital or shelter | Pass |  |
| No open response still points to a place that flooded later | Pass | 1 redirects approved |
| No shelter over capacity, no negative stock | Pass |  |
| A second decision on the same recommendation was refused | Pass | HTTP 409 |
| The citizen had no alert before approval and one after | Pass |  |
| The official's page received live updates | Pass | {'everything': 43, 'sos': 11, 'recommendations': 11} |
| 95% of ordinary requests finished in under 2 seconds | Pass | {'clients': 20, 'seconds': 20, 'requests': 3665, 'errors': 0, 'median_ms': 3.7, 'p95_ms': 31.2, 'max_ms': 163.9} |

## Timing

- Reply to the citizen after sending an SOS: 4.6 ms (one request)
- SOS saved to first recommendation: median 17.0 ms, longest 31.6 ms
- Plans replaced because conditions changed: 50
- Load test: 20 users, 20 s, 3665 read requests, 0 errors, median 3.7 ms, 95th percentile 31.2 ms, longest 163.9 ms

The server and the test ran on the same machine, so network delay is not included. The agents are rule-based, so there is no language model delay either.

## Timeline

| Minute | Event |
|---|---|
| 0 | Flood begins: 0.8 m, radius 1.2 km |
| 5 | SOS #1: EVACUATION, MEDIUM, 4 people. Water entering the ground floor |
| 8 | SOS #2: MEDICAL, HIGH, 2 people. Elderly person with breathing trouble |
| 10 | News from District Control Room: "Water level is 0.8 m near the river bridge." marked CORROBORATED |
| 15 | SOS #3: TRAPPED, CRITICAL, 3 people. Family on a roof, one person injured |
| 18 | SOS #4: SUPPLIES, LOW, 6 people. Need drinking water and first aid |
| 25 | Water rises: 1.9 m, radius 2.0 km |
| 28 | SOS #5: EVACUATION, HIGH, 9 people. School shelter is taking in water |
| 30 | News from Local social media: "The dam broke, water is 5 m deep across the city!" marked DISPUTED |
| 32 | SOS #7: MEDICAL, CRITICAL, 1 people. Heart patient, road is blocked |
| 35 | Eastgate Hospital reports available beds 1, icu capacity 0, ambulances 1 |
| 40 | Water rises: 2.6 m, radius 2.8 km |
| 42 | SOS #8: TRAPPED, CRITICAL, 5 people. Bus stuck in flood water |
| 45 | SOS #9: EVACUATION, MEDIUM, 12 people. Apartment block without power |
| 48 | News from City blog: "Riverside Hospital is flooded." marked CORROBORATED |
| 50 | News from Anonymous post: "Sports Stadium is full, do not go there." marked DISPUTED |
| 52 | SOS #10: MEDICAL, MEDIUM, 2 people. Cut leg, bleeding has stopped |
| 55 | SOS #11: TRAPPED, HIGH, 2 people. Two people in a stalled car |

## Decisions

| Order | About | Priority | Decision | Sent to |
|---|---|---|---|---|
| 1 | SOS 3 | CRITICAL | Approved | Eastgate Hospital, College Campus |
| 2 | SOS 2 | HIGH | Approved | Riverside Hospital, Town Hall |
| 3 | SOS 6 | HIGH | Approved | Town Hall |
| 4 | SOS 4 | LOW | Rejected |  |
| 5 | reallocation |  | Approved |  |
| 6 | SOS 2 |  | Approved | Hilltop Hospital |
| 7 | disaster assessment |  | Approved |  |
| 8 | SOS 8 | CRITICAL | Approved | Hilltop Hospital, College Campus |
| 9 | SOS 7 | CRITICAL | Approved | Hilltop Hospital |
| 10 | SOS 11 | HIGH | Approved | Sports Stadium |
| 11 | SOS 5 | HIGH | Approved | College Campus |
| 12 | reallocation |  | Approved |  |
| 13 | SOS 10 | HIGH | Approved | Eastgate Hospital, College Campus |
| 14 | SOS 9 | MEDIUM | Approved | Sports Stadium |
| 15 | reallocation |  | Approved |  |
| 16 | SOS 1 | MEDIUM | Approved | College Campus |

## Alerts issued

- Official response to your SOS #3. Boat Team 2 has been sent to you. An ambulance is coming from Eastgate Hospital. A bed is reserved at Eastgate Hospital. 2 place(s) held at College Campus, 7.43 km away. Part of the route is flooded. Wait for the rescue boat, do not cross water on your own.
- Official response to your SOS #2. Boat Team 1 has been sent to you. An ambulance is coming from Riverside Hospital. A bed is reserved at Riverside Hospital. 1 place(s) held at Town Hall, 3.24 km away. Part of the route is flooded. Wait for the rescue boat, do not cross water on your own.
- Official response to your SOS #6. Boat Team 3 has been sent to you. 3 place(s) held at Town Hall, 6.77 km away. Part of the route is flooded. Wait for the rescue boat, do not cross water on your own.
- Official change to your SOS #2. Do not go to Riverside Hospital, it is now in the flood zone. A bed is reserved at Hilltop Hospital instead.
- Official flood alert: severity is now HIGH. Water level 2.6 m, affected radius 2.8 km. Do not travel to: Riverside Hospital, Riverbank School.
- Official response to your SOS #8. Boat Team 1 has been sent to you. An ambulance is coming from Hilltop Hospital. A bed is reserved at Hilltop Hospital. 4 place(s) held at College Campus, 6.53 km away. Part of the route is flooded. Wait for the rescue boat, do not cross water on your own.
- Official response to your SOS #7. Boat Team 2 has been sent to you. An ambulance is coming from Eastgate Hospital. A bed is reserved at Hilltop Hospital.
- Official response to your SOS #11. Boat Team 3 has been sent to you. 2 place(s) held at Sports Stadium, 6.46 km away. Part of the route is flooded. Wait for the rescue boat, do not cross water on your own.
- Official response to your SOS #5. Boat Team 2 has been sent to you. 9 place(s) held at College Campus, 8.87 km away. Part of the route is flooded. Wait for the rescue boat, do not cross water on your own.
- Official response to your SOS #10. Boat Team 2 has been sent to you. An ambulance is coming from Eastgate Hospital. A bed is reserved at Eastgate Hospital. 1 place(s) held at College Campus, 6.65 km away. Part of the route is flooded. Wait for the rescue boat, do not cross water on your own.
- Official response to your SOS #9. Boat Team 1 has been sent to you. 12 place(s) held at Sports Stadium, 7.34 km away. Part of the route is flooded. Wait for the rescue boat, do not cross water on your own.
- Official response to your SOS #1. Boat Team 1 has been sent to you. 4 place(s) held at College Campus, 6.62 km away. Part of the route is flooded. Wait for the rescue boat, do not cross water on your own.

## Audit trail of one SOS

| Time (UTC) | User | Action |
|---|---|---|
| 10:13:53.781 | 3 | SOS_SUBMITTED |
| 10:13:53.813 | system | RECOMMENDATION_CREATED |
| 10:13:53.842 | 1 | RECOMMENDATION_APPROVED |
| 10:13:53.843 | 1 | ALERT_ISSUED |
| 10:13:59.681 | 1 | SOS_RESOLVED |
