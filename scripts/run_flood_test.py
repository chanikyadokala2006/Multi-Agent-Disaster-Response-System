"""Run the simulated flood end to end over HTTP and save evidence in results/.

Starts its own server with a temporary database, so it never touches your demo data.
A scripted official makes the decisions here; in the app only a person can.

    python scripts/run_flood_test.py            (needs backend/requirements-dev.txt)
"""
import asyncio
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["DEMO_PASSWORD"] = "demo1234"
os.environ["DETECT_MINUTES"] = "0"  # a real disaster must not get into the test
os.environ["AI_API_KEY"] = ""  # the test measures the rules, so its results are the same every time
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{Path(tempfile.mkdtemp()).as_posix()}/flood.db"
sys.path.insert(0, str(ROOT / "backend"))

import httpx
import websockets
from sqlalchemy import select

from app.db import SessionLocal, engine
from app.models.tables import Alert, AuditLog, Hospital, Recommendation, Shelter, SOSRequest
from app.services.geo import ROADS, in_flood

PORT = int(os.environ.get("TEST_PORT", 8765))
BASE = f"http://127.0.0.1:{PORT}/api"
STEP_SECONDS = 0.6
LOAD_CLIENTS, LOAD_SECONDS = 20, 20
REJECT_TYPE = "SUPPLIES"  # one planned rejection, to test that path
checks: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    checks.append((name, bool(ok), detail))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}  {detail}")


def client(email: str) -> httpx.Client:
    http = httpx.Client(base_url=BASE, timeout=30, trust_env=False)
    token = http.post("/auth/login", json={"email": email, "password": "demo1234"}).json()["token"]
    http.headers["Authorization"] = f"Bearer {token}"
    return http


def listen(token: str, seen: Counter, ready: threading.Event) -> None:
    async def run():
        async with websockets.connect(f"ws://127.0.0.1:{PORT}/ws", proxy=None) as ws:
            await ws.send(token)
            async for message in ws:
                seen[json.loads(message)["changed"]] += 1
                ready.set()
    try:
        asyncio.run(run())
    except Exception:
        pass  # the server is stopping


def official_turn(gov: httpx.Client, decisions: list, final: bool) -> bool:
    """Make one decision. Returns False when there was nothing to do."""
    zones = gov.get("/situation").json()["disasters"]
    facilities = {f["name"]: (f["lat"], f["lon"]) for kind in ("hospitals", "shelters") for f in gov.get("/situation").json()[kind]}
    sos = {s["id"]: s for s in gov.get("/sos").json()}
    pending = gov.get("/recommendations").json()
    ready = [r for r in pending if not r["content"]["gaps"]]
    if ready:
        rec = ready[0]
        approve = not (rec["kind"] == "SOS_RESPONSE" and sos[rec["sos_request_id"]]["emergency_type"] == REJECT_TYPE)
        res = gov.post(f"/recommendations/{rec['id']}/decision",
                       json={"approve": approve, "note": "" if approve else "Handled by the local ward office"})
        plan = rec["content"]
        targets = [plan[k]["name"] for k in ("hospital", "shelter") if plan.get(k)]
        decisions.append({"recommendation": rec["id"], "kind": rec["kind"], "sos": rec["sos_request_id"], "approved": approve,
                          "http": res.status_code, "priority": plan.get("priority"), "sent_to": targets,
                          "flooded_target": any(in_flood(facilities[t], zones) for t in targets),
                          "minute_order": len(decisions) + 1})
        return True
    out = [s for s in sos.values() if s["status"] == "DISPATCHED"]
    if final and out and any(r["sos_request_id"] for r in pending):  # free a team so waiting requests can be planned
        gov.post(f"/sos/{min(s['id'] for s in out)}/resolve")
        return True
    if final and pending:  # nothing left to free: accept the gap on purpose
        rec = pending[0]
        res = gov.post(f"/recommendations/{rec['id']}/decision", json={"approve": True, "accept_gaps": True, "note": "Gap accepted"})
        decisions.append({"recommendation": rec["id"], "kind": rec["kind"], "sos": rec["sos_request_id"], "approved": True,
                          "http": res.status_code, "priority": rec["content"].get("priority"),
                          "sent_to": [], "flooded_target": False, "accepted_gaps": rec["content"]["gaps"], "minute_order": len(decisions) + 1})
        return res.status_code == 200
    return False


def load_test() -> dict:
    """Ordinary requests from several users at once, against the data the flood left behind."""
    paths = {"government@demo.local": ["/situation", "/recommendations", "/sos", "/audit", "/alerts"],
             "medical@demo.local": ["/situation", "/alerts"], "citizen@demo.local": ["/situation", "/sos", "/alerts"],
             "news@demo.local": ["/news", "/alerts"]}
    emails = list(paths)
    stop = time.monotonic() + LOAD_SECONDS

    def worker(n: int) -> list:
        email, rows, i = emails[n % 4], [], 0
        with closing(client(email)) as http:
            while time.monotonic() < stop:
                path = paths[email][i % len(paths[email])]
                begin = time.perf_counter()
                code = http.get(path).status_code
                rows.append((path, (time.perf_counter() - begin) * 1000, code))
                i += 1
                time.sleep(0.1)
        return rows

    with ThreadPoolExecutor(LOAD_CLIENTS) as pool:
        rows = [r for part in pool.map(worker, range(LOAD_CLIENTS)) for r in part]
    times = sorted(r[1] for r in rows)
    return {"clients": LOAD_CLIENTS, "seconds": LOAD_SECONDS, "requests": len(rows), "errors": sum(r[2] >= 400 for r in rows),
            "median_ms": round(statistics.median(times), 1), "p95_ms": round(times[int(len(times) * 0.95)], 1),
            "max_ms": round(times[-1], 1)}


def main() -> int:
    log = tempfile.TemporaryFile()
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(PORT), "--log-level", "warning"],
                              cwd=ROOT / "backend", stdout=log, stderr=log)
    try:
        for _ in range(100):
            try:
                if httpx.get(BASE + "/health", trust_env=False).status_code == 200:
                    break
            except httpx.TransportError:
                time.sleep(0.2)
        else:
            raise SystemExit("The server did not start")
        started = datetime.now(timezone.utc)
        gov, citizen = client("government@demo.local"), client("citizen@demo.local")
        seen, ready = Counter(), threading.Event()
        threading.Thread(target=listen, args=(gov.headers["Authorization"].split()[1], seen, ready), daemon=True).start()
        ready.wait(5)

        print("Running the flood scenario")
        gov.post("/simulations", json={"seconds_per_step": STEP_SECONDS}).raise_for_status()
        decisions, posted, first_state = [], False, None
        while True:
            run = gov.get("/simulations/latest").json()
            if run["status"] == "RUNNING":
                if len(run["events"]) >= 8 and not posted:  # one request through the public interface as well
                    begin = time.perf_counter()
                    res = citizen.post("/sos", json={"lat": 17.736, "lon": 83.268, "emergency_type": "TRAPPED",
                                                     "severity": "HIGH", "people": 3, "note": "Sent by the demo citizen"})
                    live_sos = {"id": res.json()["id"], "reply_ms": round((time.perf_counter() - begin) * 1000, 1)}
                    posted, first_state = True, len(citizen.get("/alerts").json())
                if len(run["events"]) >= 6:
                    official_turn(gov, decisions, final=False)
                time.sleep(STEP_SECONDS)
            elif not official_turn(gov, decisions, final=True):
                break
        flooded_now = {f["name"] for k in ("hospitals", "shelters") for f in gov.get("/situation").json()[k] if f["flooded"]}
        rejected_twice = gov.post(f"/recommendations/{decisions[0]['recommendation']}/decision", json={"approve": True}).status_code

        with SessionLocal() as db:
            recs = {r.id: r for r in db.scalars(select(Recommendation))}
            alerts, audit = list(db.scalars(select(Alert))), list(db.scalars(select(AuditLog).order_by(AuditLog.id)))
            sos = {s.id: s for s in db.scalars(select(SOSRequest))}
            hospitals, shelters = list(db.scalars(select(Hospital))), list(db.scalars(select(Shelter)))
        sos_plans = [r for r in recs.values() if r.kind == "SOS_RESPONSE" and r.status != "INPUT"]
        to_plan = []
        for s in sos.values():
            first = min((r for r in sos_plans if r.sos_request_id == s.id), key=lambda r: r.id, default=None)
            if first:
                to_plan.append((first.created_at - s.submitted_at).total_seconds() * 1000)
        logged = {(a.action, json.loads(a.details).get("recommendation_id")) for a in audit if a.details.startswith("{")}

        print("Checking the results")
        check("The simulation finished", run["status"] == "FINISHED", f"{len(run['events'])} of {run['total_events']} events")
        check("Every SOS got a recommendation", len(to_plan) == len(sos), f"{len(to_plan)} of {len(sos)}")
        check("Every SOS got a human decision", all(s.status in ("DISPATCHED", "RESOLVED", "REJECTED") for s in sos.values()),
              str(dict(Counter(s.status for s in sos.values()))))
        check("Every alert has an approved recommendation and a named official",
              alerts and all(recs[a.recommendation_id].status == "APPROVED" and a.authorized_by == recs[a.recommendation_id].approved_by
                             for a in alerts), f"{len(alerts)} alerts")
        check("Rejected recommendations produced no alert",
              not {a.recommendation_id for a in alerts} & {r.id for r in recs.values() if r.status == "REJECTED"},
              f"{sum(r.status == 'REJECTED' for r in recs.values())} rejected")
        check("Every decision and alert is in the audit trail",
              all((f"RECOMMENDATION_{r.status}", r.id) in logged for r in recs.values() if r.status in ("APPROVED", "REJECTED"))
              and all(("ALERT_ISSUED", a.recommendation_id) in logged for a in alerts), f"{len(audit)} entries")
        check("Nobody was sent to a flooded hospital or shelter", not any(d["flooded_target"] for d in decisions))
        heading_to = {}
        for r in sorted((r for r in recs.values() if r.status == "APPROVED" and r.sos_request_id), key=lambda r: r.id):
            plan = json.loads(r.content)
            for place in ("hospital", "shelter"):
                if plan.get(place):
                    heading_to[r.sos_request_id, place] = plan[place]["name"]
        risky = [k for k, name in heading_to.items() if name in flooded_now and sos[k[0]].status == "DISPATCHED"]
        check("A place that flooded after approval was replaced", any(r.kind == "REDIRECT" and r.status == "APPROVED" for r in recs.values()))
        check("No open response still points to a place that flooded later", not risky,
              f"{sum(r.kind == 'REDIRECT' and r.status == 'APPROVED' for r in recs.values())} redirects approved")
        check("No shelter over capacity, no negative stock", all(s.occupancy <= s.capacity for s in shelters)
              and all(min(h.available_beds, h.icu_capacity, h.ambulances, h.medical_kits) >= 0 for h in hospitals))
        check("A second decision on the same recommendation was refused", rejected_twice == 409, f"HTTP {rejected_twice}")
        check("The citizen had no alert before approval and one after", first_state == 0
              and any(a.recipient_user_id == sos[live_sos["id"]].user_id for a in alerts))
        check("The official's page received live updates", sum(seen.values()) > 1, str(dict(seen)))

        print(f"Load test: {LOAD_CLIENTS} users for {LOAD_SECONDS} seconds")
        load = load_test()
        check("95% of ordinary requests finished in under 2 seconds", load["p95_ms"] < 2000 and not load["errors"], str(load))

        def commit():
            out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True)
            return out.stdout.strip() or "not a git copy"
        flow = [{"time": a.timestamp.isoformat(), "user_id": a.user_id, "action": a.action, "details": a.details} for a in audit
                if a.details.startswith("{") and (json.loads(a.details).get("sos_request_id") == live_sos["id"]
                or (a.action == "ALERT_ISSUED" and recs[json.loads(a.details)["recommendation_id"]].sos_request_id == live_sos["id"]))]
        result = {"started_utc": started.isoformat(timespec="seconds"), "commit": commit(), "database": engine.dialect.name,
                  "python": platform.python_version(), "roads": ROADS.source, "machine": f"{platform.system()} {platform.machine()}, {os.cpu_count()} cores",
                  "checks": [{"check": n, "passed": ok, "detail": d} for n, ok, d in checks],
                  "sos_reply_ms": live_sos["reply_ms"],
                  "sos_to_recommendation_ms": {"median": round(statistics.median(to_plan), 1), "max": round(max(to_plan), 1)},
                  "sos_plans_replaced_by_replanning": sum(r.status == "SUPERSEDED" for r in sos_plans),
                  "load_test": load, "timeline": [{"minute": e["sim_minute"], "event": e["description"]} for e in run["events"]],
                  "decisions": decisions, "alerts": [a.message for a in alerts], "audit_for_live_sos": flow}
        out = Path(os.environ.get("RESULTS_DIR", ROOT / "results"))
        out.mkdir(exist_ok=True)
        (out / "flood_test.json").write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
        write_report(out / "flood_test.md", result)
        failed = [n for n, ok, _ in checks if not ok]
        print(f"{len(checks) - len(failed)} of {len(checks)} checks passed. Saved {out / 'flood_test.md'}")
        return bool(failed)
    finally:
        server.terminate()
        server.wait(10)
        log.seek(0)
        if text := log.read().decode(errors="replace").strip():
            print("Server messages:\n" + text[-3000:])


def write_report(path: Path, r: dict) -> None:
    load, plan = r["load_test"], r["sos_to_recommendation_ms"]
    lines = ["# Flood scenario test results", "",
             f"Run {r['started_utc']} UTC, commit {r['commit']}, {r['database']}, {r['roads']} roads, Python {r['python']}, {r['machine']}.", "",
             "The places, people and events are simulated. A script played the official's part.", "", "## Checks", "",
             "| Check | Result | Detail |", "|---|---|---|",
             *(f"| {c['check']} | {'Pass' if c['passed'] else 'FAIL'} | {c['detail']} |" for c in r["checks"]), "", "## Timing", "",
             f"- Reply to the citizen after sending an SOS: {r['sos_reply_ms']} ms (one request)",
             f"- SOS saved to first recommendation: median {plan['median']} ms, longest {plan['max']} ms",
             f"- Plans replaced because conditions changed: {r['sos_plans_replaced_by_replanning']}",
             f"- Load test: {load['clients']} users, {load['seconds']} s, {load['requests']} read requests, {load['errors']} errors, "
             f"median {load['median_ms']} ms, 95th percentile {load['p95_ms']} ms, longest {load['max_ms']} ms", "",
             "The server and the test ran on the same machine, so network delay is not included. The agents are rule-based, "
             "so there is no language model delay either.", "", "## Timeline", "", "| Minute | Event |", "|---|---|",
             *(f"| {e['minute']} | {e['event']} |" for e in r["timeline"]), "", "## Decisions", "",
             "| Order | About | Priority | Decision | Sent to |", "|---|---|---|---|---|",
             *(f"| {d['minute_order']} | {'SOS ' + str(d['sos']) if d['sos'] else d['kind'].replace('_', ' ').lower()} | "
               f"{d['priority'] or ''} | {'Approved' if d['approved'] else 'Rejected'}{' with a gap' if d.get('accepted_gaps') else ''} | "
               f"{', '.join(d['sent_to'])} |" for d in r["decisions"]), "", "## Alerts issued", "", *(f"- {a}" for a in r["alerts"]), "",
             "## Audit trail of one SOS", "", "| Time (UTC) | User | Action |", "|---|---|---|",
             *(f"| {a['time'][11:23]} | {a['user_id'] or 'system'} | {a['action']} |" for a in r["audit_for_live_sos"]), ""]
    path.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
