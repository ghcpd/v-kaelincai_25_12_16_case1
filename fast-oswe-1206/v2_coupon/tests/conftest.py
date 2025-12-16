import sys
import os

# Ensure the src package is on sys.path when running tests from repo root
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
