#!/bin/bash
# Setup script for the greenfield appointment booking system

echo "Setting up the appointment booking system..."

# Create virtual environment if not exists
if [ ! -d ".venv" ]; then
    python -m venv .venv
fi

# Activate virtual environment
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Run database migrations (placeholder)
echo "Running database setup..."
python -c "from src.database import init_db; init_db()"

echo "Setup complete. Run 'python src/main.py' to start the service."