#!/usr/bin/env bash
# Nightly database dump, kept for 14 days. Lightsail's daily snapshot copies it off the server.
set -euo pipefail
cd /opt/daily-gospel
umask 077
mkdir -p backups
file="backups/gospel-$(date +%F).sql.gz"
docker compose exec -T db pg_dump -U gospel gospel | gzip > "$file.partial"
mv "$file.partial" "$file"
find backups -name 'gospel-*.sql.gz' -mtime +14 -delete
