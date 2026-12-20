"""OpenCV Dark Channel Prior + Contrast & Edge Attenuation fog scoring engine."""

from __future__ import annotations

import math
from typing import Any

import cv2
import numpy as np


def classify_severity(fog_score: float) -> str:
    """Map normalized fog_score [0.0, 1.0] to VigilFog severity tier."""
    if fog_score >= 0.65:
        return "HAZARDOUS"
    if fog_score >= 0.35:
        return "MODERATE"
    return "CLEAR"


def score_fog_image(image_bytes: bytes) -> dict[str, Any]:
    """
    Compute visibility score from road/dashcam JPEG/PNG bytes.

    Pipeline (Section 4.2):
      1. Resize to max width 640px, crop upper-middle 70% ROI (excluding hood/dashboard).
      2. Dark Channel Prior: min across RGB -> 15x15 erosion -> normalized mean D in [0, 1].
      3. Contrast Attenuation: grayscale std sigma_G -> C_loss = 1 - min(sigma_G / 65.0, 1.0).
      4. Edge Attenuation: Laplacian variance L -> E_loss = 1 - min(L / 400.0, 1.0).
      5. fog_score = clip(0.50*D + 0.30*C_loss + 0.20*E_loss, 0.0, 1.0).
      6. visibility_meters = round(1000 * exp(-3.8 * fog_score)) clamped to [20, 1000].
    """
    if not image_bytes:
        raise ValueError("Empty image payload")

    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Could not decode image bytes")

    height, width = img.shape[:2]
    if width > 640:
        scale = 640.0 / float(width)
        new_h = max(1, int(round(height * scale)))
        img = cv2.resize(img, (640, new_h), interpolation=cv2.INTER_AREA)
        height, width = img.shape[:2]

    # Upper-middle 70% ROI excludes car hood/dashboard at bottom 30%
    roi_h = max(15, int(round(height * 0.70)))
    roi = img[:roi_h, :]

    # 1. Dark Channel Prior
    min_channel = np.min(roi, axis=2)
    kernel = np.ones((15, 15), dtype=np.uint8)
    dark_channel = cv2.erode(min_channel, kernel)
    dark_channel_mean = float(np.mean(dark_channel) / 255.0)

    # 2. Contrast Attenuation
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    contrast_std = float(np.std(gray))
    c_loss = 1.0 - min(contrast_std / 65.0, 1.0)

    # 3. Edge Attenuation
    laplacian_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    e_loss = 1.0 - min(laplacian_var / 400.0, 1.0)

    # 4. Composite Fog Score & Visibility
    fog_score = float(np.clip(0.50 * dark_channel_mean + 0.30 * c_loss + 0.20 * e_loss, 0.0, 1.0))
    visibility_meters = int(max(20, min(1000, round(1000.0 * math.exp(-3.8 * fog_score)))))
    severity = classify_severity(fog_score)

    return {
        "fog_score": round(fog_score, 4),
        "visibility_meters": visibility_meters,
        "severity": severity,
        "metrics": {
            "dark_channel_mean": round(dark_channel_mean, 4),
            "contrast_std": round(contrast_std, 2),
            "laplacian_var": round(laplacian_var, 2),
            "contrast_loss": round(c_loss, 4),
            "edge_loss": round(e_loss, 4),
        },
    }
