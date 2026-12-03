# Source this before any work: keeps every cache/temp file inside the project folder.
export PROJ=/SMIIPdata3/lh449/full_duoplex
export XDG_CACHE_HOME=$PROJ/cache/xdg
export PIP_CACHE_DIR=$PROJ/cache/pip
export PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
export UV_CACHE_DIR=$PROJ/cache/uv
export UV_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
export UV_PYTHON_INSTALL_DIR=$PROJ/tools/python
export HF_HOME=$PROJ/cache/hf
export HF_ENDPOINT=https://hf-mirror.com
export MODELSCOPE_CACHE=$PROJ/cache/modelscope
export TORCH_HOME=$PROJ/cache/torch
export TRITON_CACHE_DIR=$PROJ/cache/triton
export VLLM_CACHE_ROOT=$PROJ/cache/vllm
export MAMBA_ROOT_PREFIX=$PROJ/cache/mamba
export TMPDIR=$PROJ/tmp
export PATH=$PROJ/tools/bin:$PATH
# NFS 4.2 server-side copy (copy_file_range) hangs on this storage for large files: never let tools copy, hardlink instead.
export UV_LINK_MODE=hardlink
export MAMBARC=$PROJ/.mambarc CONDARC=$PROJ/.mambarc
export CUDA_CACHE_PATH=$PROJ/cache/nv TORCHINDUCTOR_CACHE_DIR=$PROJ/cache/inductor
export VLLM_NO_USAGE_STATS=1 DO_NOT_TRACK=1 HF_HUB_DISABLE_TELEMETRY=1
export UV_PYTHON_DOWNLOADS=never   # GitHub (python downloads) is unreachable: use system Python 3.12
export CUDA_DEVICE_ORDER=PCI_BUS_ID   # CUDA GPU numbers = nvidia-smi numbers
export UV_HTTP_TIMEOUT=600 UV_HTTP_RETRIES=5
export C_INCLUDE_PATH=$PROJ/envs/pyhdr/include/python3.12   # system lacks python3.12-dev; Triton needs Python.h
