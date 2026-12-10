"""GPU platform detection when NVML is broken.

vLLM and vLLM-Omni find the GPU through NVML. When the NVIDIA driver packages
are upgraded without a reboot, the NVML library no longer matches the loaded
kernel module and nvmlInit fails ("Driver/library version mismatch"), although
CUDA itself still works. Both then fall back to an unspecified platform and
the engine cannot start ("Orchestrator initialization failed").

These platform plugins (entry points vllm.platform_plugins and
vllm_omni.platform_plugins) report the CUDA platform only in that case: NVML
fails and the NVIDIA kernel driver is loaded. When NVML works they return None
and the normal detection is used, so nothing changes once the driver is fixed.
vLLM then uses its non-NVML CUDA platform (device info from torch.cuda).

The same holds when NVML starts but cannot read one of the GPUs ("Unable to determine the device handle for GPU3: Unknown
Error", one card of the machine, 2026-12-09): vLLM lists every GPU of the machine through NVML when it is imported
(vllm/platforms/cuda.py, log_warnings) and stops at the one it cannot read, although the engine uses another. Then NVML
is switched off for vLLM in this process (its nvmlInit raises), so vLLM takes the non-NVML platform as above.
"""
import os
import logging

logger = logging.getLogger(__name__)
_state = {}


def _nvml_broken():
    if "broken" not in _state:
        broken = False
        try:
            from vllm.utils.import_utils import import_pynvml
            pynvml = import_pynvml()
            pynvml.nvmlInit()
            try:
                unreadable = []
                for i in range(pynvml.nvmlDeviceGetCount()):
                    try:
                        pynvml.nvmlDeviceGetHandleByIndex(i)
                    except Exception:
                        unreadable.append(i)
            finally:
                try:
                    pynvml.nvmlShutdown()
                except Exception:
                    pass
            if unreadable:
                def _off(*_a, **_k):
                    raise pynvml.NVMLError_Unknown()
                pynvml.nvmlInit = _off
                broken = True
                logger.warning("NVML cannot read GPU %s; using the CUDA platform without NVML", unreadable)
        except Exception as e:
            broken = os.path.exists("/proc/driver/nvidia/version")
            if broken:
                logger.warning("NVML unavailable (%s); using the CUDA platform without NVML", e)
        _state["broken"] = broken
    return _state["broken"]


def vllm_platform():
    return "vllm.platforms.cuda.CudaPlatform" if _nvml_broken() else None


def omni_platform():
    return "vllm_omni.platforms.cuda.platform.CudaOmniPlatform" if _nvml_broken() else None
