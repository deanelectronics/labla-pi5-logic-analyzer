#!/bin/sh
# Deploy labla to a Raspberry Pi 5 / 500 and (re)start the service.
#   usage: ./deploy.sh user@host        (or set LABLA_HOST=user@host)
set -e
HOST=${1:-$LABLA_HOST}
[ -n "$HOST" ] || { echo "usage: $0 user@host   (or set LABLA_HOST)"; exit 1; }
cd "$(dirname "$0")/pi"
ssh "$HOST" 'mkdir -p ~/labla/web ~/labla/deps ~/.config/systemd/user'
scp -q labla_engine.c labla_server.py Makefile "$HOST":labla/
scp -q web/index.html "$HOST":labla/web/
ssh "$HOST" "mkdir -p ~/labla/tests" && scp -q tests/*.sh "$HOST":labla/tests/
scp -q labla.service "$HOST":.config/systemd/user/labla.service
ssh "$HOST" 'set -e; cd ~/labla
  if [ ! -f /usr/include/piolib/piolib.h ] && [ ! -f deps/root/usr/include/piolib/piolib.h ]; then
    (cd deps && apt-get download libpio-dev libpio0 && mkdir -p root && for d in *.deb; do dpkg -x $d root; done)
  fi
  make -s
  systemctl --user daemon-reload
  systemctl --user enable labla.service >/dev/null 2>&1 || true
  systemctl --user restart labla.service
  sleep 1; systemctl --user --no-pager --lines=3 status labla.service | sed -n "1,3p;/listening/p"'
echo "labla: http://${HOST#*@}:8080/"
