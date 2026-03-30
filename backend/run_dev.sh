#!/usr/bin/env bash
# From Terminal:  chmod +x run_dev.sh && ./run_dev.sh
# Then open:      http://127.0.0.1:8000/admin/
set -euo pipefail
cd "$(dirname "$0")"

echo "Installing Python dependencies…"
python3 -m pip install -q -r requirements.txt

export ADMIN_API_KEY="005857f11ac425d0000000003"
export JWT_SECRET="K005dm2wEqFNcf/BSQzcfMJBsRSx8Dc"

echo ""
echo "Starting API + admin UI on http://127.0.0.1:8000"
echo "  Admin:   http://127.0.0.1:8000/admin/"
echo "  Health:  http://127.0.0.1:8000/health"
echo "  Login:   use ADMIN_API_KEY as password (or set ADMIN_PASSWORD)"
echo "  Stop:    Ctrl+C"
echo ""

exec python3 -m uvicorn server:app --host 127.0.0.1 --port 8000 --reload
