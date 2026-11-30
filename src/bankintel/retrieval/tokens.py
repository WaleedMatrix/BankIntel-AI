"""Lightweight, versioned token counting boundary."""

from typing import Literal, Protocol


class TokenCounter(Protocol):
    @property
    def method(self) -> str: ...

    @property
    def kind(self) -> Literal["estimated", "exact"]: ...

    def count(self, text: str) -> int:
        """Return a deterministic nonnegative count, with zero for empty input."""
        ...


class CodePointEstimate:
    method = "unicode-four-v1"
    kind: Literal["estimated", "exact"] = "estimated"

    def count(self, text: str) -> int:
        """Estimate one token per four Unicode code points, rounded up."""
        return (len(text) + 3) // 4


def fitting_prefix(text: str, offset: int, prefix: str, limit: int, counter: TokenCounter) -> int:
    """Find a fitting prefix. Nonmonotone counters can leave unused capacity."""
    low, high = 0, min(len(text) - offset, max(1, limit))
    remaining = len(text) - offset
    while high < remaining and counter.count(prefix + text[offset : offset + high]) <= limit:
        low, high = high, min(remaining, high * 2)
    while low < high:
        middle = (low + high + 1) // 2
        if counter.count(prefix + text[offset : offset + middle]) <= limit:
            low = middle
        else:
            high = middle - 1
    return low


def fitting_suffix(text: str, limit: int, counter: TokenCounter) -> int:
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if counter.count(text[-middle:]) <= limit:
            low = middle
        else:
            high = middle - 1
    return low
