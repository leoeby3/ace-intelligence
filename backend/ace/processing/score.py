"""Score-string parsing (Sackmann format, winner's perspective).

Examples: "6-3 6-4", "7-6(5) 3-6 7-6(10)", "6-4 2-1 RET", "W/O", "6-7(3) 6-4 [10-8]" (match TB).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_SET_RE = re.compile(r"^\[?(\d+)-(\d+)(?:\((\d+)\))?\]?$")


@dataclass
class ParsedScore:
    sets: list[tuple[int, int]] = field(default_factory=list)  # (winner games, loser games)
    tiebreaks: list[int] = field(default_factory=list)          # +1 winner won TB, -1 loser won TB
    outcome: str = "complete"   # complete / ret / wo / def / unknown
    valid: bool = True

    @property
    def games_w(self) -> int:
        return sum(a for a, _ in self.sets)

    @property
    def games_l(self) -> int:
        return sum(b for _, b in self.sets)

    @property
    def sets_w(self) -> int:
        return sum(1 for a, b in self.sets if a > b)

    @property
    def sets_l(self) -> int:
        return sum(1 for a, b in self.sets if b > a)

    @property
    def n_sets(self) -> int:
        return len(self.sets)

    def went_distance(self, best_of: int) -> bool:
        return self.outcome == "complete" and self.n_sets == best_of


def parse_score(score: object) -> ParsedScore:
    if not isinstance(score, str) or not score.strip():
        return ParsedScore(outcome="unknown", valid=False)
    s = score.strip().upper()
    if "W/O" in s or "WALKOVER" in s or s in ("WO", "W.O."):
        return ParsedScore(outcome="wo")
    outcome = "complete"
    if "RET" in s or "ABD" in s or "ABN" in s:
        outcome = "ret"
    if "DEF" in s or "DISQ" in s:
        outcome = "def"
    tokens = re.sub(r"(RET\.?|RET'D|ABD|ABN|DEF\.?|DISQ|UNFINISHED|PLAYED AND UNFINISHED)", " ", s).split()
    ps = ParsedScore(outcome=outcome)
    for t in tokens:
        m = _SET_RE.match(t)
        if not m:
            ps.valid = False
            continue
        a, b = int(m.group(1)), int(m.group(2))
        if t.startswith("["):  # match tiebreak counts as a 1-0 set
            ps.sets.append((1, 0) if a > b else (0, 1))
            ps.tiebreaks.append(1 if a > b else -1)
            continue
        ps.sets.append((a, b))
        if (a, b) in ((7, 6), (6, 7)) or m.group(3) is not None:
            ps.tiebreaks.append(1 if a > b else -1)
    if not ps.sets and outcome == "complete":
        ps.valid = False
    return ps
