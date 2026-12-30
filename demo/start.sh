#!/bin/zsh
# Starts the demo: the web page on port 8000, and the 4 checks on the demo videos.
# Run it from anywhere:  ./demo/start.sh      Stop everything with:  ./demo/stop.sh
# Logs go to demo/logs. Each program's process id is kept there too, for stop.sh.

cd "$(dirname "$0")/.." || exit 1
"./demo/stop.sh"                     # never two copies at once
source training/.venv/bin/activate
mkdir -p demo/logs

nohup python3 -m safety.web demo/web.toml --port 8000 >> demo/logs/web.log 2>&1 &
echo $! > demo/logs/web.pid

for check in fire ppe forklift exit; do
  nohup python3 -m "safety.${check}_check" "demo/${check}.toml" >> "demo/logs/${check}.log" 2>&1 &
  echo $! > "demo/logs/${check}.pid"
done

echo "Started. Open http://127.0.0.1:8000/"
