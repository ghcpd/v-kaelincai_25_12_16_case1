#!/bin/bash
set -e
./setup.sh
./run_tests.sh
# generate basic compare report placeholder
python - <<'PY'
print('compare_report: not implemented - placeholder')
PY
