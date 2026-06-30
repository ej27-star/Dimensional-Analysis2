"""Small focused managers: image loading, canvas drawing helpers, and the
in-memory list of user-created measurements."""
from typing import List

import tkinter as tk
from PIL import Image

from .constants import TEMP_MARKER_RADIUS
from .models import Measurement


class ImageManager:
    def __init__(self):
        self.image = None
        self.path = None

    def load(self, path: str):
        self.path = path
        self.image = Image.open(path).convert("RGBA")
        return self.image


class CanvasRenderer:
    def __init__(self, canvas: tk.Canvas, scale: float = 1.0):
        self.canvas = canvas
        self.scale = scale

    def draw_temp_marker(self, image_x: int, image_y: int, color: str, radius: int = TEMP_MARKER_RADIUS):
        x = image_x * self.scale
        y = image_y * self.scale
        return self.canvas.create_oval(
            x - radius, y - radius, x + radius, y + radius, fill=color, outline="", tags=("measurement", "temp_marker")
        )


class MeasurementManager:
    def __init__(self):
        self.measurements: List[Measurement] = []

    def add(self, m: Measurement) -> int:
        idx = len(self.measurements)
        self.measurements.append(m)
        return idx
