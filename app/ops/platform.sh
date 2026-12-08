#!/bin/bash
# Start / stop / check the whole platform.   usage: bash app/ops/platform.sh start|stop|restart|status [engine|app|tunnel]
# engine = Sophon (vLLM-Omni) on $GPU (port 18000, this machine only);  app = web server + ASR (port 18100, localhost only);
# tunnel = Cloudflare Tunnel, the public addresses https://interview.genaidbt.top and https://interview.ai4psy.cc -> the app
#          (app/ops/cloudflared.yml).
source /SMIIPdata3/lh449/full_duoplex/env.sh
GPU=${GPU:-7}; SOPHON_PORT=18000; APP_PORT=18100
FLASH=$PROJ/third_party/sophon-realtime/flash; PY=$FLASH/.venv/bin/python
what=${2:-all}

engine_up() { curl -sf -m 3 localhost:$SOPHON_PORT/health >/dev/null; }
app_up() { curl -sf -m 3 -o /dev/null localhost:$APP_PORT/; }
CF=$PROJ/tools/bin/cloudflared; CF_CONF=$PROJ/app/ops/cloudflared.yml
tunnel_up() { curl -sf -m 3 -o /dev/null 127.0.0.1:18200/ready; }    # cloudflared metrics: 200 once connected to Cloudflare

# SOPHON_SEG_*: the talker speaks a reply in segments of about 6-9 s of text (sentence end after 6 s, else a comma by 9 s),
# each with a fresh context. With the plugin default (25 s) it often stopped a reply of about 90 characters after 12-16 s,
# so a question at its end was never spoken (tmp/sim/say_trunc_probe.py: 8 of 12 before, 0 of 10 with these values).
start_engine() {
  engine_up && { echo "engine: already running"; return; }
  touch $PROJ/run/release_$GPU                      # tell the GPU guard to leave this GPU to the engine
  python3 $PROJ/tools/gpu_guard.py release $GPU >/dev/null 2>&1
  cd $FLASH && CUDA_HOME=$PROJ/envs/cuda130 PATH=$PROJ/envs/cuda130/bin:$PATH MODEL_DIR=$PROJ/models/Sophon-Realtime-32B-Flash-4bit \
    SOPHON_SEG_SEEK_S=${SOPHON_SEG_SEEK_S:-6} SOPHON_SEG_FORCE_S=${SOPHON_SEG_FORCE_S:-9} \
    CONFIG=sophon_l20.yaml GPU=$GPU PORT=$SOPHON_PORT HOST=127.0.0.1 bash start.sh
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
start_tunnel() {
  tunnel_up && { echo "tunnel: already running"; return; }
  [ -x $CF ] && [ -f $PROJ/data/cloudflared/interview.json ] || { echo "tunnel: not set up (tools/bin/cloudflared, data/cloudflared/interview.json)"; return 1; }
  nohup setsid $CF tunnel --config $CF_CONF --logfile $PROJ/logs/cloudflared.log run > /dev/null 2>&1 < /dev/null &
  echo $! > $PROJ/run/tunnel.pid
  for i in $(seq 1 30); do tunnel_up && break; sleep 1; done
  tunnel_up && echo "tunnel: https://interview.genaidbt.top, https://interview.ai4psy.cc (pid $(cat $PROJ/run/tunnel.pid))" || { echo "tunnel: not connected, see logs/cloudflared.log"; tail -n 5 $PROJ/logs/cloudflared.log; }
}
stop_tunnel() {
  [ -f $PROJ/run/tunnel.pid ] && kill $(cat $PROJ/run/tunnel.pid) 2>/dev/null
  pkill -u $(id -u) -f "$CF tunnel --config $CF_CONF" 2>/dev/null
  rm -f $PROJ/run/tunnel.pid
  for i in $(seq 1 10); do tunnel_up || break; sleep 1; done
  echo "tunnel: stopped"
}
stop_app() {
  [ -f $PROJ/run/app.pid ] && kill $(cat $PROJ/run/app.pid) 2>/dev/null
  pkill -u $(id -u) -f "[u]vicorn server.main:app --host 127.0.0.1 --port $APP_PORT" 2>/dev/null
  rm -f $PROJ/run/app.pid
  for i in $(seq 1 15); do app_up || break; sleep 1; done
  echo "app: stopped"
}
# the app (its speech recognizer) is a client of the engine GPU MPS server, and MPS does not shut down while a client is
# attached (stop.sh then waits in 5-minute retries): stop the app first
stop_engine() { app_up && { echo "app: stopping it first (it uses the engine GPU through MPS)"; stop_app; }; cd $FLASH && bash stop.sh; }
status() {
  engine_up && echo "engine: up (port $SOPHON_PORT, GPU $GPU)" || echo "engine: down"
  app_up && echo "app: up (127.0.0.1:$APP_PORT)" || echo "app: down"
  tunnel_up && echo "tunnel: up (https://interview.genaidbt.top, https://interview.ai4psy.cc)" || echo "tunnel: down"
  nvidia-smi --query-gpu=index,memory.used,memory.total --format=csv,noheader | sed -n "$((GPU+1))p" | sed "s/^/GPU: /"
}
case $1 in
  start) case $what in engine) start_engine ;; app) start_app ;; tunnel) start_tunnel ;; *) start_engine; start_app; start_tunnel ;; esac ;;
  stop) case $what in engine) stop_engine ;; app) stop_app ;; tunnel) stop_tunnel ;; *) stop_tunnel; stop_app; stop_engine ;; esac ;;
  restart) a=0; [ $what = engine ] && app_up && a=1          # restart engine: the app is stopped with it, so start it again
           bash "$0" stop $what; sleep 3; bash "$0" start $what; [ $a = 1 ] && bash "$0" start app ;;
  status) status ;;
  *) echo "usage: $0 start|stop|restart|status [engine|app|tunnel]" ;;
esac
