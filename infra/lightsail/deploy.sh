#!/usr/bin/env bash
# Creates the Lightsail server the first time, then builds the app and puts it there.
# Usage: DOMAIN_NAME=gospel.example.com [TIME_ZONE=America/Toronto] [AWS_REGION=...]
#        [BUNDLE=small_3_0] [SERVER_NAME=...] [AWS_PROFILE=...] infra/lightsail/deploy.sh
set -euo pipefail
cd "$(dirname "$0")/../.."

: "${DOMAIN_NAME:?Set DOMAIN_NAME, for example gospel.example.com}"
[[ "$DOMAIN_NAME" =~ ^[a-z0-9.-]+$ ]] || { echo "DOMAIN_NAME is just the name, without https://"; exit 1; }
SERVER_NAME="${SERVER_NAME:-daily-gospel}"
BUNDLE="${BUNDLE:-micro_3_0}" # 1 GB of memory; small_3_0 has 2 GB
TIME_ZONE="${TIME_ZONE:-UTC}"
[[ "$TIME_ZONE" =~ ^[A-Za-z0-9_/+-]+$ ]] || { echo "TIME_ZONE looks like America/Toronto"; exit 1; }
REGION="${AWS_REGION:-$(aws configure get region || true)}"
: "${REGION:?Set AWS_REGION, or a default region with: aws configure}"
export AWS_REGION="$REGION" AWS_PAGER=""
KEY="$HOME/.ssh/lightsail-$SERVER_NAME"
KEY_NAME="$SERVER_NAME-deploy"

account="$(aws sts get-caller-identity --query Account --output text)"
echo "Account $account, region $REGION, server $SERVER_NAME, https://$DOMAIN_NAME"

server="$(aws lightsail get-instances --query "instances[?name=='$SERVER_NAME'].name" --output text)"
if [[ -z "$server" ]]; then
  price="$(aws lightsail get-bundles --query "bundles[?bundleId=='$BUNDLE'].price" --output text)"
  [[ -n "$price" ]] || { echo "Lightsail has no bundle called $BUNDLE in $REGION."; exit 1; }
  read -r -p "This creates a server for \$$price a month, plus snapshot storage. Continue? [y/N] " answer
  [[ "$answer" == [yY] ]] || exit 1

  [[ -f "$KEY" ]] || ssh-keygen -q -t ed25519 -N "" -C "$KEY_NAME" -f "$KEY"
  key_exists="$(aws lightsail get-key-pairs --query "keyPairs[?name=='$KEY_NAME'].name" --output text)"
  [[ -n "$key_exists" ]] || aws lightsail import-key-pair --key-pair-name "$KEY_NAME" \
    --public-key-base64 "$(cat "$KEY.pub")" >/dev/null
  aws lightsail create-instances --instance-names "$SERVER_NAME" --availability-zone "${REGION}a" \
    --blueprint-id ubuntu_24_04 --bundle-id "$BUNDLE" --key-pair-name "$KEY_NAME" \
    --add-ons "addOnType=AutoSnapshot,autoSnapshotAddOnRequest={snapshotTimeOfDay=09:00}" >/dev/null
fi

echo "Waiting for the server to run..."
until [[ "$(aws lightsail get-instance-state --instance-name "$SERVER_NAME" --query state.name --output text)" == running ]]; do
  sleep 5
done

# The rest of the server setup is repeated on every run, so an interrupted one can be finished.
ip_name="$SERVER_NAME-ip"
ip_exists="$(aws lightsail get-static-ips --query "staticIps[?name=='$ip_name'].name" --output text)"
[[ -n "$ip_exists" ]] || aws lightsail allocate-static-ip --static-ip-name "$ip_name" >/dev/null
attached="$(aws lightsail get-static-ip --static-ip-name "$ip_name" --query staticIp.isAttached --output text)"
[[ "$attached" == True ]] ||
  aws lightsail attach-static-ip --static-ip-name "$ip_name" --instance-name "$SERVER_NAME" >/dev/null
aws lightsail put-instance-public-ports --instance-name "$SERVER_NAME" --port-infos \
  fromPort=22,toPort=22,protocol=tcp fromPort=80,toPort=80,protocol=tcp \
  fromPort=443,toPort=443,protocol=tcp fromPort=443,toPort=443,protocol=udp >/dev/null
ip="$(aws lightsail get-static-ip --static-ip-name "$ip_name" --query staticIp.ipAddress --output text)"

if ! dig +short A "$DOMAIN_NAME" | grep -qxF "$ip"; then
  echo
  echo "The server is ready. Now point the domain at it with this DNS record:"
  echo "  Type A, name $DOMAIN_NAME, value $ip"
  echo "On Cloudflare, choose \"DNS only\". Then run this command again; new records can take a while."
  exit 0
fi

echo "Building the app..."
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
docker buildx build --platform linux/amd64 --provenance=false --tag daily-gospel --output "type=docker,dest=$work/image.tar" .
gzip "$work/image.tar"
cp infra/lightsail/{compose.yml,Caddyfile,backup.sh,server.sh} "$work/"

ssh_options=(-i "$KEY" -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=10)
for attempt in {1..12}; do
  ssh "${ssh_options[@]}" "ubuntu@$ip" "sudo install -d -o ubuntu /opt/daily-gospel" && break
  [[ "$attempt" != 12 ]] || { echo "Could not reach the server over SSH."; exit 1; }
  sleep 10
done
echo "Sending it to the server..."
scp -q "${ssh_options[@]}" "$work"/* "ubuntu@$ip:/opt/daily-gospel/"
ssh "${ssh_options[@]}" "ubuntu@$ip" "sudo bash /opt/daily-gospel/server.sh '$DOMAIN_NAME' '$TIME_ZONE'"

echo
echo "Done: https://$DOMAIN_NAME (the HTTPS certificate can take a minute the first time)"
echo "Create a user: ssh -t -i $KEY ubuntu@$ip 'cd /opt/daily-gospel && sudo docker compose exec web python manage.py createsuperuser'"
