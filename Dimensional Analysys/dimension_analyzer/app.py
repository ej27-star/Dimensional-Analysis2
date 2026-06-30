"""Main application class: owns app state and wires together the
ImageManager/AnalysisEngine/MeasurementManager plus the two UI mixins.

All canvas event handling, measurement creation/editing, undo/redo,
calibration, and analysis-overlay logic live here since they all operate on
shared app state (self.measurements, self.scale, self.image, etc.).
"""
import math
import os
from typing import List, Tuple

import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, simpledialog

from PIL import Image, ImageTk

from .analysis_engine import AnalysisEngine
from .constants import (
    DEFAULT_MIN_CONTOUR_AREA,
    DEFAULT_PPI,
    DEFAULT_SIGMA,
    DEFAULT_MORPH_ITERS,
    DEFAULT_TEXT_SIZE,
    LINE_COLOR_DEFAULT,
    MAX_SCALE,
    MIN_SCALE,
    TEMP_MARKER_RADIUS,
)
from .managers import CanvasRenderer, ImageManager, MeasurementManager
from .models import Calibration, Measurement, Settings
from .ui_canvas import CanvasMixin
from .ui_controls import ControlsMixin


class DimensionAnalyzerApp(ControlsMixin, CanvasMixin):
    def __init__(self, root):
        self.root = root
        self.root.title("Sample Dimension Analyzer")
        self.root.geometry("1080x820")
        self.root.resizable(True, True)

        self.image = None
        self.tk_image = None
        self.analysis_overlay = None
        self.analysis_overlay_tk = None
        self.analysis_segments = []
        self.hole_features = []
        self.canvas_image_id = None
        self.scale = 1.0
        self.min_scale = MIN_SCALE
        self.max_scale = MAX_SCALE
        self.image_path = None
        self.line_color = LINE_COLOR_DEFAULT
        self.text_size = DEFAULT_TEXT_SIZE
        self.ppi = DEFAULT_PPI
        self.min_contour_area = DEFAULT_MIN_CONTOUR_AREA
        self.sigma = DEFAULT_SIGMA
        self.morph_iters = DEFAULT_MORPH_ITERS
        self.threshold = 100
        self.max_edge_angle_deg = 20.0
        self.calibrating = False
        self.advanced_visible = False
        self.drag_state = {"measurement_index": None, "endpoint": None}
        self.item_to_measurement = {}
        self.selected_measurement_index = None
        self.show_edges_var = tk.BooleanVar(value=True)
        self.show_holes_var = tk.BooleanVar(value=True)
        self.points = []
        self.tool_mode_var = tk.StringVar(value="create_line")
        self.temp_shape_id = None
        self.temp_poly_ids = []
        self.measurement_manager = MeasurementManager()
        self.measurements = self.measurement_manager.measurements
        self.image_manager = ImageManager()
        self.analysis_engine = AnalysisEngine(Settings())
        self.canvas_renderer = None
        self.calibration = Calibration(self.ppi)
        self.temp_marker_id = None
        self.analysis_summary = ""
        self.selected_analysis_edge_index = None
        self.undo_stack = []
        self.redo_stack = []

        self.create_controls()
        self.create_canvas()
        self.bind_shortcuts()
        # bind canvas renderer now canvas exists
        if hasattr(self, "canvas"):
            self.canvas_renderer = CanvasRenderer(self.canvas, scale=self.scale)

    

    def load_image(self):
        path = filedialog.askopenfilename(
            title="Select an image file",
            filetypes=[
                ("Image files", "*.png *.jpg *.jpeg *.bmp *.tiff *.gif"),
                ("All files", "*"),
            ],
        )
        if not path:
            return

        try:
            image = Image.open(path).convert("RGBA")
        except Exception as exc:
            messagebox.showerror("Load failed", f"Unable to open image:\n{exc}")
            return

        self.image_path = path
        self.image = image
        self.points.clear()
        self.measurements.clear()
        self.temp_marker_id = None
        self.clear_analysis()
        self.scale = 1.0
        self.ppi = self.ppi_var.get()
        self.update_canvas_image()
        self.update_status()

    def update_ppi(self):
        try:
            value = float(self.ppi_var.get())
            if value > 0:
                self.ppi = value
        except ValueError:
            self.ppi = 96.0
            self.ppi_var.set(self.ppi)
        self.redraw_measurements()
        self.update_status()

    def update_sigma(self):
        try:
            v = float(self.sigma_var.get())
            if 0.01 <= v <= 1.0:
                self.sigma = v
        except ValueError:
            self.sigma = 0.33
            self.sigma_var.set(self.sigma)
        self.analysis_engine.settings.sigma = self.sigma
        self.redraw_analysis()
        self.update_status()

    def update_morph_iters(self):
        try:
            v = int(self.morph_var.get())
            if v >= 0:
                self.morph_iters = v
        except ValueError:
            self.morph_iters = 2
            self.morph_var.set(self.morph_iters)
        self.analysis_engine.settings.morph_iters = self.morph_iters
        self.redraw_analysis()
        self.update_status()

    def update_threshold(self):
        try:
            v = int(self.threshold_var.get())
            if 1 <= v <= 255:
                self.threshold = v
        except ValueError:
            self.threshold = 100
            self.threshold_var.set(self.threshold)
        self.analysis_engine.settings.threshold = self.threshold
        self.redraw_analysis()
        self.update_status()

    def update_max_edge_angle(self):
        try:
            v = float(self.max_edge_angle_var.get())
            if 0 < v <= 90:
                self.max_edge_angle_deg = v
        except ValueError:
            self.max_edge_angle_deg = 20.0
            self.max_edge_angle_var.set(self.max_edge_angle_deg)
        self.analysis_engine.settings.max_edge_angle_deg = self.max_edge_angle_deg
        self.redraw_analysis()
        self.update_status()

    def start_calibration(self):
        if self.image is None:
            messagebox.showinfo("Calibrate", "Load an image first.")
            return
        self.calibrating = True
        self.points.clear()
        self.update_status("Calibration: click two points on a known-length feature.")

    def update_min_area(self):
        try:
            v = int(self.min_area_var.get())
            if v > 0:
                self.min_contour_area = v
        except ValueError:
            self.min_contour_area = 50
            self.min_area_var.set(self.min_contour_area)
        self.redraw_analysis()
        self.update_status()

    def update_canvas_image(self):
        if self.image is None:
            return

        canvas_width = max(self.canvas.winfo_width(), 640)
        canvas_height = max(self.canvas.winfo_height(), 480)
        image_width, image_height = self.image.size

        self.scale = min(max(self.scale, self.min_scale), self.max_scale)
        display_width = int(image_width * self.scale)
        display_height = int(image_height * self.scale)

        resized = self.image.resize((display_width, display_height), Image.LANCZOS)
        self.tk_image = ImageTk.PhotoImage(resized)

        self.canvas.delete("image_layer", "image_border", "analysis_layer")
        self.canvas_image_id = self.canvas.create_image(0, 0, image=self.tk_image, anchor="nw", tags=("image_layer",))
        self.canvas.config(scrollregion=(0, 0, display_width, display_height))

        self.canvas.image_width = display_width
        self.canvas.image_height = display_height

        self.draw_image_border()
        self.redraw_analysis()
        self.redraw_measurements()
        self.canvas.tag_raise("analysis_vector")
        self.canvas.tag_raise("measurement")

    def draw_image_border(self):
        if self.image is None:
            return
        self.canvas.create_rectangle(
            0,
            0,
            self.canvas.image_width,
            self.canvas.image_height,
            outline="#444",
            width=2,
            tags=("image_border",),
        )

    def choose_color(self):
        chosen = colorchooser.askcolor(title="Choose dimension line color", initialcolor=self.line_color)
        if chosen and chosen[1]:
            self.line_color = chosen[1]
            self.update_measurement_styles()
            self.update_status()

    def update_text_size(self):
        try:
            self.text_size = int(self.text_size_var.get())
        except ValueError:
            self.text_size = 16
            self.text_size_var.set(self.text_size)
        self.update_measurement_styles()

    def clear_measurements(self):
        if self.measurements:
            self.push_undo_state()
        self.canvas.delete("measurement")
        self.measurements.clear()
        self.item_to_measurement.clear()
        self.points.clear()
        self.temp_marker_id = None
        self.update_status()

    def bind_shortcuts(self):
        self.root.bind_all("<Control-z>", self.handle_undo)
        self.root.bind_all("<Control-Z>", self.handle_undo)
        self.root.bind_all("<Control-y>", self.handle_redo)
        self.root.bind_all("<Control-Y>", self.handle_redo)
        self.root.bind_all("<Control-o>", lambda event: self.load_image())
        self.root.bind_all("<Control-O>", lambda event: self.load_image())
        self.root.bind_all("<Delete>", lambda event: self.delete_selected_measurement())
        self.root.bind_all("<Escape>", lambda event: self.clear_temp_shape())
        self.root.bind_all("<Control-r>", lambda event: self.run_analysis())
        self.root.bind_all("<Control-R>", lambda event: self.run_analysis())

    def _snapshot_measurements(self):
        return [
            {
                "coords": measurement.coords,
                "label_text": measurement.label_text,
                "id_label_text": measurement.id_label_text,
                "color": measurement.color,
            }
            for measurement in self.measurements
        ]

    def restore_measurements_from_snapshot(self, snapshot):
        self.canvas.delete("measurement")
        self.measurements.clear()
        self.item_to_measurement.clear()
        for entry in snapshot:
            coords = entry["coords"]
            idx = self.add_measurement(
                (coords[0], coords[1]),
                (coords[2], coords[3]),
                label_text=entry["label_text"],
                record_undo=False,
            )
            measurement = self.measurements[idx]
            measurement.id_label_text = entry["id_label_text"]
            if measurement.id_label_text:
                self.canvas.itemconfigure(measurement.id_text_id, text=measurement.id_label_text)
            measurement.color = entry["color"]
            self.update_measurement_styles()

    def push_undo_state(self):
        self.undo_stack.append(self._snapshot_measurements())
        self.redo_stack.clear()
        if len(self.undo_stack) > 50:
            self.undo_stack.pop(0)

    def handle_undo(self, event=None):
        if not self.undo_stack:
            return "break"
        self.redo_stack.append(self._snapshot_measurements())
        snapshot = self.undo_stack.pop()
        self.restore_measurements_from_snapshot(snapshot)
        self.update_status("Undo")
        return "break"

    def handle_redo(self, event=None):
        if not self.redo_stack:
            return "break"
        self.undo_stack.append(self._snapshot_measurements())
        snapshot = self.redo_stack.pop()
        self.restore_measurements_from_snapshot(snapshot)
        self.update_status("Redo")
        return "break"

    def clear_analysis(self):
        self.canvas.delete("analysis_layer")
        self.canvas.delete("analysis_vector")
        self.analysis_overlay = None
        self.analysis_overlay_tk = None
        self.analysis_segments.clear()
        self.hole_features.clear()
        self.analysis_summary = ""
        self.update_status()

    def on_canvas_click(self, event):
        if self.image is None:
            return

        canvas_x = self.canvas.canvasx(event.x)
        canvas_y = self.canvas.canvasy(event.y)
        image_x = int(canvas_x / self.scale)
        image_y = int(canvas_y / self.scale)

        if image_x < 0 or image_y < 0 or image_x > self.image.width or image_y > self.image.height:
            return

        # If calibrating, use the two-click flow to set PPI
        if self.calibrating:
            self.points.append((image_x, image_y))
            if len(self.points) == 1:
                if self.temp_marker_id is not None:
                    self.canvas.delete(self.temp_marker_id)
                display_x = image_x * self.scale
                display_y = image_y * self.scale
                self.temp_marker_id = self.canvas.create_oval(
                    display_x - 4,
                    display_y - 4,
                    display_x + 4,
                    display_y + 4,
                    fill=self.line_color,
                    outline="",
                    tags=("measurement",),
                )
                self.update_status(
                    f"Calibration point 1 set at ({image_x}, {image_y}). Click second point."
                )
                return

            if len(self.points) == 2:
                if self.temp_marker_id is not None:
                    self.canvas.delete(self.temp_marker_id)
                    self.temp_marker_id = None
                (x1, y1), (x2, y2) = self.points
                px_dist = math.hypot(x2 - x1, y2 - y1)
                # ask user for real-world length in inches
                val = simpledialog.askfloat("Calibrate", "Enter real-world length for selected line (in inches):", minvalue=0.0)
                if val and val > 0:
                    self.ppi = px_dist / float(val)
                    self.ppi_var.set(self.ppi)
                    self.calibrating = False
                    self.points.clear()
                    self.redraw_measurements()
                    self.update_status(f"Calibrated: {self.ppi:.2f} px/in")
                else:
                    self.calibrating = False
                    self.points.clear()
                    self.update_status("Calibration cancelled.")
                return

        # Mode-aware behavior
        mode = getattr(self, 'tool_mode_var', None) and self.tool_mode_var.get()

        if mode in (None, 'create_line'):
            # Normal measurement flow
            self.points.append((image_x, image_y))
            if len(self.points) == 1:
                if self.temp_marker_id is not None:
                    self.canvas.delete(self.temp_marker_id)
                display_x = image_x * self.scale
                display_y = image_y * self.scale
                self.temp_marker_id = self.canvas.create_oval(
                    display_x - 4,
                    display_y - 4,
                    display_x + 4,
                    display_y + 4,
                    fill=self.line_color,
                    outline="",
                    tags=("measurement",),
                )
                self.update_status(
                    f"Point 1 set at ({image_x}, {image_y}). Click second point to measure."
                )
                return

            if len(self.points) == 2:
                if self.temp_marker_id is not None:
                    self.canvas.delete(self.temp_marker_id)
                    self.temp_marker_id = None
                self.add_measurement(self.points[0], self.points[1])
                self.points.clear()
                return

        elif mode == 'cursor':
            # cursor does nothing on empty canvas click
            try:
                self.points.clear()
            except Exception:
                self.points = []
            return

        elif mode == 'rectangle':
            # two-click rectangle: show a preview then create a horizontal measurement across center
            self.points.append((image_x, image_y))
            if len(self.points) == 1:
                self.clear_temp_shape()
                display_x = image_x * self.scale
                display_y = image_y * self.scale
                self.temp_shape_id = self.canvas.create_rectangle(display_x - 2, display_y - 2, display_x + 2, display_y + 2, outline=self.line_color, tags=("temp",))
                self.update_status("Rectangle: select opposite corner")
                return
            else:
                p1 = self.points[0]
                p2 = (image_x, image_y)
                x1, y1 = p1
                x2, y2 = p2
                minx, maxx = min(x1, x2), max(x1, x2)
                midy = int((y1 + y2) / 2)
                self.add_measurement((minx, midy), (maxx, midy))
                self.clear_temp_shape()
                self.points.clear()
                return

        elif mode in ('polygon', 'curve'):
            # append polygon/curve points; finish via right-click or close loop
            if len(self.points) >= 3:
                first_x, first_y = self.points[0]
                dist_to_first = math.hypot(image_x - first_x, image_y - first_y)
                if dist_to_first <= 8:
                    # close polygon
                    self.finish_polygon(mode)
                    return

            self.points.append((image_x, image_y))
            display_x = image_x * self.scale
            display_y = image_y * self.scale
            point_id = self.canvas.create_oval(display_x - 4, display_y - 4, display_x + 4, display_y + 4, fill=self.line_color, tags=("poly_point",))
            self.temp_poly_ids.append(point_id)
            if len(self.points) >= 2:
                x1, y1 = self.points[-2]
                x2, y2 = self.points[-1]
                line_id = self.canvas.create_line(x1 * self.scale, y1 * self.scale, x2 * self.scale, y2 * self.scale, fill=self.line_color, dash=(3, 2), tags=("poly_line",))
                self.temp_poly_ids.append(line_id)
            self.update_status(f"{mode}: points={len(self.points)}; right-click or click first point to close")
            return

    def add_measurement(self, point1, point2, label_text=None, record_undo=True):
        if record_undo:
            self.push_undo_state()
        image_x1, image_y1 = point1
        image_x2, image_y2 = point2
        display_x1 = image_x1 * self.scale
        display_y1 = image_y1 * self.scale
        display_x2 = image_x2 * self.scale
        display_y2 = image_y2 * self.scale

        line = self.canvas.create_line(
            display_x1,
            display_y1,
            display_x2,
            display_y2,
            fill=self.line_color,
            width=3,
            tags=("measurement",),
        )

        marker1 = self.canvas.create_oval(
            display_x1 - TEMP_MARKER_RADIUS,
            display_y1 - TEMP_MARKER_RADIUS,
            display_x1 + TEMP_MARKER_RADIUS,
            display_y1 + TEMP_MARKER_RADIUS,
            fill=self.line_color,
            outline="",
            tags=("measurement",),
        )
        marker2 = self.canvas.create_oval(
            display_x2 - TEMP_MARKER_RADIUS,
            display_y2 - TEMP_MARKER_RADIUS,
            display_x2 + TEMP_MARKER_RADIUS,
            display_y2 + TEMP_MARKER_RADIUS,
            fill=self.line_color,
            outline="",
            tags=("measurement",),
        )

        distance_px = ((image_x2 - image_x1) ** 2 + (image_y2 - image_y1) ** 2) ** 0.5
        distance_in = distance_px / self.ppi if self.ppi > 0 else 0
        distance_text = label_text if label_text is not None else f"{distance_px:.1f} px / {distance_in:.3f} in"
        mid_x = (display_x1 + display_x2) / 2
        mid_y = (display_y1 + display_y2) / 2

        id_label_text = ""
        id_text_id = self.canvas.create_text(
            mid_x,
            mid_y - 32,
            text=id_label_text,
            fill=self.line_color,
            font=("Arial", max(10, self.text_size - 2), "normal"),
            tags=("measurement",),
        )

        distance_text_id = self.canvas.create_text(
            mid_x,
            mid_y - 12,
            text=distance_text,
            fill=self.line_color,
            font=("Arial", self.text_size, "bold"),
            tags=("measurement",),
        )

        index = len(self.measurements)
        measurement = Measurement(
            line_id=line,
            marker_ids=[marker1, marker2],
            id_text_id=id_text_id,
            distance_text_id=distance_text_id,
            coords=(image_x1, image_y1, image_x2, image_y2),
            distance_px=distance_px,
            distance_in=distance_in,
            id_label_text=id_label_text,
            distance_label_text=distance_text,
            color=self.line_color,
        )
        self.measurements.append(measurement)
        for item in measurement.item_ids:
            self.item_to_measurement[item] = index

        self.update_status(
            f"Image: {os.path.basename(self.image_path)} | "
            f"Size: {self.image.width} x {self.image.height} px | "
            f"{distance_text}"
        )
        return index

    def redraw_measurements(self):
        self.canvas.delete("measurement")
        self.temp_marker_id = None
        old_measurements = self.measurements[:]
        self.measurements.clear()
        self.item_to_measurement.clear()
        for measurement in old_measurements:
            x1, y1, x2, y2 = measurement.coords
            idx = self.add_measurement((x1, y1), (x2, y2), label_text=measurement.label_text)
            # restore id label text and color
            new_m = self.measurements[idx]
            new_m.id_label_text = measurement.id_label_text
            if new_m.id_label_text:
                self.canvas.itemconfigure(new_m.id_text_id, text=new_m.id_label_text)
            new_m.color = measurement.color
            self.update_measurement_styles()

    def update_measurement_styles(self):
        for measurement in self.measurements:
            col = getattr(measurement, "color", self.line_color)
            self.canvas.itemconfigure(measurement.line_id, fill=col)
            # distance text
            self.canvas.itemconfigure(
                measurement.distance_text_id,
                fill=col,
                font=("Arial", self.text_size, "bold"),
            )
            # id text
            self.canvas.itemconfigure(
                measurement.id_text_id,
                fill=col,
                font=("Arial", max(10, self.text_size - 2), "normal"),
            )
            for marker_id in measurement.marker_ids:
                self.canvas.itemconfigure(marker_id, fill=col)

    def update_report(self):
        self.report_summary_label.config(text=self.analysis_summary or "No analysis yet.")
        self.report_tree.delete(*self.report_tree.get_children())
        if self.analysis_segments:
            for index, segment in enumerate(self.analysis_segments):
                coords = segment.coords
                coord_str = " ".join(f"{i+1}:{pt}" for i, pt in enumerate(coords))
                self.report_tree.insert(
                    "",
                    "end",
                    iid=f"edge_{index}",
                    values=("Edge", coord_str, f"{segment.length_px:.1f}px"),
                )

        if self.hole_features:
            for index, hole in enumerate(self.hole_features):
                self.report_tree.insert(
                    "",
                    "end",
                    iid=f"hole_{index}",
                    values=("Hole", f"{hole.bbox.as_tuple()}", f"{hole.diameter_px}px"),
                )

        if not self.analysis_segments and not self.hole_features:
            self.report_tree.insert("", "end", values=("None", "", ""))

    def on_report_select(self, event):
        selected = self.report_tree.selection()
        if not selected:
            self.selected_analysis_edge_index = None
            self.redraw_analysis()
            return
        item_id = selected[0]
        self.update_status(f"Selected report item: {item_id}")
        if item_id.startswith("edge_"):
            self.selected_analysis_edge_index = int(item_id.split("_")[1])
        else:
            self.selected_analysis_edge_index = None
        self.redraw_analysis()

    def on_report_right_click(self, event):
        iid = self.report_tree.identify_row(event.y)
        if not iid:
            return
        # select the row
        self.report_tree.selection_set(iid)
        self.report_menu.tk_popup(event.x_root, event.y_root)

    def create_measurement_from_report(self):
        selected = self.report_tree.selection()
        if not selected:
            messagebox.showinfo("Create measurement", "No report item selected.")
            return

        item_id = selected[0]
        if item_id.startswith("edge_"):
            idx = int(item_id.split("_")[1])
            if idx < 0 or idx >= len(self.analysis_segments):
                return
            seg = self.analysis_segments[idx]
            if len(seg.coords) >= 2:
                p1 = seg.coords[0]
                p2 = seg.coords[-1]
            else:
                p1 = seg.coords[0]
                p2 = seg.coords[0]
            self.push_undo_state()
            self.add_measurement((int(p1[0]), int(p1[1])), (int(p2[0]), int(p2[1])), record_undo=False)
            self.update_status(f"Measurement created from report item {item_id}.")
            return

        if item_id.startswith("hole_"):
            idx = int(item_id.split("_")[1])
            if idx < 0 or idx >= len(self.hole_features):
                return
            hole = self.hole_features[idx]
            minx, miny, maxx, maxy = hole.bbox.as_tuple()
            midy = int((miny + maxy) / 2)
            self.add_measurement((minx, midy), (maxx, midy))
            self.update_status(f"Measurement created from report item {item_id}.")
            return

        messagebox.showinfo("Create measurement", "Unable to create measurement from selected report item.")

    def on_tool_mode_changed(self):
        # reset any in-progress actions when changing tool
        mode = self.tool_mode_var.get()
        self.clear_temp_shape()
        try:
            self.points.clear()
        except Exception:
            self.points = []
        self.update_status(f"Tool: {mode}")

    def clear_temp_shape(self):
        if getattr(self, 'temp_shape_id', None) is not None:
            try:
                self.canvas.delete(self.temp_shape_id)
            except Exception:
                pass
            self.temp_shape_id = None
        if getattr(self, 'temp_poly_ids', None):
            for obj_id in self.temp_poly_ids:
                try:
                    self.canvas.delete(obj_id)
                except Exception:
                    pass
            self.temp_poly_ids.clear()
        try:
            self.points.clear()
        except Exception:
            self.points = []
        self.update_status("Temp shape cleared")

    def finish_polygon(self, mode):
        if len(self.points) < 3:
            return
        pts = list(self.points)
        first = pts[0]
        last = pts[-1]
        close_line = self.canvas.create_line(
            last[0] * self.scale,
            last[1] * self.scale,
            first[0] * self.scale,
            first[1] * self.scale,
            fill=self.line_color,
            dash=(3, 2),
            tags=("poly_line",),
        )
        self.temp_poly_ids.append(close_line)
        for i in range(len(pts)):
            p1 = pts[i]
            p2 = pts[(i + 1) % len(pts)]
            self.add_measurement((int(p1[0]), int(p1[1])), (int(p2[0]), int(p2[1])))
        self.clear_temp_shape()
        self.update_status(f"{mode} closed: created {len(pts)} segments")

    def toggle_advanced_panel(self):
        self.advanced_visible = not self.advanced_visible
        if self.advanced_visible:
            self.advanced_frame.pack(fill=tk.X, pady=(0, 4))
            self.advanced_toggle_button.config(text="Advanced Settings ◂")
        else:
            self.advanced_frame.pack_forget()
            self.advanced_toggle_button.config(text="Advanced Settings ▸")

    def on_canvas_left_press(self, event):
        if self.image is None:
            return
        canvas_x = self.canvas.canvasx(event.x)
        canvas_y = self.canvas.canvasy(event.y)

        # Prefer hit-testing overlapping items at the click point to determine
        # whether the user clicked a measurement. iterate topmost first.
        items = list(self.canvas.find_overlapping(canvas_x, canvas_y, canvas_x, canvas_y))
        for item_id in reversed(items):
            if item_id in self.item_to_measurement:
                measurement_index = self.item_to_measurement[item_id]
                self.selected_measurement_index = measurement_index
                measurement = self.measurements[measurement_index]
                endpoint = None
                if item_id == measurement.marker_ids[0]:
                    endpoint = 0
                elif item_id == measurement.marker_ids[1]:
                    endpoint = 1
                self.drag_state = {
                    "measurement_index": measurement_index,
                    "endpoint": endpoint,
                    "start_x": canvas_x,
                    "start_y": canvas_y,
                }
                return

        # Not clicking an existing measurement -> start (or continue) measurement flow
        self.on_canvas_click(event)

    def on_canvas_left_move(self, event):
        if self.drag_state["measurement_index"] is None:
            return

        canvas_x = self.canvas.canvasx(event.x)
        canvas_y = self.canvas.canvasy(event.y)
        measurement = self.measurements[self.drag_state["measurement_index"]]
        x1, y1, x2, y2 = measurement.coords

        if self.drag_state["endpoint"] is None:
            dx = (canvas_x - self.drag_state["start_x"]) / self.scale
            dy = (canvas_y - self.drag_state["start_y"]) / self.scale
            x1 += dx
            y1 += dy
            x2 += dx
            y2 += dy
            self.drag_state["start_x"] = canvas_x
            self.drag_state["start_y"] = canvas_y
        elif self.drag_state["endpoint"] == 0:
            x1 = int(canvas_x / self.scale)
            y1 = int(canvas_y / self.scale)
        else:
            x2 = int(canvas_x / self.scale)
            y2 = int(canvas_y / self.scale)

        x1 = max(0, min(x1, self.image.width))
        y1 = max(0, min(y1, self.image.height))
        x2 = max(0, min(x2, self.image.width))
        y2 = max(0, min(y2, self.image.height))

        measurement.coords = (int(x1), int(y1), int(x2), int(y2))
        measurement.distance_px = math.hypot(x2 - x1, y2 - y1)
        measurement.distance_in = measurement.distance_px / self.ppi if self.ppi > 0 else 0
        measurement.label_text = f"{measurement.distance_px:.1f} px / {measurement.distance_in:.3f} in"

        display_x1 = x1 * self.scale
        display_y1 = y1 * self.scale
        display_x2 = x2 * self.scale
        display_y2 = y2 * self.scale

        self.canvas.coords(measurement.line_id, display_x1, display_y1, display_x2, display_y2)
        self.canvas.coords(
            measurement.marker_ids[0],
            display_x1 - TEMP_MARKER_RADIUS,
            display_y1 - TEMP_MARKER_RADIUS,
            display_x1 + TEMP_MARKER_RADIUS,
            display_y1 + TEMP_MARKER_RADIUS,
        )
        self.canvas.coords(
            measurement.marker_ids[1],
            display_x2 - TEMP_MARKER_RADIUS,
            display_y2 - TEMP_MARKER_RADIUS,
            display_x2 + TEMP_MARKER_RADIUS,
            display_y2 + TEMP_MARKER_RADIUS,
        )
        # move distance label
        self.canvas.coords(
            measurement.distance_text_id,
            (display_x1 + display_x2) / 2,
            (display_y1 + display_y2) / 2 - 12,
        )
        self.canvas.itemconfigure(measurement.distance_text_id, text=measurement.label_text)

        self.canvas.coords(
            measurement.id_text_id,
            (display_x1 + display_x2) / 2,
            (display_y1 + display_y2) / 2 - 32,
        )

    def on_canvas_left_release(self, event):
        self.drag_state = {"measurement_index": None, "endpoint": None}

    def on_canvas_right_click(self, event):
        if self.image is None:
            return
        mode = getattr(self, 'tool_mode_var', None) and self.tool_mode_var.get()

        clicked = self.canvas.find_withtag("current")
        if not clicked:
             if mode in ('polygon', 'curve') and len(self.points) >= 3:
                 self.finish_polygon(mode)

    def delete_selected_measurement(self):
        if self.selected_measurement_index is None or self.selected_measurement_index >= len(self.measurements):
            return

        del self.measurements[self.selected_measurement_index]
        self.canvas.delete("measurement")
        self.item_to_measurement.clear()
        old_measurements = self.measurements[:]
        self.measurements.clear()
        for measurement in old_measurements:
            x1, y1, x2, y2 = measurement.coords
            self.add_measurement((x1, y1), (x2, y2), label_text=measurement.label_text)
        self.selected_measurement_index = None

    def edit_selected_measurement_label(self):
        if self.selected_measurement_index is None or self.selected_measurement_index >= len(self.measurements):
            messagebox.showinfo("Edit ID label", "No measurement selected.")
            return

        measurement = self.measurements[self.selected_measurement_index]
        current_label = measurement.id_label_text
        new_label = simpledialog.askstring("Edit ID Label", "ID text:", initialvalue=current_label)
        if new_label is None:
            return

        measurement.id_label_text = new_label
        self.canvas.itemconfigure(measurement.id_text_id, text=new_label)

    def change_selected_measurement_color(self):
        if self.selected_measurement_index is None or self.selected_measurement_index >= len(self.measurements):
            messagebox.showinfo("Change color", "No measurement selected.")
            return
        measurement = self.measurements[self.selected_measurement_index]
        initial = measurement.color if getattr(measurement, "color", None) else self.line_color
        color = colorchooser.askcolor(title="Choose color", initialcolor=initial)[1]
        if not color:
            return
        measurement.color = color
        # apply color to items directly to avoid relying solely on style sweep
        try:
            self.canvas.itemconfigure(measurement.line_id, fill=color)
        except Exception:
            pass
        try:
            for m_id in measurement.marker_ids:
                self.canvas.itemconfigure(m_id, fill=color)
        except Exception:
            pass
        try:
            self.canvas.itemconfigure(measurement.distance_text_id, fill=color)
            self.canvas.itemconfigure(measurement.id_text_id, fill=color)
        except Exception:
            pass
        # also refresh global styles
        self.update_measurement_styles()

    def on_mousewheel(self, event):
        if event.state & 0x0004:
            return
        delta = -1 if event.delta > 0 else 1
        self.canvas.yview_scroll(delta, "units")

    def on_shift_mousewheel(self, event):
        delta = -1 if event.delta > 0 else 1
        self.canvas.xview_scroll(delta, "units")

    def on_zoom(self, event):
        zoom_factor = 1.1 if event.delta > 0 else 0.9
        self.zoom(zoom_factor, event.x, event.y)

    def zoom(self, factor, center_x, center_y):
        if self.image is None:
            return

        old_scale = self.scale
        new_scale = min(max(self.scale * factor, self.min_scale), self.max_scale)
        if abs(new_scale - old_scale) < 1e-6:
            return

        canvas_x = self.canvas.canvasx(center_x)
        canvas_y = self.canvas.canvasy(center_y)
        rel_x = canvas_x / (self.canvas.image_width or 1)
        rel_y = canvas_y / (self.canvas.image_height or 1)

        self.scale = new_scale
        self.update_canvas_image()

        if self.canvas.image_width > 0 and self.canvas.image_height > 0:
            self.canvas.xview_moveto(max(0, min(1, rel_x)))
            self.canvas.yview_moveto(max(0, min(1, rel_y)))

    def _analysis_label_position(self, coords: List[Tuple[int, int]]) -> Tuple[float, float]:
        if not coords:
            return 0.0, 0.0
        if len(coords) == 1:
            x, y = coords[0]
            return x, y - 10

        xs = [x for x, _ in coords]
        ys = [y for _, y in coords]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        width = max_x - min_x
        height = max_y - min_y

        if width >= height:
            if coords[-1][0] >= coords[0][0]:
                return max_x + 18, (min_y + max_y) / 2 - 10
            return min_x - 18, (min_y + max_y) / 2 - 10

        return (min_x + max_x) / 2, min_y - 12

    def run_analysis(self):
        if self.image is None:
            return

        if not self.show_edges_var.get() and not self.show_holes_var.get():
            messagebox.showinfo("Analysis", "Select at least one option: Show edges or Show holes.")
            return

        self.build_analysis_overlay()
        self.update_analysis_overlay()
        self.update_status()

    def build_analysis_overlay(self):
        # Delegate analysis to AnalysisEngine to centralize logic and testing
        if self.image is None:
            self.analysis_overlay = None
            self.analysis_segments = []
            self.hole_features = []
            self.analysis_summary = ""
            return

        self.analysis_engine.settings.sigma = self.sigma
        self.analysis_engine.settings.morph_iters = self.morph_iters
        self.analysis_engine.settings.min_contour_area = self.min_contour_area
        self.analysis_engine.settings.threshold = self.threshold
        self.analysis_engine.settings.max_edge_angle_deg = self.max_edge_angle_deg

        overlay_img, result = self.analysis_engine.analyze(self.image)

        # Respect UI toggles
        self.analysis_segments = result.segments if self.show_edges_var.get() else []
        self.hole_features = result.holes if self.show_holes_var.get() else []
        self.selected_analysis_edge_index = None

        self.analysis_overlay = overlay_img
        self.analysis_summary = result.summary()
        self.update_report()

    def update_analysis_overlay(self):
        self.canvas.delete("analysis_layer")
        if self.image is None or self.analysis_overlay is None:
            return
        if not (self.show_edges_var.get() or self.show_holes_var.get()):
            return

        resized_overlay = self.analysis_overlay.resize(
            (self.canvas.image_width, self.canvas.image_height), Image.NEAREST
        )
        self.analysis_overlay_tk = ImageTk.PhotoImage(resized_overlay)
        self.canvas.create_image(
            0,
            0,
            image=self.analysis_overlay_tk,
            anchor="nw",
            tags=("analysis_layer",),
        )
        self.redraw_analysis()
        self.canvas.tag_raise("measurement")
        self.update_report()

    def redraw_analysis(self):
        self.canvas.delete("analysis_vector")
        for index, segment in enumerate(self.analysis_segments):
            coords = segment.coords
            length_in = segment.length_px / self.ppi if self.ppi > 0 else 0
            label_text = f"{segment.length_px:.1f} px / {length_in:.3f} in"

            selected = self.selected_analysis_edge_index == index
            for vertex_index, (x, y) in enumerate(coords, start=1):
                px = int(x * self.scale)
                py = int(y * self.scale)
                self.canvas.create_oval(
                    px - 4,
                    py - 4,
                    px + 4,
                    py + 4,
                    fill="yellow" if not selected else "cyan",
                    outline="black",
                    width=2 if selected else 1,
                    tags=("analysis_vector",),
                )
                if selected:
                    self.canvas.create_text(
                        px + 6,
                        py - 6,
                        text=str(vertex_index),
                        fill="cyan",
                        font=("Arial", max(8, self.text_size - 4), "bold"),
                        tags=("analysis_vector",),
                    )

            label_x, label_y = self._analysis_label_position(coords)
            self.canvas.create_text(
                int(label_x * self.scale),
                int(label_y * self.scale),
                text=label_text,
                fill="cyan" if selected else "yellow",
                font=("Arial", max(10, self.text_size - 2), "bold"),
                tags=("analysis_vector",),
            )

        for hole in self.hole_features:
            min_x, min_y, max_x, max_y = hole.bbox.as_tuple()
            center_x = (min_x + max_x) / 2
            center_y = (min_y + max_y) / 2
            dot_radius = 4
            self.canvas.create_oval(
                (center_x - dot_radius) * self.scale,
                (center_y - dot_radius) * self.scale,
                (center_x + dot_radius) * self.scale,
                (center_y + dot_radius) * self.scale,
                fill="cyan",
                outline="",
                tags=("analysis_vector",),
            )
            diameter_in = hole.diameter_px / self.ppi if self.ppi > 0 else 0
            self.canvas.create_text(
                min_x * self.scale + 5,
                min_y * self.scale + 12,
                text=f"D: {hole.diameter_px} px / {diameter_in:.3f} in",
                fill="cyan",
                font=("Arial", max(10, self.text_size - 2), "bold"),
                anchor="nw",
                tags=("analysis_vector",),
            )

    def update_status(self, override_text=None):
        if override_text:
            self.status_label.config(text=override_text)
            return

        if self.image is None:
            self.status_label.config(text="No image loaded.")
            return

        name = os.path.basename(self.image_path)
        status_text = (
            f"Loaded: {name} | Image size: {self.image.width} x {self.image.height} px | "
            f"PPI: {self.ppi:.1f} | Line: {self.line_color} | Text: {self.text_size}"
        )
        if self.analysis_summary:
            status_text += f" | {self.analysis_summary}"
        self.status_label.config(text=status_text)

