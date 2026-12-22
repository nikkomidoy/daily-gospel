#!/usr/bin/env bash
# Runs on the server as root, from deploy.sh. Safe to repeat.
# Usage: server.sh DOMAIN_NAME TIME_ZONE
set -euo pipefail
domain="$1" time_zone="$2"
cd /opt/daily-gospel

if ! docker compose version >/dev/null 2>&1; then
  cloud-init status --wait >/dev/null || true
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -q
  apt-get install -yq docker.io docker-compose-v2 cron
fi
if [[ ! -f /swapfile ]]; then # the 1 GB server needs some headroom
  fallocate -l 1G /swapfile.new
  chmod 600 /swapfile.new
  mkswap /swapfile.new >/dev/null
  mv /swapfile.new /swapfile
  swapon /swapfile
  echo "/swapfile none swap sw 0 0" >> /etc/fstab
fi

# Secrets are made once, here, and never leave the server.
if [[ ! -f .env ]]; then
  (
    umask 077
    {
      echo "DJANGO_SECRET_KEY=$(openssl rand -hex 40)"
      echo "DB_PASSWORD=$(openssl rand -hex 24)"
      echo "# Only for chats that send automatically. Run deploy.sh again after filling these in."
      echo "WHATSAPP_PHONE_NUMBER_ID="
      echo "WHATSAPP_ACCESS_TOKEN="
      echo "FACEBOOK_PAGE_ID="
      echo "FACEBOOK_PAGE_ACCESS_TOKEN="
    } > .env.new
    mv .env.new .env
  )
fi
sed -i '/^DOMAIN_NAME=/d; /^TIME_ZONE=/d' .env
printf 'DOMAIN_NAME=%s\nTIME_ZONE=%s\n' "$domain" "$time_zone" >> .env

timedatectl set-timezone "$time_zone"
cat > /etc/cron.d/daily-gospel <<'CRON'
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
# Draft next week's gospels on Saturday. It never sends anything.
0 6 * * 6 root cd /opt/daily-gospel && docker compose exec -T web python manage.py prepare_week --next 2>&1 | logger -t daily-gospel
15 3 * * * root /opt/daily-gospel/backup.sh 2>&1 | logger -t daily-gospel
CRON
chmod 644 /etc/cron.d/daily-gospel
systemctl restart cron # picks up the time zone

gunzip -c image.tar.gz | docker load
rm image.tar.gz
docker compose run --rm -T web python manage.py migrate_safely
docker compose up -d --wait --remove-orphans
docker image prune -f >/dev/null
