"""Entry point: run `python main.py` to launch the Dimension Analyzer."""
import tkinter as tk

from dimension_analyzer import DimensionAnalyzerApp


if __name__ == "__main__":
    root = tk.Tk()
    app = DimensionAnalyzerApp(root)
    root.mainloop()
