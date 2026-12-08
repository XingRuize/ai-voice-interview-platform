"""Offline: where microphone frames land in participant.pcm (Recorder.participant).
  A. capture times, a network stall of 3 s then a burst: the track is exactly as captured (no silence inserted, nothing shifted)
  B. capture times, a real 2 s gap in the capture (browser audio suspended): 2 s of silence there, the rest in place
  C. no capture times (pages from before 2026-12-08), the same stall: silence is inserted and what follows is shifted (old
     behaviour, kept for such pages)
usage: python app/tests/unit_recorder.py"""
import os, shutil, sys, tempfile
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from server import recorder        # noqa: E402

FR, SR = 1600, 16000
FAILS = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (("  " + str(detail)) if detail != "" else ""), flush=True)
    if not ok: FAILS.append(name)


def run(arrivals, caps):
    """Feed 100 frames (frame k holds the value k + 1) at the given arrival times; returns the track and the start times."""
    d = tempfile.mkdtemp(dir=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tmp"))
    try:
        r = recorder.Recorder(d); now = [0.0]; r.now = lambda: now[0]
        ats = []
        for k, (a, c) in enumerate(zip(arrivals, caps)):
            now[0] = a; ats.append(r.participant(np.full(FR, k + 1, "<i2").tobytes(), c))
        r.flush()
        x = np.fromfile(os.path.join(d, "participant.pcm"), "<i2")
        for f in (r.fp, r.fi, r.fe): f.close()
        return x, ats
    finally:
        shutil.rmtree(d, ignore_errors=True)


def first(x, k):                     # where frame k starts in the track (s)
    i = np.flatnonzero(x == k + 1); return i[0] / SR if i.size else None


cap = [10.0 + (k + 1) * 0.1 for k in range(100)]                  # browser page clock, any zero
normal = [c - 10.0 + 2.0 for c in cap]                              # first frame arrives 2.1 s into the recording
stall = [a if not 30 <= k < 60 else normal[60] for k, a in enumerate(normal)]   # frames 30-59 held 3 s, then a burst

x, ats = run(stall, cap)
check("A: track = 2.0 s before the first frame, then the 100 frames back to back", len(x) == (20 + 100) * FR and first(x, 0) == 2.0,
      "%.2f s" % (len(x) / SR))
check("A: frames after the stall where they were captured", all(abs(first(x, k) - (2.0 + 0.1 * k)) < 1e-6 for k in (29, 30, 59, 60, 99)),
      [first(x, k) for k in (29, 30, 59, 60, 99)])
check("A: start times returned = positions in the track", all(abs(ats[k] - first(x, k)) < 1e-6 for k in range(100)))

gap_cap = [c + (2.0 if k >= 50 else 0.0) for k, c in enumerate(cap)]
x, ats = run([c - 10.0 + 2.0 for c in gap_cap], gap_cap)
check("B: a 2 s gap in the capture is kept as 2 s of silence", abs(first(x, 50) - (2.0 + 5.0 + 2.0)) < 1e-6 and abs(first(x, 49) - 6.9) < 1e-6,
      (first(x, 49), first(x, 50)))
check("B: the gap is silent", not x[int(7.0 * SR):int(9.0 * SR)].any())

x, ats = run(stall, [None] * 100)
check("C: without capture times the stall inserts silence and shifts what follows", first(x, 30) > 2.0 + 3.0 + 2.0 and len(x) > (20 + 100 + 25) * FR,
      "frame 30 at %.2f s instead of 5.0 s" % first(x, 30))
print("%d failed: %s" % (len(FAILS), FAILS) if FAILS else "all passed")
sys.exit(1 if FAILS else 0)
