#!/bin/sh
# Ensure the uploaded_files and audit trail directories exist and are writable by appuser (uid 1000).
# Named volumes are root-owned by default; this fixes permissions before app starts.
set -e
mkdir -p /app/uploaded_files /app/data/audit
chown -R appuser:appuser /app/uploaded_files /app/data/audit
exec runuser -u appuser -- "$@"
