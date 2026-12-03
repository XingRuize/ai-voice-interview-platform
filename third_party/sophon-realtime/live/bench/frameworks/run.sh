#!/bin/bash
# Latency of every client against one Sophon Live gateway. usage: bash run.sh [HOST:PORT] [ROUNDS]
# needs: pip install livekit-plugins-sophon "pipecat-ai[openai]" websockets numpy
cd "$(dirname "$0")"; G=${1:-127.0.0.1:8780}; N=${2:-3}; C=../../cases; P=${PYTHON:-python}
run(){ timeout 60 "$@" 2>/dev/null | grep "^{" | tail -1; }
for r in $(seq $N); do for w in en_know en_chat zh_chat1 zh_know; do
  run $P direct_realtime.py ws://$G/v1/realtime $C/$w.wav
  run $P livekit_realtime.py http://$G/v1 $C/$w.wav
  run $P pipecat_realtime.py ws://$G/v1/realtime $C/$w.wav
  run $P livekit_live.py http://$G/v1 $C/$w.wav
  run $P pipecat_live.py ws://$G/v1/live/sessions $C/$w.wav
done; done
