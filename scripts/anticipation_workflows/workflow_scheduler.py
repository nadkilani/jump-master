"""Expose the installed desktop scheduler to the source-tree replay, including its timing settings."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
try:
    import freefall.workflow_scheduler as shared
finally:
    sys.path.pop(0)

sys.modules[__name__] = shared
