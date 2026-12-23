"""NeuroTwin Industrial Intelligence. All monitoring is advisory and read-only."""

import os

# Opt out before any optional ORT import. The session API alone is too late
# for native 1DS initialization. See microsoft/onnxruntime docs/Privacy.md.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"
