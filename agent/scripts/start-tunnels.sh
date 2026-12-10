#!/usr/bin/env bash
set -u
cd "$(dirname "$0")/.."
mkdir -p logs
pkill -f "cloudflared tunnel" 2>/dev/null
sleep 1
nohup cloudflared tunnel --url http://127.0.0.1:8765 > logs/tunnel-stream.log 2>&1 &
nohup cloudflared tunnel --url http://127.0.0.1:3000 > logs/tunnel-api.log 2>&1 &
STREAM=""; API=""
for i in $(seq 1 40); do
  STREAM=$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' logs/tunnel-stream.log | grep -v '^https://api\.trycloudflare\.com$' | head -1)
  API=$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' logs/tunnel-api.log | grep -v '^https://api\.trycloudflare\.com$' | head -1)
  if [ -n "$STREAM" ] && [ -n "$API" ]; then break; fi
  sleep 1
done
if [ -z "$STREAM" ] || [ -z "$API" ]; then echo "tunnel addresses not found, see logs/tunnel-*.log"; exit 1; fi
for KV in "PUBLIC_STREAM_URL=$STREAM" "PUBLIC_API_URL=$API"; do
  K=${KV%%=*}
  grep -v "^$K=" .env > .env.tmp
  echo "$KV" >> .env.tmp
  mv .env.tmp .env
done
echo "stream: $STREAM"
echo "api:    $API"
for i in $(seq 1 30); do
  S=$(curl -s --doh-url https://cloudflare-dns.com/dns-query -o /dev/null -w "%{http_code}" "$STREAM/healthz" 2>/dev/null || curl -s -o /dev/null -w "%{http_code}" "$STREAM/healthz")
  A=$(curl -s --doh-url https://cloudflare-dns.com/dns-query -o /dev/null -w "%{http_code}" "$API/health" 2>/dev/null || curl -s -o /dev/null -w "%{http_code}" "$API/health")
  if [ "$S" = "200" ] && [ "$A" = "200" ]; then echo "both tunnels answer 200"; exit 0; fi
  sleep 2
done
echo "tunnels not answering yet: stream=$S api=$A"
exit 1
