#!/bin/bash
# Same steps as third_party/sophon-realtime/flash/install.sh, but with the system Python 3.12 (no GitHub access) and no ~/.local writes.
source /SMIIPdata3/lh449/full_duoplex/env.sh

cd $PROJ/third_party/sophon-realtime/flash
[ -d .venv ] || uv venv --python /usr/bin/python3.12 --seed .venv
source .venv/bin/activate
for t in 1 2 3; do uv pip install vllm==0.30.0 && break; done
for t in 1 2 3; do uv pip install vllm-omni==0.30.0 duplexjev-vllm==0.4.0 && break; done
uv pip install -e ./plugin
python -c "import vllm, vllm_omni, sophon_realtime; print(\"OK vllm\", vllm.__version__, \"| vllm-omni\", vllm_omni.__version__, \"| plugin\", sophon_realtime.__version__)"
echo SOPHON_INSTALL_DONE
