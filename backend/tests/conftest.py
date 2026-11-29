import os
import tempfile
from pathlib import Path

import pytest

# Isolate settings before importing the app.
os.environ.setdefault("AGENTLENS_EXECUTION_MODE", "inline")
