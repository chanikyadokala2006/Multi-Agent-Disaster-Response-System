# Multi-Agent Disaster Response System

A university prototype of an agentic AI system. A team of AI agents works out how to respond to each request for help, so that the person in charge can decide faster. The app watches public sources and records a disaster by itself when one begins. The agents only recommend. Fixed safety rules check them, and a government official approves or rejects every plan. The app starts with invented hospitals, shelters and teams, and you can replace them with your own files. Do not use it for real emergencies. On the screen the app is called **Aegis Command**.

This README describes version 7.

| Version | What it added |
|---|---|
| 7 | Finds floods, cyclones, earthquakes and large fires by itself |
| 6 | New design with light and dark colours, several officials sharing the requests, and replays of Cyclone Hudhud and the Cyclone Gulab floods |
| 5 | Data from files, and the **End test** button |
| 4 | More disaster types, plans that can be changed, public messages, closed roads, supplies, what-if and the situation report |
| 3 | AI agents that explain their advice, and one list of decisions |

## Download and run it

You need these free programs. Install the normal version of each. If you got the project as a zip file, you need only Python.

| Program | What it is for |
|---|---|
| [Git](https://git-scm.com/downloads) | Downloads the code and shares your changes |
| [Python 3.13](https://www.python.org/downloads/) (3.11 or newer works) | Runs the app. On Windows, tick **Add python.exe to PATH** if the installer shows it |
| [Node.js](https://nodejs.org/) (LTS version) | Builds the website |

**On macOS 11, 12 or early 13**, the newest Node.js does not run. Install [Node.js 22](https://nodejs.org/en/download/archive/v22.22.0) instead.

**Git on a Mac:** open Terminal and run `git --version`. If Git is missing, the Mac offers to install it.

### Windows

Open **Command Prompt** from the Start menu and run these lines one at a time:

```bat
git clone https://github.com/chanikyadokala2006/Multi-Agent-Disaster-Response-System.git
cd Multi-Agent-Disaster-Response-System
start.bat
```

In PowerShell, type `.\start.bat` instead of `start.bat`.

### Mac

Open **Terminal** and run these lines one at a time:

```bash
git clone https://github.com/chanikyadokala2006/Multi-Agent-Disaster-Response-System.git
cd Multi-Agent-Disaster-Response-System
bash start.sh
```

### From a zip file

The zip already holds the finished website, so Git and Node.js are not needed.

1. Unpack the zip into a new folder. Do not unpack it over an older version.
2. To keep your data and AI key, stop the old app and copy `backend/disaster.db` and `.env` from the old folder to the same places in the new one. The app updates the old data when it starts. On a Mac, press Command+Shift+. (full stop) in Finder to see `.env`.
3. Windows: open the new folder and double-click `start.bat`. Mac: open Terminal, type `cd` and a space, drag the new folder into the window and press Enter. Then run `bash start.sh`.

### Then, on all of them

The first run needs the internet and takes a few minutes. When the window says so, open <http://localhost:8000> and log in with one of these accounts. Press Control+C in the window to stop the app.

| Role | Email | Password |
|---|---|---|
| Government | government@demo.local | demo1234 |
| Medical | medical@demo.local | demo1234 |
| Citizen | citizen@demo.local | demo1234 |
| News | news@demo.local | demo1234 |

These accounts are for a demo on your own computer. Set `DEMO_PASSWORD` before the first run to change the password. To start again with fresh data, stop the app and delete `backend/disaster.db`.

## How disasters are found

Nobody has to enter a disaster. Every five minutes, while the app runs, it reads four free sources. They need no account and no key.

| Source | What it watches | A disaster is recorded when |
|---|---|---|
| [Open-Meteo](https://open-meteo.com/) | Rain and wind in the city | 115.6 mm of rain in 24 hours, or gusts of 89 km/h |
| [USGS](https://earthquake.usgs.gov/) | Earthquakes within 500 km | The expected shaking in the city is 5 or more on the Mercalli scale |
| [GDACS](https://www.gdacs.org/) | Cyclones and large fires | A cyclone within 300 km and gusts of 62 km/h, or a large fire inside the covered area |
| [NDMA Sachet](https://sachet.ndma.gov.in/) | Official Indian warnings | An orange or red warning, and 64.5 mm of rain or gusts of 62 km/h |

- **False alarms:** one weak sign is only shown as "Watching". After a disaster is recorded, an official presses **Yes, it is real** or **False alarm**. Citizens do not see it, and no alert is sent, before that.
- **Duplicates:** the same event is recorded once. A false alarm stays closed unless the signs get worse, or end and come back.
- **Where it is:** the sources cover the whole city, not single streets. So an official marks the danger area on the map. After three calls for help, the app suggests one.
- **If a source fails,** the page says so and the others go on. Without internet, nothing can be found.

What it cannot find: building fires, small forest fires, a burst dam, a short cloudburst over one area, and an earthquake before it happens. Use **Add it by hand** for those. Sachet is the website of the authority and not a documented service for apps, so it may change. No serious warning for the city has been seen live yet, so that part is only tested with made-up answers.

`results/detection_check.md` shows what the same rules find in the weather of 2010 to 2025: 9 floods and 8 cyclones, among them Hudhud and Gulab.

## Turn on the AI agents

Without a key, the app works with its fixed rules only. To let the agents reason with an AI model:

1. Make a free key at [console.groq.com/keys](https://console.groq.com/keys). No bank card is needed.
2. Stop the app with Control+C, then run `start.bat key` (Windows) or `bash start.sh key` (Mac). Paste the key and press Enter. Nothing shows while you paste. It is saved in the `.env` file on your computer. Never share it or put it on GitHub.
3. The same command checks that the AI models answer. Then start the app again.

What happens with a key:

- The rules make a plan at once. The AI agents then review it in the background, most urgent request first.
- The coordinator agent reads the request and decides which specialists to ask. Each one picks its tools, such as listing teams or finding roads, chooses, and explains why.
- A choice is used only if the rules find it safe: a free team that can reach the place, a hospital with a bed and a shelter with room, both outside the danger zone. The AI can raise a priority but not lower it.
- **Ask the agents** on the Decisions page answers questions such as "What should I decide first?"

Groq's free plan allowed 100 calls a day for each model in December 2026. The app shares the work between three models. One full test flood makes about 100 calls, so expect two or three full runs a day. After that the rules take over until the limit resets. To use another service, see `.env.example`.

The text of each request and public message goes to the AI service. Names, exact locations, e-mail addresses and phone numbers are left out, but a name typed inside the message would be sent. Use invented requests only.

## Share the work between officials

Every official sees every request, the most urgent first. Opening one marks it, for example **Being handled by Ravi**, and nobody else can decide on it for two minutes.

- After a decision, the next free request opens and is marked for you.
- Press **I need more time** to start the two minutes again, or **Put it back** to leave it to someone else. Opening another request also puts the last one back.
- With no decision in two minutes, the request is free for everyone again.

To add an official, log in as `government@demo.local`, which is the admin, and open **Officials**. Give each person their own account, because the marks follow the account. The other person must open the app from the same server. To try it on one computer, log in as the second official in another browser tab.

## Use your own data

Log in as Government and open **Import data**. You can add hospitals, shelters, rescue teams, SOS requests, public messages, news reports, disasters and closed roads from a file.

1. Choose what is in the file. **Which columns can the file have?** lists the columns, and the download button gives you a file to start from.
2. Choose a CSV, Excel (.xlsx), JSON or GeoJSON file of at most 5 MB. The app shows how it understands the file and names every row with a problem. Nothing is saved yet.
3. For hospitals, shelters and teams, choose between updating the list and replacing all of it. Then press the save button. All open plans are worked out again.

| Good to know | |
|---|---|
| Rows in one file | 1000 hospitals, shelters or teams, 500 messages or news reports, 300 requests or closed roads, 20 disasters |
| Missing numbers | They count as 0, and the app says so before you save. A hospital with 0 beds is never recommended, so fill in the numbers |
| Places | Must be inside the dashed line on the map |
| Same file twice | Places with the same name are updated. Requests, messages and reports that are already there are not added again |
| Going back | **Bring the sample data back** restores the invented hospitals, shelters and teams |
| Old .xls files | Save them as .xlsx or CSV first |

The `examples` folder has the names and places of real hospitals and schools in Visakhapatnam, from [OpenStreetMap](https://www.openstreetmap.org/copyright) (© OpenStreetMap contributors, ODbL). The numbers are empty, because OpenStreetMap does not have them. Fill them in before you use the files. A school in the list is not an official shelter.

With an AI key, the text of imported requests, messages and news also goes to the AI service. A large file can use up the free calls of the day. The fixed rules still plan every request.

## Five-minute demo

1. Open two browser tabs. Log in as Government in one and Citizen in the other. Each tab keeps its own login.
2. Government: open **Disasters and roads**. **Automatic detection** shows the live sources and when they were last checked. On a quiet day it says that nothing dangerous is near.
3. Government: open **Testing**, choose Cyclone Hudhud and press **Start test**. The first events show how the app finds the cyclone by itself from the measurements of that time. The test then confirms it and marks the danger area for you. While a test runs, a yellow note says so on every Government page. Go back to **Decisions**.
4. Government: read the **Briefing**, then the open decision. It shows what approval will do, what is not covered, what each agent found, and the route on the map.
5. Citizen: click the map and press **Send SOS**. The alerts list stays empty.
6. Government: pick that SOS in the list and press **Approve**. The next most urgent decision opens by itself. The alert appears in the Citizen tab straight away.
7. Government: open another plan and press **Change this plan** to pick a different team or shelter. Then reject one. A reason is required and no alert is sent.
8. Government: open **Messages** and paste a line such as `5 people stuck on the roof near Town Hall, please help`. The triage agent drafts a request, and you check it.
9. Government: open **Disasters and roads**, close a road, and use **What if it grows?**
10. Government: open **Testing** and press **End test** to stop the events and clear the test at any time.
11. Government: open **Report** for the situation report, and **Audit trail** to see who did what.

### The test scenarios

A test only creates events to respond to. It cannot start while a real request is open.

| Scenario | What it is | Shows the app finding it? |
|---|---|---|
| Cyclone Hudhud, October 2014 | Replay of a real disaster | Yes |
| Cyclone Gulab floods, September 2021 | Replay of a real disaster | Yes |
| Earthquake | Invented | Yes |
| Flood | Invented | No |
| Wildfire | Invented | No |

In the replays, every event is marked real or invented. `REAL_EVENTS.md` lists the facts and their sources.

## What each page does

The Government menu is on the left on a computer, and in a row that scrolls sideways on a phone. The moon button at the top switches to dark colours, and the app remembers the choice.

| Page | What you can do |
|---|---|
| Decisions | Read the briefing, then approve, change or reject each plan. The most urgent is first |
| Messages | Turn SMS, call notes and social media posts into requests, or send them to the news check. The app does not receive messages by itself, so paste them in |
| Requests | See every SOS and mark finished ones as resolved, which frees the team |
| Disasters and roads | See what the app watches and has found, confirm a disaster and mark its danger area, add one by hand, close and open roads, and see what a bigger disaster would do |
| Shelters and supplies | Edit shelter numbers, and see when water, fuel and medical kits run out |
| News and alerts | Check news claims, and download public alerts in the standard CAP format |
| Import data | Add many rows from a file, or bring the sample data back |
| Report | A one-page situation report to print or save |
| Audit trail | See who did what, and when |
| Officials | For the admin only: add officials and remove their access |
| Testing | Start and end a test scenario |
| Medical dashboard | Approved orders for teams and hospitals, hospital numbers, supplies |
| Citizen dashboard | Send an SOS, find a shelter, follow the request and the planned route |
| News dashboard | Read the news reports with the result of their check, and the public alerts |

## Run it with Docker

`docker compose up --build`, then open <http://localhost:3000>. This uses PostgreSQL with PostGIS. This Docker setup has not been tested yet.

## Outside services (all optional)

The app also runs without them, but then it cannot find disasters or news by itself. If one fails, it shows a message and keeps using saved data.

| Service | How to use it | Source |
|---|---|---|
| Automatic detection | Runs by itself. **Check now** on **Disasters and roads** looks at once. The rain forecast comes with it | Open-Meteo, USGS, GDACS and NDMA Sachet, no key needed |
| News | Government, **News and alerts**, **Check outside news** | GDACS disaster feed. Set `NEWS_FEEDS` and `NEWS_KEYWORDS` to change it |
| Real roads | Already included. To update them, run `scripts/download_roads.py` with the Python in `backend/.venv`, then restart | OpenStreetMap, in `backend/data/roads.json` |

Road data © OpenStreetMap contributors, available under the [Open Database Licence](https://www.openstreetmap.org/copyright).

Citizen names, notes and locations are never sent to these services. Detection sends only the position of the city centre. The AI service, if you turn it on, gets the request text as described above. The browser loads map pictures from OpenStreetMap. The font is part of the app.

## Services and software: free, open source and paid

Checked on 31 December 2026, and USGS and NDMA Sachet on 2 January 2027. Prices and limits change, so follow the links before you rely on them.

**The app pays for nothing today.** It runs on your computer and uses only free services and free plans. Groq, Open-Meteo and GitHub also have paid plans.

### Used now: online services

| Service | Used for | Cost | Open source? |
|---|---|---|---|
| [Groq](https://console.groq.com/docs/models) | Runs the AI models. Optional, needs a key | Free plan with daily limits. Paid plans charge for use | The service is not. The models are open: GPT-OSS 120B and 20B, and Qwen3.8 27B (Apache 2.0) |
| [OpenStreetMap](https://www.openstreetmap.org/copyright) | Map pictures, roads, example hospitals and schools | Free, with credit to OpenStreetMap | Open data (ODbL) |
| [Overpass API](https://overpass.private.coffee/) | Downloads new road data, only when you run the script | Free | Yes |
| [Open-Meteo](https://open-meteo.com/en/terms) | Rain and wind, now and forecast | Free for non-commercial use, under 10,000 calls a day. Commercial use is paid | Yes, and the data is CC BY 4.0 |
| [GDACS](https://www.gdacs.org/) | Disaster news, cyclones and large fires | Free | Public feed |
| [USGS](https://earthquake.usgs.gov/fdsnws/event/1/) | Earthquakes | Free | Public data |
| [NDMA Sachet](https://sachet.ndma.gov.in/) | Official warnings in India | Free | Public website |
| [GitHub](https://github.com/pricing) | Stores the code and runs the tests | Free for this public repository | No |

### Used now: open source software (all free)

| Part | Software |
|---|---|
| AI agents | LangGraph |
| Server | Python, FastAPI, Uvicorn, websockets, HTTPX, defusedxml |
| Data | SQLite, SQLAlchemy, Alembic, openpyxl for Excel files. With Docker: PostgreSQL and PostGIS |
| Website | React, TypeScript, Vite, Leaflet, Lucide icons, Public Sans font |
| Tests | pytest, Vitest, Testing Library, jsdom |

### Possible later (not used and not decided)

| What for | Option | Cost | Open source? |
|---|---|---|---|
| More AI calls each day | Groq paid plan with GPT-OSS 120B | Paid. Listed at $0.33 for a million tokens in and $0.71 out | Only the model |
| AI from another company | Google Gemini. The setting `AI_PROVIDER=gemini` exists, but has not been tried with a real key | Has its own limits and prices | No |
| Putting the app online | A rented server, a web address, and Nginx with HTTPS | Server and address are paid. Nginx is free | Nginx is |
| Many records and users | PostgreSQL and PostGIS on that server | Free to run yourself, paid if a company runs it for you | Yes |
| Several server processes | Redis or Valkey, to share live updates. The app needs code changes for this | Free to run yourself | Yes |
| Roads for a larger area | OSRM or GraphHopper | Free to run yourself. GraphHopper also sells a hosted service | Yes |
| Real text messages | An SMS company such as Twilio or MSG91. In India the sender must also [register on a DLT portal](https://productgrowth.in/insights/consumer/sms-dlt-registration-india/) | Paid for each message, plus registration | No |

## Settings

Put these in a `.env` file or set them before starting: `AI_API_KEY`, `AI_PROVIDER`, `AI_MODEL`, `AI_BASE_URL`, `AI_EFFORT`, `AI_CALLS_PER_MINUTE`, `DATABASE_URL`, `DEMO_PASSWORD`, `RETENTION_DAYS` (30), `DETECT_MINUTES` (5, or 0 to turn detection off), `NEWS_FEEDS`, `NEWS_KEYWORDS`, `WEATHER_URL`, `ROADS_FILE`.

## Work on the code

Run the start file once first, because it installs the Python packages. Then use two windows, both opened in the main folder. Changes show up as soon as you save a file.

| | Windows (Command Prompt) | Mac |
|---|---|---|
| Window 1, the server | `cd backend`<br>`.venv\Scripts\python -m uvicorn app.main:app --reload` | `cd backend`<br>`.venv/bin/python -m uvicorn app.main:app --reload` |
| Window 2, the website | `cd frontend`<br>`npm ci`<br>`npm run dev` | `cd frontend`<br>`npm ci`<br>`npm run dev` |

Open <http://localhost:3000> while you work. The page at port 8000 shows the last built website. To update it, for example after `git pull`, run `npm run build` in the `frontend` folder.

### Share your changes

Work on your own branch, so nobody breaks the main version:

```bash
git switch main
git pull
git switch -c my-change
git add .
git commit -m "Say what you changed"
git push -u origin my-change
```

Then open the repository on GitHub and press **Compare & pull request**. You need to be a collaborator to push. The owner can add you under **Settings**, **Collaborators**.

Git ignores `.env`, the database and the installed packages, so your key and test data stay on your computer.

### Tests

| | Windows (Command Prompt) | Mac |
|---|---|---|
| Server | `cd backend`<br>`.venv\Scripts\python -m pip install -r requirements-dev.txt`<br>`.venv\Scripts\python -m pytest` | `cd backend`<br>`.venv/bin/python -m pip install -r requirements-dev.txt`<br>`.venv/bin/python -m pytest` |
| Website | `cd frontend`<br>`npm test` | `cd frontend`<br>`npm test` |
| Whole flood, from the main folder | `backend\.venv\Scripts\python scripts\run_flood_test.py` | `backend/.venv/bin/python scripts/run_flood_test.py` |
| Detection on past weather, from the main folder | `backend\.venv\Scripts\python scripts\check_detection.py` | `backend/.venv/bin/python scripts/check_detection.py` |

The flood test takes about a minute and writes `results/flood_test.md`. The detection check needs the internet and writes `results/detection_check.md`. GitHub also runs the server and website tests on Windows and Mac for every pull request.

## If something goes wrong

| Message or problem | What to do |
|---|---|
| Python 3.11 or newer is needed | Install Python from the link above, close the window, open a new one and try again |
| The website is not built yet | Install Node.js, open a new window and try again |
| `git` or `npm` is not recognized, or command not found | Install that program, then open a new window |
| The port is already in use | Another copy is running. Stop it with Control+C, or use another port: `set PORT=8001` then `start.bat` on Windows, `PORT=8001 bash start.sh` on a Mac |
| The page looks old after `git pull` | Run `npm ci` and `npm run build` in the `frontend` folder |
| You want fresh data | Stop the app and delete `backend/disaster.db` |

## Where things are

| Folder | What it holds |
|---|---|
| `backend/app/agents` | The AI team (`reasoning.py`), the AI client (`llm.py`), and the rules and tools (`specialists.py`, `coordinator.py`) |
| `backend/app/services/ai_review.py` | Runs the AI team in the background and checks its choices |
| `backend/app/services/workflow.py` | Planning, approval, alerts and the audit trail |
| `backend/app/services/claims.py` | Which official is handling which request |
| `backend/app/agents/watch.py`, `backend/app/services/detector.py` | The rules that recognise a disaster, and the sources they read |
| `backend/app/services/external.py` | Weather and news services |
| `backend/migrations` | Database changes, applied at startup |
| `backend/app/services/scenario.py` | Plays the test scenarios. Also the invented scenarios and starting data |
| `backend/app/services/real_events.py`, `REAL_EVENTS.md` | The two replays of real disasters, with their facts and sources |
| `backend/app/agents/triage.py`, `services/messages.py` | Reading public messages |
| `backend/app/services/importer.py` | Reads, checks and saves files |
| `backend/app/services/supplies.py`, `whatif.py`, `report.py`, `cap.py` | Supply forecast, what-if, situation report, alert files |
| `backend/app/api/routes.py` | The API and role permissions |
| `frontend/src` | The website, with a dashboard for each of the four roles |
| `scripts`, `results` | Extra checks, and what they and the tests showed |
| `examples` | Real hospital and school locations to import |
| `DESIGN_NOTES.md` | What is built, design guesses, and what is left |
