"""The Task record."""
import dataclasses
import datetime
from typing import Optional, Tuple


@dataclasses.dataclass(frozen=True)
class Task:
    id: int
    title: str
    done: bool = False
    due: Optional[datetime.date] = None
    priority: int = 3
    tags: Tuple[str, ...] = ()
    assignee: Optional[str] = None
    repeat: Optional[str] = None

    def completed(self):
        return dataclasses.replace(self, done=True)
