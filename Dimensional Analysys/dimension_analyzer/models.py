"""Plain data containers and the one small reusable widget (ToolTip).

Keeping these separate from the analysis/UI code makes them easy to import
and unit test without pulling in tkinter/OpenCV behavior.
"""
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import tkinter as tk

from .constants import DEFAULT_PPI, LINE_COLOR_DEFAULT


class ToolTip:
    """Minimal hover tooltip for any tk widget."""

    def __init__(self, widget, text: str):
        self.widget = widget
        self.text = text
        self.tipwindow = None
        widget.bind("<Enter>", self.show)
        widget.bind("<Leave>", self.hide)
        widget.bind("<ButtonPress>", self.hide)

    def show(self, event=None):
        if self.tipwindow or not self.text:
            return
        x = self.widget.winfo_rootx() + 20
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 10
        self.tipwindow = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        label = tk.Label(
            tw,
            text=self.text,
            justify=tk.LEFT,
            background="#ffffe0",
            relief=tk.SOLID,
            borderwidth=1,
            font=("tahoma", "8", "normal"),
        )
        label.pack(ipadx=2, ipady=2)

    def hide(self, event=None):
        if self.tipwindow:
            self.tipwindow.destroy()
            self.tipwindow = None


class Measurement:
    """A user-created dimension line plus its associated canvas items."""

    def __init__(
        self,
        line_id,
        marker_ids,
        id_text_id,
        distance_text_id,
        coords,
        distance_px,
        distance_in,
        id_label_text,
        distance_label_text,
        color=None,
    ):
        self.line_id = line_id
        self.marker_ids = list(marker_ids)
        self.id_text_id = id_text_id
        self.distance_text_id = distance_text_id
        self.coords = tuple(coords)
        self.distance_px = distance_px
        self.distance_in = distance_in
        self.id_label_text = id_label_text
        self.label_text = distance_label_text
        self.color = color or LINE_COLOR_DEFAULT
        self.item_ids = [line_id] + list(marker_ids) + [id_text_id, distance_text_id]

    # allow legacy dict-like access in existing code while using a class
    def __getitem__(self, key):
        return getattr(self, key)

    def __setitem__(self, key, value):
        setattr(self, key, value)

    def get(self, key, default=None):
        return getattr(self, key, default)

    def as_tuple_coords(self):
        return self.coords


@dataclass
class Point:
    x: int
    y: int


@dataclass
class BoundingBox:
    x1: int
    y1: int
    x2: int
    y2: int

    def as_tuple(self) -> Tuple[int, int, int, int]:
        return (self.x1, self.y1, self.x2, self.y2)


@dataclass
class EdgeSegment:
    coords: List[Tuple[int, int]]
    length_px: float
    type: str = "edge"
    direction: str = "mixed"


@dataclass
class HoleFeature:
    bbox: BoundingBox
    diameter_px: int
    area_px: Optional[int] = None


@dataclass
class AnalysisResult:
    segments: List[EdgeSegment] = field(default_factory=list)
    holes: List[HoleFeature] = field(default_factory=list)

    def summary(self) -> str:
        parts = []
        if self.segments:
            parts.append(f"Segments: {len(self.segments)}")
        if self.holes:
            parts.append(f"Holes: {len(self.holes)}")
        return " | ".join(parts)


@dataclass
class Calibration:
    ppi: float = DEFAULT_PPI

    def calibrate_from_pixels(self, px_dist: float, real_inches: float) -> float:
        if real_inches <= 0:
            return self.ppi
        self.ppi = px_dist / float(real_inches)
        return self.ppi


@dataclass
class Settings:
    ppi: float = DEFAULT_PPI
    text_size: int = 16
    min_contour_area: int = 50
    sigma: float = 0.33
    morph_iters: int = 2
    threshold: int = 100
    max_edge_angle_deg: float = 20.0
    line_color: str = LINE_COLOR_DEFAULT


@dataclass
class Session:
    measurements: List[Measurement] = field(default_factory=list)
    image_path: Optional[str] = None
