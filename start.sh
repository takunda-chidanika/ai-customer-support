#!/usr/bin/env bash
# Musha Living - start everything with one command.
#
#   ./start.sh            build and start the app (Postgres, migrations, seed, API, poller, dashboard)
#   ./start.sh --tunnel   the same, plus the Cloudflare tunnel from ~/.cloudflared/config.yml
#   ./start.sh --stop     stop the app and the tunnel (data is kept)
#   ./start.sh --status   show what is running
#   ./start.sh --logs     follow the API and poller logs
set -euo pipefail
cd "$(dirname "$0")"

WEB_PORT="${WEB_PORT:-8080}"
TWILIO_PORT="${TWILIO_PORT:-8081}"
TUNNEL_PID=.tunnel.pid
TUNNEL_LOG=.tunnel.log

ok()   { printf '  \033[32mok\033[0m   %s\n' "$*"; }
warn() { printf '  \033[33mwarn\033[0m %s\n' "$*"; }
fail() { printf '  \033[31mfail\033[0m %s\n' "$*"; exit 1; }

# Value of KEY in an env file, without printing anything secret.
env_value() { grep -E "^$2=" "$1" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '"' || true; }

tunnel_running() { [[ -f $TUNNEL_PID ]] && kill -0 "$(cat $TUNNEL_PID)" 2>/dev/null; }

start_tunnel() {
  command -v cloudflared >/dev/null || fail "cloudflared is not installed"
  [[ -f ~/.cloudflared/config.yml ]] || fail "~/.cloudflared/config.yml not found"
  grep -q "localhost:$TWILIO_PORT" ~/.cloudflared/config.yml \
    || warn "~/.cloudflared/config.yml has no rule for http://localhost:$TWILIO_PORT - Twilio won't reach Musha Living"
  if tunnel_running; then ok "tunnel already running (pid $(cat $TUNNEL_PID))"; return; fi
  nohup cloudflared tunnel run >"$TUNNEL_LOG" 2>&1 &
  echo $! >"$TUNNEL_PID"
  for _ in $(seq 1 20); do
    grep -q "Registered tunnel connection" "$TUNNEL_LOG" && { ok "tunnel connected (log: $TUNNEL_LOG)"; return; }
    tunnel_running || fail "tunnel stopped - see $TUNNEL_LOG"
    sleep 1
  done
  warn "tunnel started but not connected yet - see $TUNNEL_LOG"
}

stop_tunnel() {
  if tunnel_running; then kill "$(cat $TUNNEL_PID)" && ok "tunnel stopped"; fi
  rm -f "$TUNNEL_PID"
}

case "${1:-}" in
  --stop)   stop_tunnel; docker compose down; exit 0 ;;
  --status) docker compose ps; tunnel_running && echo "tunnel: running (pid $(cat $TUNNEL_PID))" || echo "tunnel: not running"; exit 0 ;;
  --logs)   exec docker compose logs -f --tail 50 api poller ;;
  ""|--tunnel) ;;
  *) sed -n '2,9p' "$0"; exit 1 ;;
esac

echo "Checking setup"
command -v docker >/dev/null || fail "docker is not installed"
docker info >/dev/null 2>&1 || fail "docker is not running"
[[ -f .env ]] || fail ".env missing - copy .env.example to .env"
[[ -f backend/.env ]] || fail "backend/.env missing - copy backend/.env.example to backend/.env"
[[ -f backend/credentials.json ]] || warn "backend/credentials.json missing - Gmail won't work"
ok "env files present"

PUBLIC_BASE_URL=$(env_value backend/.env PUBLIC_BASE_URL)
if [[ -n $(env_value backend/.env TWILIO_ACCOUNT_SID) ]]; then
  [[ -n $PUBLIC_BASE_URL ]] && ok "Twilio configured for $PUBLIC_BASE_URL" \
    || warn "TWILIO_* set but PUBLIC_BASE_URL is empty - WhatsApp webhooks will be refused"
else
  warn "Twilio not configured - WhatsApp and SMS are off"
fi

echo "Starting containers (first run takes a few minutes)"
docker compose up -d --build

echo "Waiting for the dashboard"
for _ in $(seq 1 60); do
  curl -fs "http://localhost:$WEB_PORT/health" >/dev/null && break
  sleep 2
done
curl -fs "http://localhost:$WEB_PORT/health" >/dev/null && ok "dashboard is up" \
  || fail "dashboard not answering - run: docker compose logs api"

[[ ${1:-} == --tunnel ]] && { echo "Starting the tunnel"; start_tunnel; }

cat <<MSG

Musha Living is running
  Dashboard   http://localhost:$WEB_PORT
  Login       admin@mushaliving.co.zw / agent@mushaliving.co.zw
MSG
if [[ -n $PUBLIC_BASE_URL ]]; then
  echo "  Twilio      $PUBLIC_BASE_URL/api/twilio/whatsapp  (paste into the Sandbox settings, POST)"
fi
echo "  Stop        ./start.sh --stop"
