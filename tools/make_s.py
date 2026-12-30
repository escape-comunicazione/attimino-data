"""Genera data/trenord.js: orari programmati delle linee S, dal GTFS di Trenord.

Il file più recente viene chiesto a Mobility Database (feed mdb-855, Trenord) con il token
MOBILITY_DB_TOKEN, un refresh token salvato come secret del repository. Il link cambia ogni giorno,
per questo non è scritto nel codice.
Per prove locali: TRENORD_GTFS=percorso/del/file.zip (salta l'API).
Se il GTFS non contiene linee S la build si ferma, così non esce un APK senza orari.
"""
import collections, csv, io, json, os, re, urllib.request, zipfile

API = os.environ.get("MOBILITY_API", "https://api.mobilitydatabase.org/v1")
FEED = "mdb-855"


def latest_url():
    refresh = os.environ.get("MOBILITY_DB_TOKEN", "").strip()
    if not refresh:
        raise SystemExit("MOBILITY_DB_TOKEN mancante: il secret non è passato alla build")
    req = urllib.request.Request(f"{API}/tokens", data=json.dumps({"refresh_token": refresh}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        access = json.load(urllib.request.urlopen(req, timeout=60))["access_token"]
    except urllib.error.HTTPError as e:
        # Solo stato e risposta dell'API: il token non viene mai stampato.
        raise SystemExit(f"Mobility Database, scambio token: HTTP {e.code} {e.read()[:300].decode('utf-8', 'replace')}")
    req = urllib.request.Request(f"{API}/gtfs_feeds/{FEED}",
                                 headers={"Authorization": f"Bearer {access}", "Accept": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=60))["latest_dataset"]["hosted_url"]


SOURCE = os.environ.get("TRENORD_GTFS") or latest_url()
if os.path.exists(SOURCE):
    data = open(SOURCE, "rb").read()
else:
    req = urllib.request.Request(SOURCE, headers={"User-Agent": "atm-attese-build"})
    data = urllib.request.urlopen(req, timeout=180).read()


def table(z, name):
    with z.open(name) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, "utf-8-sig"))


def minutes(value):
    h, m, _ = value.strip().split(":")
    return int(h) * 60 + int(m)


with zipfile.ZipFile(io.BytesIO(data)) as z:
    names = set(z.namelist())
    # Solo le linee S: nome breve "S5", "S 5" o simile.
    line_of = {}
    for r in table(z, "routes.txt"):
        name = re.sub(r"\s+", "", r["route_short_name"]).upper()
        if re.fullmatch(r"S\d{1,2}", name):
            line_of[r["route_id"]] = name
    trips = {}
    for r in table(z, "trips.txt"):
        if r["route_id"] in line_of:
            trips[r["trip_id"]] = (line_of[r["route_id"]], r["service_id"], r.get("direction_id", "0") or "0")
    stop_stops = collections.defaultdict(list)
    for r in table(z, "stop_times.txt"):
        if r["trip_id"] in trips:
            stop_stops[r["trip_id"]].append((int(r["stop_sequence"]), r["stop_id"],
                                             minutes(r["departure_time"] or r["arrival_time"])))
    if not stop_stops:
        raise SystemExit("GTFS Trenord: nessuna linea S trovata (routes con nome S<numero>)")

    stop_info = {}
    for r in table(z, "stops.txt"):
        stop_info[r["stop_id"]] = (" ".join(r["stop_name"].split()), r["stop_lat"].strip(), r["stop_lon"].strip())

    frequencies = collections.defaultdict(list)
    if "frequencies.txt" in names:
        for r in table(z, "frequencies.txt"):
            if r["trip_id"] in trips:
                frequencies[r["trip_id"]].append((minutes(r["start_time"]), minutes(r["end_time"]),
                                                  int(r["headway_secs"]) / 60))
    calendar, exceptions = {}, collections.defaultdict(dict)
    days = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
    if "calendar.txt" in names:
        for r in table(z, "calendar.txt"):
            calendar[r["service_id"]] = ["".join(r[d] for d in days), r["start_date"], r["end_date"]]
    if "calendar_dates.txt" in names:
        for r in table(z, "calendar_dates.txt"):
            exceptions[r["date"]][r["service_id"]] = int(r["exception_type"])

termini, departures, used_stops = [], {}, set()
for trip, seq in stop_stops.items():
    seq.sort()
    line, service, direction = trips[trip]
    last = stop_info.get(seq[-1][1], ("?",))[0]
    if last not in termini:
        termini.append(last)
    for _, stop, when in seq[:-1]:
        used_stops.add(stop)
        key = "|".join((line, stop, direction))
        found = departures.setdefault(key, {}).setdefault(service, set())
        if trip in frequencies:
            offset = when - seq[0][2]
            for start, end, step in frequencies[trip]:
                t = start
                while t < end:
                    found.add((int(t) + offset, termini.index(last)))
                    t += step
        else:
            found.add((when, termini.index(last)))

used_services = {s for by in departures.values() for s in by}
partenze = sum(len(v) for by in departures.values() for v in by.values())
if not partenze:
    raise SystemExit("GTFS Trenord: nessuna partenza per le linee S")

os.makedirs("data", exist_ok=True)
with open("data/trenord.json", "w", encoding="utf-8") as out:
    out.write(json.dumps({
        "termini": termini,
        "calendario": {k: v for k, v in calendar.items() if k in used_services},
        "eccezioni": {d: {k: t for k, t in v.items() if k in used_services} for d, v in exceptions.items()},
        "partenze": {k: {s: sorted(v) for s, v in by.items()} for k, by in departures.items()},
        "stops": {s: stop_info[s] for s in used_stops if s in stop_info},
    }, ensure_ascii=False, separators=(",", ":")))
print("linee S:", sorted({k.split("|")[0] for k in departures}),
      "partenze", partenze, "fermate", len(used_stops), "calendari", len(used_services),
      "validi fino al", max([v[2] for k, v in calendar.items() if k in used_services] + list(exceptions) or ["?"]))
