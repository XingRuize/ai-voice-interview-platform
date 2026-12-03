#!/bin/bash
# Start / stop / check the whole platform.   usage: bash app/ops/platform.sh start|stop|restart|status [engine|app]
# engine = Sophon (vLLM-Omni) on $GPU;  app = web server + ASR (port 18100, localhost only).
source /SMIIPdata3/lh449/full_duoplex/env.sh
GPU=${GPU:-7}; SOPHON_PORT=18000; APP_PORT=18100
FLASH=$PROJ/third_party/sophon-realtime/flash; PY=$FLASH/.venv/bin/python
what=${2:-all}

engine_up() { curl -sf -m 3 localhost:$SOPHON_PORT/health >/dev/null; }
app_up() { curl -sf -m 3 -o /dev/null localhost:$APP_PORT/; }

start_engine() {
  engine_up && { echo "engine: already running"; return; }
  touch $PROJ/run/release_$GPU                      # tell the GPU guard to leave this GPU to the engine
  python3 $PROJ/tools/gpu_guard.py release $GPU >/dev/null 2>&1
  cd $FLASH && CUDA_HOME=$PROJ/envs/cuda130 PATH=$PROJ/envs/cuda130/bin:$PATH MODEL_DIR=$PROJ/models/Sophon-Realtime-32B-Flash-4bit \
    CONFIG=sophon_l20.yaml GPU=$GPU PORT=$SOPHON_PORT bash start.sh
}
start_app() {
  app_up && { echo "app: already running"; return; }
  engine_up || { echo "app: engine is not running"; return 1; }
  cd $PROJ/app || return 1
  # a plain background command (not a subshell), so $! is the server itself and nothing holds this shell's output open
  CUDA_MPS_PIPE_DIRECTORY=$FLASH/.mps/gpu$GPU/pipe CUDA_VISIBLE_DEVICES=0 PYTHONPATH=$PROJ/app     nohup setsid $PY -m uvicorn server.main:app --host 127.0.0.1 --port $APP_PORT --ws-max-size 4194304 > $PROJ/logs/app.out 2>&1 < /dev/null &
  echo $! > $PROJ/run/app.pid
  for i in $(seq 1 60); do app_up && break; sleep 2; done
  app_up && echo "app: running on 127.0.0.1:$APP_PORT (pid $(cat $PROJ/run/app.pid))" || { echo "app: failed, see logs/app.out"; tail -n 20 $PROJ/logs/app.out; }
}
stop_app() {
  [ -f $PROJ/run/app.pid ] && kill $(cat $PROJ/run/app.pid) 2>/dev/null
  pkill -u $(id -u) -f "[u]vicorn server.main:app --host 127.0.0.1 --port $APP_PORT" 2>/dev/null
  rm -f $PROJ/run/app.pid
  for i in $(seq 1 15); do app_up || break; sleep 1; done
  echo "app: stopped"
}
stop_engine() { cd $FLASH && bash stop.sh; }
status() {
  engine_up && echo "engine: up (port $SOPHON_PORT, GPU $GPU)" || echo "engine: down"
  app_up && echo "app: up (127.0.0.1:$APP_PORT)" || echo "app: down"
  nvidia-smi --query-gpu=index,memory.used,memory.total --format=csv,noheader | sed -n "$((GPU+1))p" | sed "s/^/GPU: /"
}
case $1 in
  start) [ $what != app ] && start_engine; [ $what != engine ] && start_app ;;
  stop) [ $what != engine ] && stop_app; [ $what != app ] && stop_engine ;;
  restart) bash "$0" stop $what; sleep 3; bash "$0" start $what ;;
  status) status ;;
  *) echo "usage: $0 start|stop|restart|status [engine|app]" ;;
esac
