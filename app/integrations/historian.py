"""Read-only historian adapter interface. Implement `read` for the site historian; there is deliberately no write method."""
from abc import ABC, abstractmethod
class HistorianReader(ABC):
    @abstractmethod
    def read(self, tags: list[str], start_utc: str, end_utc: str) -> list[dict]:
        """Return [{tag, event_time_utc, receipt_time_utc, value, quality}] ordered by event time."""
class SqlHistorian(HistorianReader):
    """Generic SQL view reader: (tag, ts, value, quality). The view name is validated; values are bound parameters."""
    def __init__(self, engine, view):
        if not view.replace("_", "").replace(".", "").isalnum(): raise ValueError("invalid view name")
        self.engine, self.view = engine, view
    def read(self, tags, start_utc, end_utc):
        from sqlalchemy import text, bindparam
        q = text(f"SELECT tag, ts, value, quality FROM {self.view} WHERE tag IN :tags AND ts >= :a AND ts < :b ORDER BY ts").bindparams(bindparam("tags", expanding=True))
        with self.engine.connect() as c: return [dict(tag=r[0], event_time_utc=str(r[1]), receipt_time_utc=str(r[1]), value=r[2], quality=r[3]) for r in c.execute(q, dict(tags=tags, a=start_utc, b=end_utc))]
