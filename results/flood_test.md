# Flood scenario test results

Run 2026-12-30T11:31:59+00:00 UTC, commit 2750544, sqlite, OpenStreetMap roads, Python 3.13.18, Linux x86_64, 4 cores.

The places, people and events are simulated. A script played the official's part.

## Checks

| Check | Result | Detail |
|---|---|---|
| The simulation finished | Pass | 18 of 18 events |
| Every SOS got a recommendation | Pass | 11 of 11 |
| Every SOS got a human decision | Pass | {'DISPATCHED': 3, 'RESOLVED': 7, 'REJECTED': 1} |
| Every alert has an approved recommendation and a named official | Pass | 14 alerts |
| Rejected recommendations produced no alert | Pass | 1 rejected |
| Every decision and alert is in the audit trail | Pass | 142 entries |
| Nobody was sent to a flooded hospital or shelter | Pass |  |
| A place that flooded after approval was replaced | Pass |  |
| No open response still points to a place that flooded later | Pass | 1 redirects approved |
| No shelter over capacity, no negative stock | Pass |  |
| A second decision on the same recommendation was refused | Pass | HTTP 409 |
| The citizen had no alert before approval and one after | Pass |  |
| The official's page received live updates | Pass | {'everything': 45, 'sos': 11, 'recommendations': 11} |
| 95% of ordinary requests finished in under 2 seconds | Pass | {'clients': 20, 'seconds': 20, 'requests': 3632, 'errors': 0, 'median_ms': 5.0, 'p95_ms': 28.0, 'max_ms': 220.0} |

## Timing

- Reply to the citizen after sending an SOS: 5.5 ms (one request)
- SOS saved to first recommendation: median 81.4 ms, longest 176.3 ms
- Plans replaced because conditions changed: 58
- Load test: 20 users, 20 s, 3632 read requests, 0 errors, median 5.0 ms, 95th percentile 28.0 ms, longest 220.0 ms

The server and the test ran on the same machine, so network delay is not included. The agents are rule-based, so there is no language model delay either.

## Timeline

| Minute | Event |
|---|---|
| 0 | Flood begins: 0.8 m of water, radius 1.2 km |
| 5 | SOS #1: EVACUATION, MEDIUM, 4 people. Water entering the ground floor |
| 8 | SOS #2: MEDICAL, HIGH, 2 people. Elderly person with breathing trouble |
| 10 | News from District Control Room: "Water level is 0.8 m near the river bridge." marked CORROBORATED |
| 15 | SOS #3: TRAPPED, CRITICAL, 3 people. Family on a roof, one person injured |
| 18 | SOS #4: SUPPLIES, LOW, 6 people. Need drinking water and first aid |
| 25 | The danger zone grows: 1.9 m of water, radius 2.0 km |
| 28 | SOS #5: EVACUATION, HIGH, 9 people. School shelter is taking in water |
| 30 | News from Local social media: "The dam broke, water is 5 m deep across the city!" marked DISPUTED |
| 32 | SOS #7: MEDICAL, CRITICAL, 1 people. Heart patient, road is blocked |
| 35 | Eastgate Hospital reports available beds 1, icu capacity 0, ambulances 1 |
| 40 | The danger zone grows: 2.6 m of water, radius 2.8 km |
| 42 | SOS #8: TRAPPED, CRITICAL, 5 people. Bus stuck in flood water |
| 45 | SOS #9: EVACUATION, MEDIUM, 12 people. Apartment block without power |
| 48 | News from City blog: "Riverside Hospital is flooded." marked CORROBORATED |
| 50 | News from Anonymous post: "Sports Stadium is full, do not go there." marked DISPUTED |
| 52 | SOS #10: MEDICAL, MEDIUM, 2 people. Cut leg, bleeding has stopped |
| 55 | SOS #11: TRAPPED, HIGH, 2 people. Two people in a stalled car |

## Decisions

| Order | About | Priority | Decision | Sent to |
|---|---|---|---|---|
| 1 | SOS 3 | CRITICAL | Approved | Eastgate Hospital, Town Hall |
| 2 | SOS 2 | HIGH | Approved | Riverside Hospital, Town Hall |
| 3 | SOS 5 | HIGH | Approved | Sports Stadium |
| 4 | SOS 4 | LOW | Rejected |  |
| 5 | reallocation |  | Approved |  |
| 6 | SOS 2 |  | Approved | Eastgate Hospital |
| 7 | disaster assessment |  | Approved |  |
| 8 | disaster assessment |  | Approved |  |
| 9 | SOS 8 | CRITICAL | Approved | Hilltop Hospital, College Campus |
| 10 | disaster assessment |  | Approved |  |
| 11 | SOS 7 | CRITICAL | Approved | Hilltop Hospital |
| 12 | SOS 11 | HIGH | Approved | Town Hall |
| 13 | SOS 6 | HIGH | Approved | Town Hall |
| 14 | restock |  | Approved |  |
| 15 | reallocation |  | Approved |  |
| 16 | SOS 10 | HIGH | Approved | Hilltop Hospital, Sports Stadium |
| 17 | SOS 9 | MEDIUM | Approved | Sports Stadium |
| 18 | SOS 1 | MEDIUM | Approved | Sports Stadium |

## Alerts issued

- Official response to your SOS #3. Boat Team 2 has been sent to you. An ambulance is coming from Eastgate Hospital. A bed is reserved at Eastgate Hospital. 2 place(s) held at Town Hall, 6.23 km away. Part of the route is flooded. Wait for the rescue boat, do not cross water on your own.
- Official response to your SOS #2. Boat Team 1 has been sent to you. An ambulance is coming from Riverside Hospital. A bed is reserved at Riverside Hospital. 1 place(s) held at Town Hall, 3.24 km away. Part of the route is flooded. Wait for the rescue boat, do not cross water on your own.
- Official response to your SOS #5. Boat Team 3 has been sent to you. 9 place(s) held at Sports Stadium, 6.09 km away. Part of the route is flooded. Wait for the rescue boat, do not cross water on your own.
- Official change to your SOS #2. Do not go to Riverside Hospital, it is now in the danger zone. A bed is reserved at Eastgate Hospital instead.
- Official flood alert: severity is now HIGH. Water level 2.6 m, affected radius 2.8 km. Do not travel to: Riverside Hospital, Riverbank School.
- Official flood alert: severity is now CRITICAL. Water level 2.6 m, affected radius 2.8 km. Do not travel to: Riverside Hospital, Riverbank School.
- Official response to your SOS #8. Boat Team 1 has been sent to you. An ambulance is coming from Hilltop Hospital. A bed is reserved at Hilltop Hospital. 4 place(s) held at College Campus, 3.97 km away. Part of the route is flooded. Wait for the rescue boat, do not cross water on your own.
- Official flood alert: severity is now HIGH. Water level 2.6 m, affected radius 2.8 km. Do not travel to: Riverside Hospital, Riverbank School.
- Official response to your SOS #7. Boat Team 2 has been sent to you. An ambulance is coming from Eastgate Hospital. A bed is reserved at Hilltop Hospital.
- Official response to your SOS #11. Boat Team 3 has been sent to you. 2 place(s) held at Town Hall, 2.49 km away. Part of the route is flooded. Wait for the rescue boat, do not cross water on your own.
- Official response to your SOS #6. Boat Team 2 has been sent to you. 3 place(s) held at Town Hall, 5.29 km away. Part of the route is flooded. Wait for the rescue boat, do not cross water on your own.
- Official response to your SOS #10. Boat Team 2 has been sent to you. An ambulance is coming from Hilltop Hospital. A bed is reserved at Hilltop Hospital. 1 place(s) held at Sports Stadium, 7.3 km away. Part of the route is flooded. Wait for the rescue boat, do not cross water on your own.
- Official response to your SOS #9. Boat Team 1 has been sent to you. 12 place(s) held at Sports Stadium, 5.55 km away. Part of the route is flooded. Wait for the rescue boat, do not cross water on your own.
- Official response to your SOS #1. Boat Team 1 has been sent to you. 4 place(s) held at Sports Stadium, 6.03 km away. Part of the route is flooded. Wait for the rescue boat, do not cross water on your own.

## Audit trail of one SOS

| Time (UTC) | User | Action |
|---|---|---|
| 11:32:04.941 | 3 | SOS_SUBMITTED |
| 11:32:05.023 | system | RECOMMENDATION_CREATED |
| 11:32:07.006 | system | RECOMMENDATION_REPLACED |
| 11:32:11.886 | system | RECOMMENDATION_REPLACED |
| 11:32:11.969 | system | RECOMMENDATION_REPLACED |
| 11:32:12.117 | system | RECOMMENDATION_REPLACED |
| 11:32:12.197 | system | RECOMMENDATION_REPLACED |
| 11:32:12.267 | system | RECOMMENDATION_REPLACED |
| 11:32:12.336 | system | RECOMMENDATION_REPLACED |
| 11:32:12.511 | system | RECOMMENDATION_REPLACED |
| 11:32:12.564 | 1 | RECOMMENDATION_APPROVED |
| 11:32:12.564 | 1 | ALERT_ISSUED |
| 11:32:12.733 | 1 | SOS_RESOLVED |
