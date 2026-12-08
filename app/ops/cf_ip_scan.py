"""Find Cloudflare IPs that mainland carriers reach through a nearby edge.

For each candidate IP, Globalping probes on China Telecom / Unicom / Mobile
fetch https://interview.ai4psy.cc/api/support through that IP (SNI and Host
stay interview.ai4psy.cc, so the request goes all the way to the app).
Recorded per probe: the Cloudflare location (from cf-ray), TCP connect time
(about one round trip to the edge) and time to first byte (one round trip
to the app through the tunnel).

Used to choose the per-carrier addresses of interview.genaidbt.top (Aliyun DNS, see README
"Public address"); run it again when a carrier gets slow. Globalping allows 250 probe-tests per hour
per IP address without an account, so test many IPs with few probes first, then the best ones more widely.

usage: python3 app/ops/cf_ip_scan.py <name> <probe spec> <ip> [<ip> ...]
  probe spec: "asn:limit,asn:limit,..." for a fresh probe set, or a
  measurement id to reuse the probes of an earlier run.
  ASNs with probes: Telecom 4134 134768 23650, Unicom 4837 17621 4808, Mobile 9808 56041 56040 56046.
Results go to tmp/cfip/<name>.jsonl, a summary to stdout.
"""
import collections, json, os, statistics, sys, time, urllib.error, urllib.request

API = "https://api.globalping.io/v1/measurements"
CARRIER = {4134: "Telecom", 23650: "Telecom", 134768: "Telecom", 4837: "Unicom", 17621: "Unicom",
           4808: "Unicom", 9929: "Unicom", 9808: "Mobile", 56040: "Mobile", 56041: "Mobile",
           56046: "Mobile", 56047: "Mobile", 24445: "Mobile"}
HOST, PATH = "interview.ai4psy.cc", "/api/support"     # any name of the zone works: Cloudflare serves it on every IP tried
OUT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tmp", "cfip"))


def post(body):
    while True:
        req = urllib.request.Request(API, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)["id"], int(r.headers.get("x-ratelimit-remaining", 999)), int(r.headers.get("x-ratelimit-reset", 0))
        except urllib.error.HTTPError as e:
            if e.code == 429:
                wait = int(e.headers.get("x-ratelimit-reset", 600)) + 5
                print("rate limited, waiting %d s" % wait, flush=True); time.sleep(wait); continue
            raise SystemExit("API error %s: %s" % (e.code, e.read().decode()[:300]))


def get(mid):
    for _ in range(90):
        time.sleep(2)
        with urllib.request.urlopen(API + "/" + mid, timeout=30) as r:
            m = json.load(r)
        if m["status"] != "in-progress":
            return m
    return m


def run(target, locations):
    body = {"type": "http", "target": target, "locations": locations,
            "measurementOptions": {"protocol": "HTTPS", "request": {"method": "GET", "host": HOST, "path": PATH}}}
    mid, left, reset = post(body)
    m = get(mid)
    rows = []
    for r in m["results"]:
        p, res = r["probe"], r["result"]
        t, h = res.get("timings") or {}, res.get("headers") or {}
        ray = h.get("cf-ray", "") if isinstance(h, dict) else ""
        rows.append({"carrier": CARRIER.get(p["asn"], "AS%s" % p["asn"]), "city": p.get("city"), "asn": p["asn"],
                     "colo": ray.split("-")[-1] if ray else None, "code": res.get("statusCode"),
                     "tcp": t.get("tcp"), "fb": t.get("firstByte"), "status": res.get("status")})
    return mid, rows, left, reset


def main():
    if len(sys.argv) < 4:
        raise SystemExit(__doc__)
    name, spec, ips = sys.argv[1], sys.argv[2], sys.argv[3:]
    if ":" in spec:
        locations = [{"asn": int(a), "limit": int(n)} for a, n in (x.split(":") for x in spec.split(","))]
    else:
        locations = spec
    os.makedirs(OUT, exist_ok=True)
    out = open(os.path.join(OUT, "%s.jsonl" % name), "a")
    summary = []
    for ip in ips:
        mid, rows, left, reset = run(ip, locations)
        if isinstance(locations, list):          # keep the same probes for every later IP
            locations = mid
            print("probe set: %s" % mid, flush=True)
        out.write(json.dumps({"ip": ip, "mid": mid, "rows": rows}) + "\n"); out.flush()
        per = collections.defaultdict(list)
        for r in rows:
            per[r["carrier"]].append(r)
        line = [ip]
        for c in ("Telecom", "Unicom", "Mobile"):
            v = per.get(c, [])
            ok = [r for r in v if r["code"] == 200 and r["fb"]]
            colos = "/".join(sorted({r["colo"] or "?" for r in v}))
            fb = "%4d" % statistics.median(r["fb"] for r in ok) if ok else "  - "
            line.append("%s %s fb %s (%d/%d ok)" % (c[:3], colos, fb, len(ok), len(v)))
        print(" | ".join(line), "| left %d" % left, flush=True)
        summary.append(line)
        if left < 15 and ip != ips[-1]:
            print("budget low, waiting %d s for reset" % (reset + 5), flush=True); time.sleep(reset + 5)
    print("done", flush=True)


main()
