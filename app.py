import csv
import json
import os
import re
import requests
from datetime import datetime, timedelta
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv

load_dotenv()

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Data")

class TripRequest(BaseModel):
    question: str
    search: bool = False

def load_venues():
    venues = {}
    venues_dir = os.path.join(DATA_DIR, "Venues")
    for fname in sorted(os.listdir(venues_dir)):
        if not fname.endswith(".txt"):
            continue
        with open(os.path.join(venues_dir, fname), "r", encoding="utf-8") as f:
            text = f.read()

        vid_m = re.search(r"ID:\s*(\d+)", text, re.I)
        name_m = re.search(r"Name:\s*(.+)", text, re.I)
        type_m = re.search(r"Type:\s*(.+)", text, re.I)
        hours_m = re.search(r"Hours:\s*(.+)", text, re.I)
        fee_m = re.search(r"Fee\s*:\s*(\d+)", text, re.I)
        dur_m = re.search(r"Visit duration\s*:\s*(\d+)", text, re.I)

        vid = vid_m.group(1).zfill(2) if vid_m else fname[:2]
        hours_str = hours_m.group(1).strip() if hours_m else "09:00am to 05:00pm"
        times = re.findall(r"(\d{1,2}:\d{2}\s*[ap]m)", hours_str, re.I)
        open_t = (
            datetime.strptime(times[0].replace(" ", "").lower(), "%I:%M%p").time()
            if len(times) >= 1
            else datetime.strptime("09:00", "%H:%M").time()
        )
        close_t = (
            datetime.strptime(times[1].replace(" ", "").lower(), "%I:%M%p").time()
            if len(times) >= 2
            else datetime.strptime("17:00", "%H:%M").time()
        )

        venues[vid] = {
            "id": vid,
            "source_file": fname,
            "name": name_m.group(1).strip() if name_m else fname,
            "type": type_m.group(1).strip().lower() if type_m else "outdoor",
            "hours_raw": hours_str,
            "open_time": open_t,
            "close_time": close_t,
            "fee_pkr": int(fee_m.group(1)) if fee_m else 0,
            "duration_min": int(dur_m.group(1)) if dur_m else 60,
        }
    return venues

def load_matrix():
    matrix = {}
    csv_path = os.path.join(DATA_DIR, "TABLE.csv")
    with open(csv_path, "r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            a = row["From"].strip().zfill(2)
            b = row["To"].strip().zfill(2)
            info = {
                "cost_pkr": int(row["Cost_PKR"]),
                "travel_min": int(row["Travel_Time"]),
            }
            matrix[(a, b)] = info
            matrix[(b, a)] = info
    return matrix

def check_route(route_ids, venues, matrix, plan):
    if not route_ids:
        return None, "No route proposed."

    day = plan.get("day_of_week", plan.get("day", "Saturday")).lower()
    start_dt = datetime.strptime(plan.get("start_time", "10:00"), "%H:%M")
    end_dt = datetime.strptime(plan.get("end_time", "14:00"), "%H:%M")
    max_budget = int(plan.get("max_budget_pkr", 2000))
    need_indoor = bool(plan.get("require_indoor", False))

    curr_dt = start_dt
    total_cost = 0
    total_travel = 0
    has_indoor = False
    stops = []
    used_cards = []

    for idx, raw_id in enumerate(route_ids):
        vid = str(raw_id).strip().zfill(2)
        if vid not in venues:
            return None, f"Venue {vid} was not found in saved files."
        v = venues[vid]

        if f"closed {day}" in v["hours_raw"].lower() or f"closed on {day}" in v["hours_raw"].lower():
            return None, f"{v['name']} is listed as closed on {day.title()} in saved notes."

        leg_travel = 0
        leg_cost = 0
        if idx > 0:
            prev_id = str(route_ids[idx - 1]).strip().zfill(2)
            leg = matrix.get((prev_id, vid))
            if not leg:
                return None, f"Missing travel estimate between {prev_id} and {vid}."
            leg_travel = leg["travel_min"]
            leg_cost = leg["cost_pkr"]
            curr_dt += timedelta(minutes=leg_travel)
            total_travel += leg_travel
            total_cost += leg_cost

        arrive_dt = curr_dt
        depart_dt = arrive_dt + timedelta(minutes=v["duration_min"])

        if arrive_dt.time() < v["open_time"] or depart_dt.time() > v["close_time"]:
            return None, f"{v['name']} ({v['hours_raw']}) is closed during {arrive_dt.strftime('%H:%M')}-{depart_dt.strftime('%H:%M')}."

        total_cost += v["fee_pkr"]
        if "indoor" in v["type"]:
            has_indoor = True

        stops.append({
            "name": v["name"],
            "type": v["type"],
            "arrival": arrive_dt.strftime("%H:%M"),
            "departure": depart_dt.strftime("%H:%M"),
            "travel_from_prev_min": leg_travel,
            "leg_travel_cost_pkr": leg_cost,
            "ticket_fee_pkr": v["fee_pkr"],
        })
        used_cards.append(v["source_file"])
        curr_dt = depart_dt

    if depart_dt > end_dt:
        return None, f"Schedule finishes at {depart_dt.strftime('%H:%M')}, past your end time of {end_dt.strftime('%H:%M')}."
    if total_cost > max_budget:
        return None, f"Estimated total PKR {total_cost} goes over your budget of PKR {max_budget}."
    if need_indoor and not has_indoor:
        return None, "Candidate route does not include an indoor venue."

    return {
        "status": "valid",
        "disclaimer": "Schedule calculated from saved venue notes and travel estimates.",
        "stops": stops,
        "total_travel_minutes": total_travel,
        "total_estimated_cost_pkr": total_cost,
        "venue_cards_used": list(dict.fromkeys(used_cards)),
    }, None

def run_exa_search(query: str):
    key = os.getenv("EXA_API_KEY", "").strip()
    if not key:
        return {"enabled": True, "error": "EXA_API_KEY not found in .env; displaying saved schedule only.", "results": []}
    try:
        r = requests.post(
            "https://api."+"exa.ai/search",
            headers={"x-api-key": key, "Content-Type": "application/json"},
            json={"query": query, "type": "lite", "numResults": 3, "contents": {"highlights": True}},
            timeout=12,
        )
        r.raise_for_status()
        items = []
        for item in r.json().get("results", []):
            hl = item.get("highlights") or []
            items.append({
                "title": item.get("title", "Official Source"),
                "url": item.get("url", ""),
                "excerpt": hl[0] if hl else item.get("text", "")[:240],
            })
        return {"enabled": True, "results": items}
    except Exception as e:
        return {"enabled": True, "error": f"Live web check unavailable ({e}); showing saved schedule.", "results": []}

@app.post("/api/plan")
def plan_trip(req: TripRequest):
    url = f"{os.getenv('LANGFLOW_URL', 'http://127.0.0.1:7860').strip()}/api/v1/run/{os.getenv('LANGFLOW_FLOW_ID', '').strip()}?stream=false"
    headers = {"x-api-key": os.getenv("LANGFLOW_API_KEY", "").strip(), "Content-Type": "application/json"}
    payload = {"input_value": req.question, "input_type": "chat", "output_type": "chat"}

    try:
        res = requests.post(url, headers=headers, json=payload, timeout=30)
        res.raise_for_status()
        raw_text = res.json()["outputs"][0]["outputs"][0]["results"]["message"]["text"]
        clean_json = re.sub(r"^```json|```$", "", raw_text.strip(), flags=re.M).strip()
        plan = json.loads(clean_json)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Langflow connection error: {e}")

    venues = load_venues()
    matrix = load_matrix()
    chosen = None
    reasons = []

    for idx, route in enumerate(plan.get("candidate_routes", [])[:2], start=1):
        valid, err = check_route(route, venues, matrix, plan)
        if valid:
            chosen = valid
            break
        reasons.append(f"Option {idx} ({' -> '.join(route)}): {err}")

    if not chosen:
        chosen = {
            "status": "no_valid_route",
            "message": "Neither suggested route satisfied all constraints.",
            "reasons": reasons,
        }

    web_info = {"enabled": False, "results": []}
    if req.search:
        q = plan.get("search_query") or "Lahore Museum Punjab visiting hours first Monday closure"
        web_info = run_exa_search(q)

    return {"itinerary": chosen, "web_search": web_info}