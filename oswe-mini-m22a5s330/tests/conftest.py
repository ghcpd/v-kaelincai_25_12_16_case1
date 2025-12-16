# Ensure the repository root is on sys.path so 'import src.*' works during pytest runs
import os, sys
ROOT = os.path.dirname(os.path.dirname(__file__))
# Add the package root (not the inner src path) so tests can import "src.service"
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
