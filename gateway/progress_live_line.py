"""Line placement on the editable tool-progress card: one live line, always last.

Twin of ``internal/progresscard`` (Go), which states the contract;
``internal/progresscard/testdata/card_scenarios.json`` is asserted against both.
``st`` is the pump's ``TurnRunner._ProgressEditState``. The live line stays out
of ``st.progress_lines``: rows of consecutive responses stay adjacent with no
blank line between them, so the last buffered line is always a real row a (×N)
update may rewrite.
"""

from __future__ import annotations


class LiveLine(str):
    """Queued "request is out right now" line; rows of its response replace it."""


def place_live(st, line: LiveLine) -> None:
    st.live_line = line


def open_row(st) -> None:
    """Call before buffering a new tool row: it takes over the live line's place."""
    st.live_line = None


def card_lines(st) -> list:
    """What the bubble shows: the rows, then the live line."""
    return st.progress_lines + ([st.live_line] if st.live_line else [])


def split_card_lines(lines: list, fits) -> list[list]:
    """Partition ``lines`` into bubbles."""
    groups: list[list] = [[]]
    for line in lines:
        if groups[-1] and not fits(groups[-1] + [line]):
            groups.append([])
        groups[-1].append(line)
    return [group for group in groups if group]


def freeze_card(st) -> None:
    """Editing failed for good: from here each buffered line is its own message."""
    st.progress_lines = card_lines(st)
    if st.live_line:
        st._row_tail, st._row_slices = False, 0
    st.can_edit, st.live_line = False, None
