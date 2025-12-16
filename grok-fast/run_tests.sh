#!/bin/bash
# Run tests script

echo "Running integration tests..."

# Activate virtual environment
source .venv/bin/activate

# Run pytest
pytest tests/ -v --tb=short

echo "Tests completed."