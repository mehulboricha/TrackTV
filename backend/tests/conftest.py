import os
import tempfile

# Ensure importing app.db.session during test collection never tries to mkdir /data on non-root hosts (e.g. GitHub Actions)
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="tracktv-pytest-"))
