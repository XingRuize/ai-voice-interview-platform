"""Keep this project at MAX_GPUS GPUs.
Every minute: a GPU counts as ours if any lh449 process runs on it. If we have fewer than MAX_GPUS, hold an idle GPU
(no processes and <500 MiB used for IDLE_MIN consecutive minutes) with gpu_hold.py.
Never touches GPUs that run other users' processes.
To put a model on a held GPU:  python3 gpu_guard.py release <index>   (stops the hold; the guard then skips that GPU for 30 min so
the model can start there; once our model runs on it, it counts as ours)."""
import subprocess, time, os, sys, json, pwd
PROJ = "/SMIIPdata3/lh449/full_duoplex"; RUN = f"{PROJ}/run"; LOG = f"{PROJ}/logs/gpu_guard.log"
MAX_GPUS, IDLE_MIN, HOLD_GIB = 2, 10, 40
ME = pwd.getpwuid(os.getuid()).pw_name

def log(m):
    with open(LOG, "a") as f: f.write(time.strftime("%F %T ") + m + "\n")

def q(args):
    out = subprocess.run(["nvidia-smi", f"--query-{args}", "--format=csv,noheader,nounits"], capture_output=True, text=True).stdout
    return [l.split(", ") for l in out.strip().splitlines() if l]

def snapshot():
    gpus = {r[1]: {"idx": int(r[0]), "bus": r[1], "used": int(r[2]), "users": set()} for r in q("gpu=index,pci.bus_id,memory.used")}
    for bus, pid in q("compute-apps=gpu_bus_id,pid"):
        try: u = pwd.getpwuid(os.stat(f"/proc/{pid}").st_uid).pw_name
        except Exception: u = "?"          # process of another user we cannot see: treat as busy
        if bus in gpus: gpus[bus]["users"].add(u)
    return sorted(gpus.values(), key=lambda g: g["idx"])

def holder_pid(i):
    """pid of the live hold process on GPU i, else None (an exited, not yet reaped process does not count)."""
    try:
        p = int(open(f"{RUN}/gpu_hold_{i}.pid").read())
        if open(f"/proc/{p}/stat").read().rsplit(")", 1)[1].split()[0] in ("Z", "X"): return None
        return p
    except Exception: return None

if len(sys.argv) == 3 and sys.argv[1] == "release":
    i = int(sys.argv[2]); open(f"{RUN}/release_{i}", "w").write(str(time.time())); p = holder_pid(i)
    if p: os.kill(p, 15); time.sleep(2); print(f"released hold on GPU {i}"); log(f"released GPU {i} for use")
    else: print(f"no hold on GPU {i}")
    sys.exit()

idle_since, children = {}, {}
log("guard started")
while True:
    try:
        for i, c in list(children.items()):          # reap hold processes that have exited (released or failed)
            if c.poll() is not None: children.pop(i); log(f"hold on GPU {i} ended (exit {c.returncode})")
        gs = snapshot(); now = time.time()
        ours = [g for g in gs if ME in g["users"]]
        for g in gs:
            if not g["users"] and g["used"] < 500: idle_since.setdefault(g["idx"], now)
            else: idle_since.pop(g["idx"], None)
        for g in gs:
            if len(ours) >= MAX_GPUS: break
            i = g["idx"]; rel = f"{RUN}/release_{i}"
            if os.path.exists(rel) and now - os.path.getmtime(rel) < 1800: continue
            need = IDLE_MIN * 60 - 5                     # a GPU must be idle this long before we take it, even right after a restart
            if i in idle_since and now - idle_since[i] >= need and not holder_pid(i):
                p = subprocess.Popen([sys.executable, f"{PROJ}/tools/gpu_hold.py", g["bus"], str(HOLD_GIB)],
                                     stdout=open(f"{PROJ}/logs/gpu_hold_{i}.log", "a"), stderr=subprocess.STDOUT, start_new_session=True)
                open(f"{RUN}/gpu_hold_{i}.pid", "w").write(str(p.pid)); children[i] = p; ours.append(g); log(f"holding GPU {i} ({g['bus']}) pid {p.pid}")
        with open(f"{RUN}/gpu_status.json", "w") as f: json.dump([{**g, "users": sorted(g["users"])} for g in gs], f)
    except Exception as e: log(f"error: {e!r}")
    time.sleep(60)
