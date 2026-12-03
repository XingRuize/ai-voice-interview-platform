#!/bin/bash
source /SMIIPdata3/lh449/full_duoplex/env.sh
export HF_HUB_ENABLE_HF_TRANSFER=1
for m in adventists-ai/Sophon-Realtime-32B-Flash-4bit internlm/Sage-Interaction; do
  n=${m#*/}; echo "[$(date +%T)] start $m"
  for try in 1 2 3 4 5; do hf download $m --local-dir $PROJ/models/$n && break; echo "retry $try"; sleep 20; done
  echo "[$(date +%T)] done $m"
done
