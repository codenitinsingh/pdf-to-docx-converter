"""High-DPI PDF page rendering, OpenCV scan preprocessing, and table grid detection."""

from dataclasses import dataclass

import cv2
import fitz
import numpy as np


@dataclass(frozen=True)
class TableRegion:
    """Detected bordered table coordinates and grid lines in pixel space."""

    bbox: tuple[int, int, int, int]  # (x1, y1, x2, y2)
    row_ys: list[int]
    col_xs: list[int]


def render_page_bgr(page: fitz.Page, dpi: int = 300) -> np.ndarray:
    """Render a PyMuPDF page at the requested DPI as an OpenCV BGR array."""
    scale = dpi / 72.0
    matrix = fitz.Matrix(scale, scale)
    pix = page.get_pixmap(matrix=matrix, alpha=False)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    if pix.n == 3:
        return cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
    if pix.n == 4:
        return cv2.cvtColor(img, cv2.COLOR_RGBA2BGR)
    return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)


def estimate_skew_angle(gray: np.ndarray) -> float:
    """Estimate dominant document skew angle in degrees within [-15, 15]."""
    inv = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    # Dilate horizontally to join characters into text lines before fitting orientation
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (25, 3))
    connected = cv2.dilate(inv, kernel, iterations=1)

    edges = cv2.Canny(connected, 50, 150, apertureSize=3)
    lines = cv2.HoughLinesP(
        edges,
        rho=1,
        theta=np.pi / 180.0,
        threshold=100,
        minLineLength=max(60, gray.shape[1] // 10),
        maxLineGap=20,
    )
    angles: list[float] = []
    if lines is not None:
        for line in lines.reshape(-1, 4):
            x1, y1, x2, y2 = line
            dx = x2 - x1
            dy = y2 - y1
            if dx == 0:
                continue
            deg = float(np.degrees(np.arctan2(dy, dx)))
            if -15.0 <= deg <= 15.0:
                angles.append(deg)

    if angles:
        return float(np.median(angles))

    coords = np.column_stack(np.where(inv > 0))
    if len(coords) < 200:
        return 0.0
    rect = cv2.minAreaRect(coords[:, ::-1].astype(np.float32))
    angle = float(rect[-1])
    if angle < -45.0:
        angle += 90.0
    elif angle > 45.0:
        angle -= 90.0
    return angle if -15.0 <= angle <= 15.0 else 0.0


def deskew_image(img: np.ndarray, gray: np.ndarray) -> tuple[np.ndarray, float]:
    """Rotate image to correct scanner tilt if skew exceeds 0.35 degrees."""
    angle = estimate_skew_angle(gray)
    if abs(angle) < 0.35:
        return img, 0.0

    h, w = img.shape[:2]
    center = (w / 2.0, h / 2.0)
    mat = cv2.getRotationMatrix2D(center, angle, 1.0)
    rotated = cv2.warpAffine(
        img,
        mat,
        (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )
    return rotated, angle


def preprocess_scan_image(bgr_img: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    """Denoise, deskew, and contrast-enhance a scanned page for bilingual OCR.

    Returns (enhanced_bgr, enhanced_gray, skew_angle_deg).
    """
    gray = cv2.cvtColor(bgr_img, cv2.COLOR_BGR2GRAY)
    denoised = cv2.bilateralFilter(gray, d=5, sigmaColor=45, sigmaSpace=45)

    deskewed_gray, angle = deskew_image(denoised, denoised)

    # Local contrast normalization handles uneven scanner shadows without breaking thin matras
    clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
    contrasted = clahe.apply(deskewed_gray)

    # Gentle unsharp mask to crisp up Devanagari shirorekha and vowel signs
    blurred = cv2.GaussianBlur(contrasted, (0, 0), sigmaX=1.2)
    sharpened = cv2.addWeighted(contrasted, 1.35, blurred, -0.35, 0)

    enhanced_bgr = cv2.cvtColor(sharpened, cv2.COLOR_GRAY2BGR)
    return enhanced_bgr, sharpened, angle


def _cluster_positions(values: list[int], tolerance: int = 12) -> list[int]:
    """Merge nearby line coordinates into single grid boundary positions."""
    if not values:
        return []
    sorted_vals = sorted(values)
    clusters: list[list[int]] = [[sorted_vals[0]]]
    for val in sorted_vals[1:]:
        if val - clusters[-1][-1] <= tolerance:
            clusters[-1].append(val)
        else:
            clusters.append([val])
    return [int(round(sum(c) / len(c))) for c in clusters]


def detect_table_regions(gray: np.ndarray) -> list[TableRegion]:
    """Detect bordered table grids using morphological horizontal/vertical line extraction."""
    h, w = gray.shape[:2]
    if h < 100 or w < 100:
        return []

    binary = cv2.adaptiveThreshold(
        gray,
        255,
        cv2.ADAPTIVE_THRESH_MEAN_C,
        cv2.THRESH_BINARY_INV,
        15,
        8,
    )

    h_len = max(25, w // 25)
    v_len = max(25, h // 30)
    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (h_len, 1))
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_len))

    h_lines = cv2.dilate(cv2.erode(binary, h_kernel, iterations=1), h_kernel, iterations=1)
    v_lines = cv2.dilate(cv2.erode(binary, v_kernel, iterations=1), v_kernel, iterations=1)

    grid = cv2.bitwise_or(h_lines, v_lines)
    contours, _ = cv2.findContours(grid, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    tables: list[TableRegion] = []
    min_area = (w * h) * 0.015
    for cnt in contours:
        x, y, bw, bh = cv2.boundingRect(cnt)
        if bw * bh < min_area or bw < 120 or bh < 80:
            continue

        roi_h = h_lines[y : y + bh, x : x + bw]
        roi_v = v_lines[y : y + bh, x : x + bw]

        row_proj = np.where(np.sum(roi_h > 0, axis=1) > bw * 0.45)[0]
        col_proj = np.where(np.sum(roi_v > 0, axis=0) > bh * 0.45)[0]

        row_ys = _cluster_positions([y + int(r) for r in row_proj], tolerance=12)
        col_xs = _cluster_positions([x + int(c) for c in col_proj], tolerance=12)

        if len(row_ys) >= 3 and len(col_xs) >= 3:
            tables.append(
                TableRegion(
                    bbox=(x, y, x + bw, y + bh),
                    row_ys=row_ys,
                    col_xs=col_xs,
                )
            )

    tables.sort(key=lambda t: t.bbox[1])
    return tables
