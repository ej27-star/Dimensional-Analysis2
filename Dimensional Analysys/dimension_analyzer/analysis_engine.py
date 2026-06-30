"""OpenCV-based edge/hole detection, isolated from any tkinter or UI code.

AnalysisEngine.analyze() is a pure function of (image, settings) -> result,
which makes it the one piece of this app that's straightforward to unit test
without spinning up a Tk root.
"""
import math
from typing import List, Tuple

import cv2
import numpy as np
from PIL import Image

from .models import AnalysisResult, BoundingBox, EdgeSegment, HoleFeature, Settings


class AnalysisEngine:
    def __init__(self, settings: Settings = None):
        self.settings = settings or Settings()

    def analyze(self, pil_image: Image.Image) -> Tuple[Image.Image, AnalysisResult]:
        if pil_image is None:
            return None, AnalysisResult()

        image_bgr = cv2.cvtColor(np.array(pil_image.convert("RGB")), cv2.COLOR_RGB2BGR)
        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)

        blur = cv2.GaussianBlur(gray, (5, 5), 0)
        m = np.median(blur)
        sigma = float(self.settings.sigma)
        lower = int(max(0, (1.0 - sigma) * m))
        upper = int(min(255, (1.0 + sigma) * m))
        threshold = int(max(1, min(255, self.settings.threshold)))
        edges = cv2.Canny(blur, lower, upper)
        _, thresholded = cv2.threshold(blur, threshold, 255, cv2.THRESH_BINARY)
        edges = cv2.bitwise_or(edges, thresholded)

        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
        closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel, iterations=max(1, int(self.settings.morph_iters)))
        closed = cv2.dilate(closed, kernel, iterations=max(1, int(self.settings.morph_iters)))

        contours, hierarchy = cv2.findContours(closed, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)

        min_area = max(1, int(self.settings.min_contour_area))
        segments: List[EdgeSegment] = []
        holes: List[HoleFeature] = []
        image_h, image_w = gray.shape

        for idx, contour in enumerate(contours):
            parent_idx = -1
            if hierarchy is not None and hierarchy.shape[0] > 0:
                parent_idx = int(hierarchy[0][idx][3])
            area = cv2.contourArea(contour)
            if area < min_area:
                continue

            x, y, w, h = cv2.boundingRect(contour)
            if x <= 2 or y <= 2 or x + w >= image_w - 2 or y + h >= image_h - 2:
                continue
            if area >= (image_w * image_h) * 0.95:
                continue

            arc_len = cv2.arcLength(contour, True)
            epsilon = max(1.0, 0.004 * arc_len)
            approx = cv2.approxPolyDP(contour, epsilon, True)
            x, y, w, h = cv2.boundingRect(approx)
            diagonal = math.hypot(w, h)

            if diagonal > 5:
                raw_points = [(int(pt[0][0]), int(pt[0][1])) for pt in contour]
                approx_points = [(int(pt[0][0]), int(pt[0][1])) for pt in approx]
                is_smooth = self._is_contour_smooth(raw_points, float(self.settings.max_edge_angle_deg))
                max_turn_angle = 180.0
                if len(approx_points) >= 3:
                    max_turn_angle = self._contour_max_turn_angle(approx_points)
                if not is_smooth and len(approx_points) >= 5:
                    if max_turn_angle <= float(self.settings.max_edge_angle_deg):
                        is_smooth = True

                circularity = self._contour_circularity(area, arc_len)
                if is_smooth and circularity >= 0.72:
                    is_smooth = True
                elif not is_smooth and circularity >= 0.9 and max_turn_angle <= float(self.settings.max_edge_angle_deg):
                    is_smooth = True

                if not is_smooth:
                    if len(approx_points) >= 2:
                        for i in range(len(approx_points)):
                            p1 = approx_points[i]
                            p2 = approx_points[(i + 1) % len(approx_points)]
                            length = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
                            if length < 3:
                                continue
                            segments.append(EdgeSegment(coords=[p1, p2], length_px=length))
                    else:
                        roi = closed[y : y + h, x : x + w]
                        min_line_len = max(10, int(min(w, h) * 0.25))
                        hough_thresh = max(10, int(min(w, h) * 0.2))
                        lines = cv2.HoughLinesP(roi, 1, np.pi / 180.0, hough_thresh, minLineLength=min_line_len, maxLineGap=10)
                        if lines is not None:
                            for ln in lines:
                                x1, y1, x2, y2 = ln[0]
                                gx1, gy1 = int(x + x1), int(y + y1)
                                gx2, gy2 = int(x + x2), int(y + y2)
                                length = math.hypot(gx2 - gx1, gy2 - gy1)
                                if length < 3:
                                    continue
                                segments.append(EdgeSegment(coords=[(gx1, gy1), (gx2, gy2)], length_px=length))
                        else:
                            rect = cv2.minAreaRect(approx)
                            box = cv2.boxPoints(rect).astype(int)
                            side_lengths = [math.hypot(*(box[i] - box[(i + 1) % 4])) for i in range(4)]
                            longest = max(side_lengths)
                            segments.append(EdgeSegment(coords=box.tolist(), length_px=longest))

            mask = np.zeros(gray.shape, dtype=np.uint8)
            cv2.drawContours(mask, [contour], -1, 255, -1)
            inside_mean = cv2.mean(gray, mask=mask)[0]
            # Black is solid, white is transparent/hole inside solid objects
            if parent_idx != -1 and inside_mean > 127:
                hole_area = cv2.countNonZero(mask)
                bbox = BoundingBox(int(x), int(y), int(x + w - 1), int(y + h - 1))
                holes.append(HoleFeature(bbox=bbox, diameter_px=int(max(w, h)), area_px=int(hole_area)))

        segments = self._dedupe_segments(segments)
        overlay = np.zeros((gray.shape[0], gray.shape[1], 4), dtype=np.uint8)
        overlay_img = Image.fromarray(overlay)
        result = AnalysisResult(segments=segments, holes=holes)
        return overlay_img, result

    def _line_angle(self, coords: List[Tuple[int, int]]) -> float:
        if len(coords) < 2:
            return 0.0
        x1, y1 = coords[0]
        x2, y2 = coords[-1]
        angle = math.atan2(y2 - y1, x2 - x1)
        if angle < 0:
            angle += math.pi
        return angle

    def _contour_max_turn_angle(self, points: List[Tuple[int, int]]) -> float:
        if len(points) < 3:
            return 180.0
        angles = []
        for i in range(len(points)):
            a = points[i]
            b = points[(i + 1) % len(points)]
            c = points[(i + 2) % len(points)]
            angle_ab = self._line_angle([a, b])
            angle_bc = self._line_angle([b, c])
            diff = abs(angle_ab - angle_bc)
            if diff > math.pi / 2:
                diff = math.pi - diff
            angles.append(math.degrees(diff))
        return max(angles) if angles else 180.0

    def _is_contour_smooth(self, points: List[Tuple[int, int]], max_turn_angle_deg: float) -> bool:
        if len(points) < 6:
            return False
        stride = max(1, min(8, len(points) // 80))
        sampled = points[::stride]
        if len(sampled) < 6:
            sampled = points
        return self._contour_max_turn_angle(sampled) <= max_turn_angle_deg

    def _contour_circularity(self, area: float, perimeter: float) -> float:
        if perimeter <= 0:
            return 0.0
        return 4.0 * math.pi * area / (perimeter * perimeter)

    def _line_distance(self, coords_a: List[Tuple[int, int]], coords_b: List[Tuple[int, int]]) -> float:
        if len(coords_a) < 2 or len(coords_b) < 1:
            return float('inf')
        a1 = coords_a[0]
        a2 = coords_a[-1]
        bx, by = coords_b[0]
        dx = a2[0] - a1[0]
        dy = a2[1] - a1[1]
        denom = math.hypot(dx, dy)
        if denom == 0:
            return float('inf')
        return abs(dx * (a1[1] - by) - dy * (a1[0] - bx)) / denom

    def _projection_overlap_ratio(self, coords_a: List[Tuple[int, int]], coords_b: List[Tuple[int, int]]) -> float:
        if len(coords_a) < 2 or len(coords_b) < 1:
            return 0.0
        x1, y1 = coords_a[0]
        x2, y2 = coords_a[-1]
        axis_len = math.hypot(x2 - x1, y2 - y1)
        if axis_len == 0:
            return 0.0
        ux = (x2 - x1) / axis_len
        uy = (y2 - y1) / axis_len

        def project(pt):
            return pt[0] * ux + pt[1] * uy

        proj_a = [project(pt) for pt in coords_a]
        proj_b = [project(pt) for pt in coords_b]
        min_a, max_a = min(proj_a), max(proj_a)
        min_b, max_b = min(proj_b), max(proj_b)
        overlap = max(0.0, min(max_a, max_b) - max(min_a, min_b))
        span = min(max_a - min_a, max_b - min_b)
        return overlap / span if span > 0 else 0.0

    def _segments_are_duplicate(self, seg_a: EdgeSegment, seg_b: EdgeSegment) -> bool:
        angle_a = self._line_angle(seg_a.coords)
        angle_b = self._line_angle(seg_b.coords)
        angle_diff = abs(angle_a - angle_b)
        if angle_diff > math.pi / 2:
            angle_diff = math.pi - angle_diff
        if angle_diff > math.radians(10):
            return False

        distance = self._line_distance(seg_a.coords, seg_b.coords)
        if distance > 8:
            return False

        overlap_ratio = self._projection_overlap_ratio(seg_a.coords, seg_b.coords)
        if overlap_ratio < 0.4:
            return False

        return True

    def _dedupe_segments(self, segments: List[EdgeSegment]) -> List[EdgeSegment]:
        filtered: List[EdgeSegment] = []
        for segment in sorted(segments, key=lambda s: -s.length_px):
            if any(self._segments_are_duplicate(segment, kept) for kept in filtered):
                continue
            filtered.append(segment)
        return filtered
