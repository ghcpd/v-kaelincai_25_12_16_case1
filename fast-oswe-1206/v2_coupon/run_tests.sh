#!/usr/bin/env bash

set -e

# Activate virtualenv if present
if [ -f .venv/bin/activate ]; then
   source .venv/bin/activate
fi

pytest -q -q --cov=src --cov-report term-missing
