"""ASCII tablature rendering, with a position map for click-to-edit and the playback cursor."""

from __future__ import annotations

from dataclasses import dataclass, field

from .. import APP_NAME, __version__
from .tuning import INSTRUMENTS
from .types import Tablature

DISCLAIMER = "Automatic transcription: a starting point. Check and correct it by ear."
LEGEND = "h = hammer-on   p = pull-off   / = slide up   \\ = slide down"


@dataclass
class NoteSpan:
    note_id: int
    line: int
    col_start: int
    col_end: int  # exclusive


@dataclass
class RenderResult:
    text: str
    spans: list[NoteSpan] = field(default_factory=list)
    # tick -> (first_line, last_line, column) of that tick's slot, for the playback cursor
    tick_positions: dict[int, tuple[int, int, int]] = field(default_factory=dict)

    def note_at(self, line: int, col: int) -> int | None:
        for s in self.spans:
            if s.line == line and s.col_start <= col < s.col_end:
                return s.note_id
        # tolerate clicking on the dash right after a number
        for s in self.spans:
            if s.line == line and s.col_start <= col <= s.col_end:
                return s.note_id
        return None


def _cell(n, techniques: bool) -> str:
    mark = n.technique if techniques and n.technique else ""
    return f"{mark}{n.fret}"


def render_ascii(tab: Tablature, *, techniques: bool = True, width: int = 100,
                 header: bool = True) -> RenderResult:
    grid = tab.grid
    tpb = grid.ticks_per_bar
    n_bars = tab.n_bars
    n_str = tab.tuning.n_strings
    labels = tab.tuning.string_labels()
    lab_w = max(len(x) for x in labels)

    # cells[(tick, string)] = (text, note_id)
    cells: dict[tuple[int, int], tuple[str, int]] = {}
    for n in tab.notes:
        if n.string < 0:
            continue
        key = (n.start, n.string)
        if key in cells:  # should not happen after fretting; keep the first
            continue
        cells[key] = (_cell(n, techniques), n.id)

    # width of each tick slot
    slot_w: dict[int, int] = {}
    for (tick, _), (txt, _) in cells.items():
        slot_w[tick] = max(slot_w.get(tick, 1), len(txt))

    def bar_width(b: int) -> int:
        return sum(slot_w.get(b * tpb + i, 1) + 1 for i in range(tpb)) + 1  # +1 for the bar line

    lines: list[str] = []
    spans: list[NoteSpan] = []
    tick_pos: dict[int, tuple[int, int, int]] = {}
    if header:
        inst = INSTRUMENTS.get(tab.instrument)
        lines.append(f"{APP_NAME} {__version__}" + (f" — {tab.title}" if tab.title else ""))
        cap = f"   Capo: {tab.capo}" if tab.capo else ""
        lines.append(f"Instrument: {inst.label if inst else tab.instrument}   "
                     f"Tuning: {tab.tuning.describe()}{cap}")
        lines.append(f"Tempo: {grid.bpm:g} BPM   Time: {grid.beats_per_bar}/{grid.beat_unit}   "
                     f"Grid: 1/{grid.subdivision * 4}")
        if techniques:
            lines.append(LEGEND)
        lines.append(DISCLAIMER)
        lines.append("")

    prefix_w = lab_w + 1  # "e|"
    bar = 0
    while bar < n_bars:
        # choose how many bars fit in this system
        bars = [bar]
        used = prefix_w + bar_width(bar)
        while bar + len(bars) < n_bars and used + bar_width(bar + len(bars)) <= width:
            used += bar_width(bar + len(bars))
            bars.append(bar + len(bars))
        top = len(lines)
        # bar-number line
        num_line = [" "] * used
        col = prefix_w
        for b in bars:
            label = str(b + 1)
            for i, ch in enumerate(label):
                if col + i < used:
                    num_line[col + i] = ch
            col += bar_width(b)
        lines.append("".join(num_line).rstrip())
        string_rows = [[*labels[s].ljust(lab_w), "|"] for s in range(n_str)]
        col = prefix_w
        for b in bars:
            for i in range(tpb):
                tick = b * tpb + i
                w = slot_w.get(tick, 1)
                tick_pos[tick] = (top + 1, top + n_str, col)
                for s in range(n_str):
                    row = string_rows[s]
                    txt, nid = cells.get((tick, s), ("", 0))
                    if txt:
                        line_idx = top + 1 + (n_str - 1 - s)  # highest string on top
                        spans.append(NoteSpan(nid, line_idx, col, col + len(txt)))
                    row.extend((txt or "-").ljust(w, "-") + "-")
                col += w + 1
            for s in range(n_str):
                string_rows[s].append("|")
            col += 1
        for s in reversed(range(n_str)):
            lines.append("".join(string_rows[s]))
        lines.append("")
        bar += len(bars)
    return RenderResult("\n".join(lines).rstrip() + "\n", spans, tick_pos)
