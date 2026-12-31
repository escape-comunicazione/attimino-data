"""Genera data/stops.tsv (codice, nome, lat, lon) dal GTFS del Comune di Milano."""
import collections, csv, io, json, os, re, urllib.request, zipfile

URL = "https://dati.comune.milano.it/gtfs.zip"
req = urllib.request.Request(URL, headers={"User-Agent": "atm-attese-build"})
data = urllib.request.urlopen(req, timeout=180).read()
rows, codes = [], {}


def table(z, name):
    with z.open(name) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, "utf-8-sig"))


with zipfile.ZipFile(io.BytesIO(data)) as z:
    for r in table(z, "stops.txt"):
        code = (r.get("stop_code") or r.get("stop_id") or "").strip()
        if code.isdigit():
            codes[r["stop_id"]] = code
            rows.append((code, " ".join(r["stop_name"].split()), r["stop_lat"].strip(), r["stop_lon"].strip()))
    routes, metro = {}, {}
    for r in table(z, "routes.txt"):
        name = r["route_short_name"].strip()
        number = re.fullmatch(r"M?([1-5])", name)
        if r.get("route_type", "").strip() == "1" and number:
            metro[r["route_id"]] = number.group(1)
            name = "-" + number.group(1)  # come il LineCode di GiroMilano
        routes[r["route_id"]] = name
    all_stops = {r["stop_id"]: r for r in table(z, "stops.txt")}
    trips = {r["trip_id"]: routes.get(r["route_id"], "") for r in table(z, "trips.txt")}
    times = collections.defaultdict(list)
    stations, surface = {}, set()
    for r in table(z, "stop_times.txt"):
        stop, line = r["stop_id"], trips.get(r["trip_id"], "")
        if line.startswith("-"):
            s = all_stops[stop]
            stations[(line[1:], "M" + stop)] = (" ".join(s["stop_name"].split()), s["stop_lat"].strip(), s["stop_lon"].strip())
            times[r["trip_id"]].append((int(r["stop_sequence"]), "M" + stop))
        elif stop in codes:
            surface.add(codes[stop])
            times[r["trip_id"]].append((int(r["stop_sequence"]), codes[stop]))
    metro_only = {codes[s] for s in codes if ("M" + s) in {c for _, c in stations}} - surface
    rows = [r for r in rows if r[0] not in metro_only]

    # Orari metro: partenze per linea, stazione e direzione, divise per calendario.
    def minutes(value):
        h, m, _ = value.split(":")
        return int(h) * 60 + int(m)

    info = {r["trip_id"]: (r.get("service_id", ""), r.get("direction_id", "0")) for r in table(z, "trips.txt")}
    metro_times = collections.defaultdict(list)
    for r in table(z, "stop_times.txt"):
        if trips.get(r["trip_id"], "").startswith("-"):
            metro_times[r["trip_id"]].append((int(r["stop_sequence"]), "M" + r["stop_id"],
                                              minutes(r["departure_time"] or r["arrival_time"])))
    names = set(z.namelist())
    frequencies = collections.defaultdict(list)
    if "frequencies.txt" in names:
        for r in table(z, "frequencies.txt"):
            frequencies[r["trip_id"]].append((minutes(r["start_time"]), minutes(r["end_time"]), int(r["headway_secs"]) / 60))
    calendar, exceptions = {}, collections.defaultdict(dict)
    days = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
    if "calendar.txt" in names:
        for r in table(z, "calendar.txt"):
            calendar[r["service_id"]] = ["".join(r[d] for d in days), r["start_date"], r["end_date"]]
    if "calendar_dates.txt" in names:
        for r in table(z, "calendar_dates.txt"):
            exceptions[r["date"]][r["service_id"]] = int(r["exception_type"])

termini, departures = [], {}
# Il GTFS del Comune lascia vuoto direction_id: la direzione è 0 per il capolinea in ordine alfabetico, 1 per l'altro.
ends = collections.defaultdict(set)
for trip, seq in metro_times.items():
    ends[trips[trip]].add(stations[(trips[trip][1:], max(seq)[1])][0])
for trip, seq in metro_times.items():
    seq.sort()
    service, direction = info[trip]
    last = stations[(trips[trip][1:], seq[-1][1])][0]
    if not direction:
        direction = "0" if last == min(ends[trips[trip]]) else "1"
    if last not in termini:
        termini.append(last)
    for _, code, when in seq[:-1]:
        key = "|".join((trips[trip], code, direction))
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
os.makedirs("data", exist_ok=True)
with open("data/orari.json", "w", encoding="utf-8") as out:
    out.write(json.dumps({
        "termini": termini,
        "calendario": {k: v for k, v in calendar.items() if k in used_services},
        "eccezioni": {d: {k: t for k, t in v.items() if k in used_services} for d, v in exceptions.items()},
        "partenze": {k: {s: sorted(v) for s, v in by.items()} for k, by in departures.items()},
    }, ensure_ascii=False, separators=(",", ":")))
print("orari metro: partenze", sum(len(v) for by in departures.values() for v in by.values()),
      "frequenze", len(frequencies), "calendari", len(used_services),
      "validi fino al", max([v[2] for k, v in calendar.items() if k in used_services] + list(exceptions) or ["?"]))

# Per ogni linea i percorsi distinti, dal più frequente.
patterns = collections.defaultdict(collections.Counter)
for trip, seq in times.items():
    patterns[trips.get(trip, "")][tuple(c for _, c in sorted(seq))] += 1
lines = {name: [list(p) for p, _ in c.most_common()] for name, c in patterns.items() if name}
os.makedirs("data", exist_ok=True)
with open("data/stops.tsv", "w", encoding="utf-8") as out:
    out.writelines("\t".join(r) + "\n" for r in rows)
used = {c for ps in lines.values() for p in ps for c in p}
with open("data/metro.tsv", "w", encoding="utf-8") as out:
    out.writelines("\t".join((line, code) + v) + "\n" for (line, code), v in sorted(stations.items()))
print("stazioni metro:", dict(sorted(collections.Counter(line for line, _ in stations).items())))
for (line, code), v in sorted(stations.items()):
    if "cadorna" in v[0].lower():
        print("controllo metro:", line, code, v[0])
with open("data/lines.json", "w", encoding="utf-8") as out:
    # Posizioni per la mappa: lat, lon di ogni fermata e stazione usata nei percorsi.
    pos = {r[0]: [float(r[2]), float(r[3])] for r in rows if r[0] in used}
    pos.update({c: [float(v[1]), float(v[2])] for (_, c), v in stations.items() if c in used})
    out.write(json.dumps({"stops": {**{r[0]: r[1] for r in rows if r[0] in used}, **{c: v[0] for (_, c), v in stations.items()}}, "lines": lines, "pos": pos},
                                      ensure_ascii=False, separators=(",", ":")))
print("fermate:", len(rows), "linee:", len(lines))
print("controllo linea 64 con 10092:", any("10092" in p for p in lines.get("64", [])))
for r in rows:
    if r[0] in ("10091", "10092"):
        print("controllo:", r)
assert len(rows) > 1000, "elenco fermate troppo corto"
