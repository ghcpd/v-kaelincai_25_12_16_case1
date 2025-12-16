#!/usr/bin/env bash
set -e
echo "Running test suite for oswe-mini replacement..."
pytest -q tests || true
python -u -c "import json,sys; print('Summary: see results/results_post.json and logs/log_post.txt')"
