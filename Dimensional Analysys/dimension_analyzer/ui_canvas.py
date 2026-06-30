"""CanvasMixin: builds the scrollable image canvas, the report sidebar
(Treeview of detected edges/holes), and binds mouse/keyboard events.

Mixed into DimensionAnalyzerApp; event handler callbacks referenced here
(on_canvas_left_press, on_report_select, etc.) are defined in app.py.
"""
import tkinter as tk
from tkinter import ttk


class CanvasMixin:
    def on_pan_start(self, event):
        self.canvas.scan_mark(event.x, event.y)

    def on_pan_move(self, event):
        self.canvas.scan_dragto(event.x, event.y, gain=1)

    def create_canvas(self):
        main_frame = tk.Frame(self.root)
        main_frame.pack(fill=tk.BOTH, expand=True)

        canvas_frame = tk.Frame(main_frame)
        canvas_frame.grid(row=0, column=0, sticky="nsew")

        sidebar_frame = tk.LabelFrame(main_frame, text="Report", padx=8, pady=8)
        sidebar_frame.grid(row=0, column=1, sticky="ns", padx=4, pady=4)

        main_frame.rowconfigure(0, weight=1)
        main_frame.columnconfigure(0, weight=1)
        main_frame.columnconfigure(1, weight=0)

        self.canvas = tk.Canvas(canvas_frame, bg="#f0f0f0", highlightthickness=1, highlightbackground="#999")
        self.canvas.grid(row=0, column=0, sticky="nsew")

        hbar = tk.Scrollbar(canvas_frame, orient=tk.HORIZONTAL, command=self.canvas.xview)
        hbar.grid(row=1, column=0, sticky="ew")
        vbar = tk.Scrollbar(canvas_frame, orient=tk.VERTICAL, command=self.canvas.yview)
        vbar.grid(row=0, column=1, sticky="ns")

        self.canvas.config(xscrollcommand=hbar.set, yscrollcommand=vbar.set)
        canvas_frame.rowconfigure(0, weight=1)
        canvas_frame.columnconfigure(0, weight=1)

        self.report_summary_label = tk.Label(sidebar_frame, text="No analysis yet.", justify=tk.LEFT, anchor="w", wraplength=260)
        self.report_summary_label.pack(fill=tk.X, pady=(0, 8))

        self.report_tree = ttk.Treeview(sidebar_frame, columns=("type", "coords", "value"), show="headings", height=16)
        self.report_tree.heading("type", text="Type")
        self.report_tree.heading("coords", text="Coords")
        self.report_tree.heading("value", text="Value")
        self.report_tree.column("type", width=70, anchor="center")
        self.report_tree.column("coords", width=140, anchor="w")
        self.report_tree.column("value", width=90, anchor="center")
        self.report_tree.pack(fill=tk.BOTH, expand=True)
        self.report_tree.bind("<<TreeviewSelect>>", self.on_report_select)
        self.report_tree.bind("<Button-3>", self.on_report_right_click)

        # report context menu
        self.report_menu = tk.Menu(self.root, tearoff=0)
        self.report_menu.add_command(label="Create measurement from item", command=self.create_measurement_from_report)

        self.measurement_menu = tk.Menu(self.root, tearoff=0)
        self.measurement_menu.add_command(label="Delete measurement", command=self.delete_selected_measurement)
        self.measurement_menu.add_command(label="Edit ID label...", command=self.edit_selected_measurement_label)
        self.measurement_menu.add_command(label="Change color...", command=self.change_selected_measurement_color)

        self.canvas.bind("<ButtonPress-1>", self.on_canvas_left_press)
        self.canvas.bind("<B1-Motion>", self.on_canvas_left_move)
        self.canvas.bind("<ButtonRelease-1>", self.on_canvas_left_release)
        self.canvas.bind("<Button-3>", self.on_canvas_right_click)
        self.canvas.bind("<ButtonPress-2>", self.on_pan_start)
        self.canvas.bind("<B2-Motion>", self.on_pan_move)
        self.canvas.bind("<MouseWheel>", self.on_mousewheel)
        self.canvas.bind("<Shift-MouseWheel>", self.on_shift_mousewheel)
        self.canvas.bind("<Control-MouseWheel>", self.on_zoom)

