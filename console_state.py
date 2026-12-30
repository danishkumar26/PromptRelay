"""In-memory activity for the local operations console."""
from collections import deque
from datetime import datetime, timezone

activity = deque(maxlen=100)


def record(alias, provider, status, duration):
    activity.appendleft({"time": datetime.now(timezone.utc).isoformat(),
                         "alias": alias or "unknown", "provider": provider or "—",
                         "status": status, "duration_ms": round(duration * 1000, 1)})


def recent():
    return list(activity)[:20]
