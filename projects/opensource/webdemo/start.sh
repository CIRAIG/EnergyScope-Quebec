#!/bin/sh
# Starts ES-QC in the background (macOS / Linux); messages go to out/webdemo/launcher.log. The window is the application: close it to stop.
cd "$(dirname "$0")"
mkdir -p ../out/webdemo
nohup python3 launch.py >> ../out/webdemo/launcher.log 2>&1 &
echo "ES-QC is starting: its window opens in a few seconds (log: $(cd ../out/webdemo && pwd)/launcher.log)"
