#!/bin/bash
# Start Sophon-Realtime-32B-Flash on ONE GPU (80 GB: H100 / H800 / A100 80G).
# usage: bash start.sh        env: GPU=0  PORT=8000  MODEL_DIR=./model  MPS=1  HOST=0.0.0.0 (127.0.0.1: this machine only)
# several GPUs: one instance per GPU, e.g. GPU=0 PORT=8000 bash start.sh; GPU=1 PORT=8001 bash start.sh  (put a load balancer in front)
# endpoints: ws://HOST:PORT/v1/realtime (full duplex)   http://HOST:PORT/v1/chat/completions (audio in -> text + audio out)
HERE=$(cd "$(dirname "$0")" && pwd); cd "$HERE"; mkdir -p logs
GPU=${GPU:-0}; PORT=${PORT:-8000}; PY=$HERE/.venv/bin; MODEL_DIR=${MODEL_DIR:-$HERE/model}
[ -f logs/server_$PORT.pid ] && PORT=$PORT bash stop.sh >/dev/null 2>&1
# GPU is the nvidia-smi number (PCI order). CUDA numbers only the cards it can open: when a card of the machine fails
# (2026-12-09: GPU 3, NVML "Unknown Error"), the cards after it move down one, and CUDA_VISIBLE_DEVICES=7 finds no card
# or another one. The UUID always names the same card.
CVD=$(nvidia-smi -i $GPU --query-gpu=uuid --format=csv,noheader 2>/dev/null | grep -m1 '^GPU-'); CVD=${CVD:-$GPU}
DEV=$CVD
# a 4B model (Sophon-Realtime-4B-Flash) gets the one-24-GB-GPU config unless CONFIG says otherwise
grep -q '"hidden_size": 2560' "$MODEL_DIR/thinker/config.json" 2>/dev/null && IS4B=1
SUF=1gpu; [ -n "$IS4B" ] && SUF=4b
CONFIG=${CONFIG:-sophon_realtime_flash_$SUF.yaml}
# vLLM compiles a few kernels at the first start (several minutes) and caches them. Keep the cache with this install: the default
# cache in ~/.cache is shared by every vLLM install of the user, and installs with different paths rebuild it at each start.
export FLASHINFER_WORKSPACE_BASE=${FLASHINFER_WORKSPACE_BASE:-$HERE}
if [ "${MPS:-1}" = 1 ] && command -v nvidia-cuda-mps-control >/dev/null; then   # the three stages share the GPU concurrently (MPS=0 turns it off)
  export CUDA_MPS_PIPE_DIRECTORY=$HERE/.mps/gpu$GPU/pipe CUDA_MPS_LOG_DIRECTORY=$HERE/.mps/gpu$GPU/log; mkdir -p $CUDA_MPS_PIPE_DIRECTORY $CUDA_MPS_LOG_DIRECTORY
  echo get_server_list | nvidia-cuda-mps-control >/dev/null 2>&1 || CUDA_VISIBLE_DEVICES=$CVD nvidia-cuda-mps-control -d
  if echo get_server_list | nvidia-cuda-mps-control >/dev/null 2>&1; then DEV=0; echo "MPS on (GPU $GPU)"; else unset CUDA_MPS_PIPE_DIRECTORY CUDA_MPS_LOG_DIRECTORY; fi
fi
sed "s#__HERE__#$HERE#g" config/$CONFIG > logs/deploy_$PORT.yaml
SOPHON_MODEL=$MODEL_DIR SOPHON_PORT=$PORT SOPHON_BRIDGE_PORT=${SOPHON_BRIDGE_PORT:-$((PORT+700))} VLLM_DISABLE_COMPILE_CACHE=1 CUDA_VISIBLE_DEVICES=$DEV PATH=$PY:$PATH \
  setsid nohup $PY/vllm serve $MODEL_DIR --omni --host ${HOST:-0.0.0.0} --port $PORT --trust-remote-code --init-timeout 3000 --stage-init-timeout 3000 --deploy-config logs/deploy_$PORT.yaml > logs/server_$PORT.log 2>&1 < /dev/null &
echo $! > logs/server_$PORT.pid
echo "starting (first start compiles kernels: about 10 min; later 5-8 min) ... log: logs/server_$PORT.log"
for i in $(seq 1 240); do
  curl -sf -m2 localhost:$PORT/health >/dev/null && break
  kill -0 $(cat logs/server_$PORT.pid) 2>/dev/null || { echo "server exited — see logs/server_$PORT.log"; tail -20 logs/server_$PORT.log; exit 1; }
  sleep 5
done
curl -sf -m2 localhost:$PORT/health >/dev/null || { echo "timeout — see logs/server_$PORT.log"; exit 1; }
echo "warming up ..."
# After it starts answering, the server warms itself up in the background (a throwaway realtime session, about 20 s). Wait for that to
# finish, so that the first real request is not slow.   SOPHON_WARMUP=0 turns the background warm-up off.
if [ "${SOPHON_WARMUP:-1}" != 0 ]; then
  for i in $(seq 1 90); do grep -aq "realtime warm-up \([0-9] got a reply\|1 got no reply\|1 failed\)" logs/server_$PORT.log && break; sleep 2; done
fi
$PY/python client_example.py --url http://127.0.0.1:$PORT --quiet >/dev/null 2>&1
echo "READY  ws://127.0.0.1:$PORT/v1/realtime   http://127.0.0.1:$PORT/v1/chat/completions"
