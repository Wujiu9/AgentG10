from datetime import datetime, timezone
from core.contracts import TraceEvent

def record(events, agent, action, status, message='', tool=None):
    events.append(TraceEvent(timestamp=datetime.now(timezone.utc), agent=agent, action=action, status=status, message=message, tool=tool))
