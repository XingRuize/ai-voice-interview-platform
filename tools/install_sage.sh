#!/bin/bash
source /SMIIPdata3/lh449/full_duoplex/env.sh
set -e
cd $PROJ/third_party/Sage-Interaction/demo
:
[ -d $PROJ/envs/sage ] || uv venv --python 3.12 --seed $PROJ/envs/sage
uv pip install --python $PROJ/envs/sage/bin/python -r requirements.txt
PYTHONNOUSERSITE=1 $PROJ/envs/sage/bin/python scripts/prepare_environment.py
$PROJ/envs/sage/bin/python -c "import torch, transformers; print(\"OK torch\", torch.__version__, torch.version.cuda, \"| transformers\", transformers.__version__)"
echo SAGE_INSTALL_DONE
