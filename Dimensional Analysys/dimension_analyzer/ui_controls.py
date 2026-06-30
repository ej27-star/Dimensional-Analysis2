"""ControlsMixin: builds the top control panel (buttons, tool selector,
measurement/analysis settings, advanced settings, status bar).

Mixed into DimensionAnalyzerApp; relies on attributes/state set up there
(self.root, self.line_color, self.ppi, etc.) and on handler methods defined
either in app.py or in CanvasMixin.
"""
import tkinter as tk

from .models import ToolTip


class ControlsMixin:
    def create_controls(self):
        control_frame = tk.Frame(self.root, padx=8, pady=8)
        control_frame.pack(fill=tk.X, side=tk.TOP)

        action_frame = tk.Frame(control_frame)
        action_frame.pack(fill=tk.X)

        load_button = tk.Button(action_frame, text="Load Image", command=self.load_image)
        load_button.pack(side=tk.LEFT, padx=4, pady=4)
        ToolTip(load_button, "Load an image to begin measurement and analysis.")

        color_button = tk.Button(action_frame, text="Choose Line Color", command=self.choose_color)
        color_button.pack(side=tk.LEFT, padx=4, pady=4)
        ToolTip(color_button, "Choose the drawing color for new measurement lines.")

        scan_button = tk.Button(action_frame, text="Run Analysis", command=self.run_analysis)
        scan_button.pack(side=tk.LEFT, padx=4, pady=4)
        ToolTip(scan_button, "Detect edges and holes in the loaded image.")

        clear_analysis_button = tk.Button(action_frame, text="Clear Analysis", command=self.clear_analysis)
        clear_analysis_button.pack(side=tk.LEFT, padx=4, pady=4)
        ToolTip(clear_analysis_button, "Remove the current analysis overlay and report results.")

        calibrate_button = tk.Button(action_frame, text="Calibrate", command=self.start_calibration)
        calibrate_button.pack(side=tk.LEFT, padx=4, pady=4)
        ToolTip(calibrate_button, "Set the pixel-to-inch scale using two points on a known length.")

        clear_button = tk.Button(action_frame, text="Clear Measurements", command=self.clear_measurements)
        clear_button.pack(side=tk.LEFT, padx=4, pady=4)
        ToolTip(clear_button, "Delete all manually created measurements from the canvas.")

        delete_button = tk.Button(action_frame, text="Delete Selected", command=self.delete_selected_measurement)
        delete_button.pack(side=tk.LEFT, padx=4, pady=4)
        ToolTip(delete_button, "Delete the currently selected measurement.")

        cancel_shape_button = tk.Button(action_frame, text="Cancel Shape", command=self.clear_temp_shape)
        cancel_shape_button.pack(side=tk.LEFT, padx=4, pady=4)
        ToolTip(cancel_shape_button, "Cancel the current temporary drawing or polygon.")

        # Tool mode selector
        tool_frame = tk.LabelFrame(control_frame, text="Tool", padx=8, pady=8)
        tool_frame.pack(fill=tk.X, pady=4)

        self.tool_mode_var = tk.StringVar(value="create_line")
        modes = [
            ("Cursor", "cursor"),
            ("Create Line", "create_line"),
            ("Drag", "drag"),
            ("Rectangle", "rectangle"),
            ("Polygon", "polygon"),
            ("Curve", "curve"),
        ]
        for i, (label, val) in enumerate(modes):
            rb = tk.Radiobutton(tool_frame, text=label, variable=self.tool_mode_var, value=val, indicatoron=0, command=self.on_tool_mode_changed)
            rb.grid(row=0, column=i, padx=2, pady=2)
            ToolTip(rb, f"Select the {label.lower()} tool.")

        measurement_frame = tk.LabelFrame(control_frame, text="Measurement", padx=8, pady=8)
        measurement_frame.pack(fill=tk.X, pady=4)

        tk.Label(measurement_frame, text="Text Size:").grid(row=0, column=0, padx=4, pady=4, sticky="w")
        self.text_size_var = tk.IntVar(value=self.text_size)
        text_size_spin = tk.Spinbox(
            measurement_frame,
            from_=8,
            to=48,
            width=5,
            textvariable=self.text_size_var,
            command=self.update_text_size,
        )
        text_size_spin.grid(row=0, column=3, padx=4, pady=4)
        ToolTip(text_size_spin, "Set the label font size for measurement text.")

        tk.Label(measurement_frame, text="PPI:").grid(row=0, column=4, padx=4, pady=4, sticky="w")
        self.ppi_var = tk.DoubleVar(value=self.ppi)
        ppi_spin = tk.Spinbox(
            measurement_frame,
            from_=10,
            to=1200,
            increment=1,
            width=6,
            textvariable=self.ppi_var,
            command=self.update_ppi,
        )
        ppi_spin.grid(row=0, column=5, padx=4, pady=4)
        ToolTip(ppi_spin, "Set the pixels-per-inch calibration value.")

        analysis_frame = tk.LabelFrame(control_frame, text="Analysis", padx=8, pady=8)
        analysis_frame.pack(fill=tk.X, pady=4)

        edges_check = tk.Checkbutton(
            analysis_frame,
            text="Show edges",
            variable=self.show_edges_var,
            command=self.update_analysis_overlay,
        )
        edges_check.grid(row=0, column=0, padx=4, pady=4, sticky="w")
        ToolTip(edges_check, "Display detected edge segments on the image.")

        holes_check = tk.Checkbutton(
            analysis_frame,
            text="Show holes",
            variable=self.show_holes_var,
            command=self.update_analysis_overlay,
        )
        holes_check.grid(row=0, column=1, padx=4, pady=4, sticky="w")
        ToolTip(holes_check, "Display detected holes and their bounding boxes.")

        tk.Label(analysis_frame, text="Min area:").grid(row=0, column=2, padx=4, pady=4, sticky="w")
        self.min_area_var = tk.IntVar(value=self.min_contour_area)
        min_area_spin = tk.Spinbox(
            analysis_frame,
            from_=1,
            to=100000,
            increment=1,
            width=7,
            textvariable=self.min_area_var,
            command=self.update_min_area,
        )
        min_area_spin.grid(row=0, column=3, padx=4, pady=4)

        self.advanced_toggle_button = tk.Button(control_frame, text="Advanced Settings ▸", command=self.toggle_advanced_panel)
        self.advanced_toggle_button.pack(fill=tk.X, pady=(0, 4))
        ToolTip(self.advanced_toggle_button, "Expand or collapse the advanced analysis options.")

        self.advanced_frame = tk.LabelFrame(control_frame, text="Advanced Settings", padx=8, pady=8)
        self.advanced_frame.pack(fill=tk.X, pady=(0, 4))
        self.advanced_frame.pack_forget()

        tk.Label(self.advanced_frame, text="Sigma:").grid(row=0, column=0, padx=4, pady=4, sticky="w")
        self.sigma_var = tk.DoubleVar(value=self.sigma)
        sigma_spin = tk.Spinbox(
            self.advanced_frame,
            from_=0.05,
            to=1.0,
            increment=0.01,
            width=6,
            textvariable=self.sigma_var,
            command=self.update_sigma,
        )
        sigma_spin.grid(row=0, column=1, padx=4, pady=4)
        ToolTip(sigma_spin, "Adjust the Canny threshold scaling used for edge detection.")

        tk.Label(self.advanced_frame, text="Morph iters:").grid(row=0, column=2, padx=4, pady=4, sticky="w")
        self.morph_var = tk.IntVar(value=self.morph_iters)
        morph_spin = tk.Spinbox(
            self.advanced_frame,
            from_=0,
            to=10,
            width=4,
            textvariable=self.morph_var,
            command=self.update_morph_iters,
        )
        morph_spin.grid(row=0, column=3, padx=4, pady=4)
        ToolTip(morph_spin, "Change the number of morphology passes used to close edges.")

        tk.Label(self.advanced_frame, text="Threshold:").grid(row=1, column=0, padx=4, pady=4, sticky="w")
        self.threshold_var = tk.IntVar(value=self.threshold)
        threshold_spin = tk.Spinbox(
            self.advanced_frame,
            from_=1,
            to=255,
            width=6,
            textvariable=self.threshold_var,
            command=self.update_threshold,
        )
        threshold_spin.grid(row=1, column=1, padx=4, pady=4)
        ToolTip(threshold_spin, "Set a brightness threshold to reinforce strong edges in analysis.")

        tk.Label(self.advanced_frame, text="Max curve angle:").grid(row=1, column=2, padx=4, pady=4, sticky="w")
        self.max_edge_angle_var = tk.DoubleVar(value=self.max_edge_angle_deg)
        max_edge_angle_spin = tk.Spinbox(
            self.advanced_frame,
            from_=1,
            to=45,
            increment=1,
            width=6,
            textvariable=self.max_edge_angle_var,
            command=self.update_max_edge_angle,
        )
        max_edge_angle_spin.grid(row=1, column=3, padx=4, pady=4)
        ToolTip(max_edge_angle_spin, "Suppress nearly circular edge segments when successive lines turn less than this angle.")

        self.status_label = tk.Label(control_frame, text="No image loaded.", anchor="w")
        self.status_label.pack(fill=tk.X, padx=4, pady=2)

