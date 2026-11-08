"""Keep web dependencies local; reuse the project's existing torch installation."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / ".vendor"))
LEGACY_PROJECT = HERE.parent / "birds525"
sys.path.insert(0, str(LEGACY_PROJECT))
