from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass(frozen=True)
class Detection:
    """One detected object. Box is (x1, y1, x2, y2), normalised to 0..1."""

    cls: str
    box: Tuple[float, float, float, float]
    conf: float = 1.0
    track_id: Optional[int] = None

    @property
    def center(self) -> Tuple[float, float]:
        x1, y1, x2, y2 = self.box
        return ((x1 + x2) / 2, (y1 + y2) / 2)


@dataclass(frozen=True)
class Violation:
    t: float  # seconds since start of stream
    rule_id: str
    sop_ref: str
    message: str
