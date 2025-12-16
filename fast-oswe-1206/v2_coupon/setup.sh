#!/usr/bin/env bash

# Simple bootstrap script
# Creates a Python venv and installs dependencies

set -e

VENV_DIR=.venv
PYTHON=${PYTHON:-python3}

if [ -d "$VENV_DIR" ]; then
  echo "Using existing venv at $VENV_DIR"
else
  echo "Creating venv at $VENV_DIR"
  $PYTHON -m venv $VENV_DIR
fi

# activate venv
source $VENV_DIR/bin/activate

# Upgrade pip and install deps
pip install --upgrade pip
pip install -r requirements.txt

echo "Setup complete. To run tests: ./run_tests.sh"