# Multi-Agent Disaster Response System

A university prototype of an agentic AI system. A team of AI agents works out how to respond to each request for help, so that the person in charge can decide faster. The agents only recommend. Fixed safety rules check them, and a government official approves or rejects every plan. The people, hospitals and shelters are invented. Do not use it for real emergencies.

## Run it on a Mac (no Docker needed)

1. Install Python 3.13 from [python.org](https://www.python.org/downloads/) if you do not have Python 3.11 or newer.
2. Open Terminal, type `cd ` with a space, drag this folder onto the window and press Return.
3. Run `bash start.sh`. The first run needs the internet and takes a few minutes.
4. Open <http://localhost:8000>.

If you cloned the code from GitHub instead of using the zip, build the website first: `cd frontend && npm install && npm run build`.

| Role | Email | Password |
|---|---|---|
| Government | government@demo.local | demo1234 |
| Medical | medical@demo.local | demo1234 |
| Citizen | citizen@demo.local | demo1234 |
| News | news@demo.local | demo1234 |

These accounts are for a demo on your own computer. Set `DEMO_PASSWORD` before the first run to change the password. To start again with fresh data, stop the app and delete `backend/disaster.db`.

## Turn on the AI agents

Without a key, the app works with its fixed rules only. To let the agents reason with an AI model:

1. Make a free key at [console.groq.com/keys](https://console.groq.com/keys). No bank card is needed.
2. Stop the app with Control+C, then run `bash start.sh key` and paste the key. Nothing shows while you paste. It is saved in the `.env` file on your computer. Never share it or put it on GitHub.
3. The same command checks that the AI models answer. Then run `bash start.sh` again.

What happens with a key:

- The rules make a plan at once. The AI agents then review it in the background, most urgent request first.
- The coordinator agent reads the request and decides which specialists to ask. Each one picks its tools, such as listing teams or finding roads, chooses, and explains why.
- A choice is used only if the rules find it safe: a free team that can reach the place, a dry hospital with a bed, a dry shelter with room. The AI can raise a priority but not lower it.
- **Ask the agents** on the Decisions page answers questions such as "What should I decide first?"

Groq's free plan allowed 100 calls a day for each model in December 2026. The app shares the work between three models. One full test flood makes about 100 calls, so expect two or three full runs a day. After that the rules take over until the limit resets. To use another service, see `.env.example`.

The text of each request goes to the AI service. Names, exact locations, e-mail addresses and phone numbers are left out, but a name typed inside the message would be sent. Use invented requests only.

## Five-minute demo

1. Open two browser tabs. Log in as Government in one and Citizen in the other. Each tab keeps its own login.
2. Government: open **Testing** and press **Start test flood**. This only creates events to respond to. Go back to **Decisions**.
3. Government: read the **Briefing**, then the open decision. It shows what approval will do, what is not covered, what each agent found, and the route on the map.
4. Citizen: click the map and press **Send SOS**. The alerts list stays empty.
5. Government: pick that SOS in the list and press **Approve**. The next most urgent decision opens by itself. The alert appears in the Citizen tab straight away.
6. Government: reject another plan. A reason is required and no alert is sent.
7. Government: open **Audit trail** to see who did what.

## Run it with Docker

`docker compose up --build`, then open <http://localhost:3000>. This uses PostgreSQL with PostGIS. This Docker setup has not been tested yet.

## Outside services (all optional)

The app works fully without them. If one fails, it shows a message and keeps using saved data.

| Service | How to use it | Source |
|---|---|---|
| Rain forecast | Government, **Disasters and shelters**, **Get the latest forecast** | Open-Meteo, no key needed |
| News | Government, **News and alerts**, **Check outside news** | GDACS disaster feed. Set `NEWS_FEEDS` and `NEWS_KEYWORDS` to change it |
| Real roads | Already included. To update them, run `backend/.venv/bin/python scripts/download_roads.py`, then restart | OpenStreetMap, in `backend/data/roads.json` |

Road data © OpenStreetMap contributors, available under the [Open Database Licence](https://www.openstreetmap.org/copyright).

Citizen names, notes and locations are never sent to these three services. The AI service, if you turn it on, gets the request text as described above. The browser does load map pictures from OpenStreetMap.

## Settings

Put these in a `.env` file or set them before starting: `AI_API_KEY`, `AI_PROVIDER`, `AI_MODEL`, `AI_BASE_URL`, `AI_CALLS_PER_MINUTE`, `DATABASE_URL`, `DEMO_PASSWORD`, `RETENTION_DAYS` (30), `NEWS_FEEDS`, `NEWS_KEYWORDS`, `WEATHER_URL`, `ROADS_FILE`.

## Tests

```bash
cd backend && .venv/bin/python -m pip install -r requirements-dev.txt && .venv/bin/python -m pytest
cd frontend && npm install && npm test
backend/.venv/bin/python scripts/run_flood_test.py      # from the main folder, about a minute
```

The last one runs the flood end to end and writes `results/flood_test.md`.

## Where things are

| Folder | What it holds |
|---|---|
| `backend/app/agents` | The AI team (`reasoning.py`), the AI client (`llm.py`), and the rules and tools (`specialists.py`, `coordinator.py`) |
| `backend/app/services/ai_review.py` | Runs the AI team in the background and checks its choices |
| `backend/app/services/workflow.py` | Planning, approval, alerts and the audit trail |
| `backend/app/services/external.py` | Weather and news services |
| `backend/migrations` | Database changes, applied at startup |
| `backend/app/services/scenario.py` | The flood scenario and starting data |
| `backend/app/api/routes.py` | The API and role permissions |
| `frontend/src` | The four dashboards |
| `DESIGN_NOTES.md` | What is built, design guesses, and what is left |
