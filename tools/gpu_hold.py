"""Hold GPU memory on one GPU (by PCI bus id) so the GPU stays reserved for this project. No compute, memory only.
usage: python3 gpu_hold.py 00000000:41:00.0 40     (GiB). Stop with kill (frees immediately)."""
import ctypes, sys, time, signal
bus, gib = sys.argv[1], float(sys.argv[2])
cu = ctypes.CDLL("libcuda.so.1")
def ok(r, what):
    if r: raise SystemExit(f"{what} failed: CUresult {r}")
ok(cu.cuInit(0), "cuInit")
dev = ctypes.c_int(); ok(cu.cuDeviceGetByPCIBusId(ctypes.byref(dev), bus.encode()), "cuDeviceGetByPCIBusId")
ctx = ctypes.c_void_p(); ok(cu.cuCtxCreate_v2(ctypes.byref(ctx), 0, dev), "cuCtxCreate")
ptr = ctypes.c_uint64(); ok(cu.cuMemAlloc_v2(ctypes.byref(ptr), ctypes.c_size_t(int(gib * 2**30))), "cuMemAlloc")
print(time.strftime("%F %T ") + f"holding {gib} GiB on {bus}", flush=True)
signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))
while True: time.sleep(3600)
