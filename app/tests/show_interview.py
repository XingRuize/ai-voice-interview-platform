"""Print an interview as the admin API returns it (logs in as test_admin).  usage: python app/tests/show_interview.py <username>"""
import json, sys, urllib.request, http.cookiejar
PROJ = "/SMIIPdata3/lh449/full_duoplex"; BASE = "http://127.0.0.1:18100"
pw = next(l.split("\t")[2].strip() for l in open(PROJ + "/data/db/test_accounts.txt", encoding="utf-8") if l.split("\t")[1] == "test_admin")
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
def get(path, body=None):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None, headers={"Content-Type": "application/json"})
    return json.load(op.open(req))
get("/api/login", {"username": "test_admin", "password": pw})
p = next(x for x in get("/api/admin/participants") if x["username"] == sys.argv[1])
d = get("/api/admin/interviews/%d" % p["interview_id"])
print("status=%s current_item=%s name=%s sessions=%d incidents=%d" % (d["status"], d["current_item"], d["preferred_name"], len(d["sessions"]), len(d["incidents"])))
print("summary:", (d["summary"] or "")[:400])
for s in d["sessions"]:
    print("\n== session %d  %s  items %s-%s  %.0fs  audio=%s" % (s["id"], s["end_reason"], s["start_item"], s["end_item"], s["duration_s"] or 0, s["has_audio"]))
    for t in s["turns"]:
        print("  %6.1f %-4s [%s] %s" % (t["t_start"], "P" if t["speaker"] == "participant" else "I", t["item"], t["text"]))
for x in d["incidents"]:
    print("\nINCIDENT", x["level"], x["category"], x["action"], "emailed=%s err=%s" % (x["emailed"], x["email_error"]), "|", x["reason"], "|", x["trigger_text"])
