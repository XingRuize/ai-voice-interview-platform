#!/bin/bash
source /SMIIPdata3/lh449/full_duoplex/env.sh
set -e
echo "[$(date +%T)] cuda 12.8"; micromamba create -y -q -p $PROJ/envs/cuda128 "cuda-toolkit=12.8.*"
echo "[$(date +%T)] cuda 13.0"; micromamba create -y -q -p $PROJ/envs/cuda130 "cuda-toolkit=13.0.*"
for e in cuda128 cuda130; do $PROJ/envs/$e/bin/nvcc --version | tail -2; done
echo "[$(date +%T)] CUDA_DONE"
