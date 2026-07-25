#!/bin/bash
cd "$(dirname "$0")"
nohup python3 app.py >> /tmp/dns-shuffle.log 2>&1 &
echo $!
