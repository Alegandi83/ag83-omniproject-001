import sys
from pathlib import Path

# Make the app modules (data, analytics, common) importable from the tests.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
