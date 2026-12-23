"""Estimate the centre hole and in-plane rotation in calibrated metric coordinates."""
from trifilar_i18n import tr, fmt
import math
from itertools import combinations
import cv2
import numpy as np
from measurement import LearnedLayout

def locate_hole(frame, layout, detections, diameter_mm):
    ids = sorted(detections)
    if len(ids) < 2:
        return None
    geometry = layout.corners[:, :, :2]
    origin = geometry.mean(axis=(0, 1))
    scale = 3000.0
    extent = max(35.0, diameter_mm * 1.8)
    side = int(round(2 * extent * scale / 1000))
    offset = np.array([side / 2, side / 2])
    canvas_tags = (geometry - origin) * scale + offset
    image_points = np.vstack([detections[i] for i in ids])
    plane_points = canvas_tags[ids].reshape(-1, 2)
    perspective, _ = cv2.findHomography(image_points, plane_points)
    if perspective is None:
        return None
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    image = cv2.warpPerspective(gray, perspective, (side, side), borderValue=255)
    yy, xx = np.ogrid[:side, :side]
    central = (xx - offset[0]) ** 2 + (yy - offset[1]) ** 2 < (min(23.0, diameter_mm * 1.17) * scale / 1000) ** 2
    masked = image.copy()
    tags = np.zeros_like(image)
    for tag in canvas_tags:
        cv2.fillConvexPoly(tags, np.rint(tag).astype('int32'), 255)
    tags = cv2.dilate(tags, np.ones((7, 7), np.uint8)) != 0
    masked[tags] = 255
    thresholds = np.percentile(image[central & ~tags], [12, 22, 32]) if np.any(central & ~tags) else []
    candidates = []
    for level in thresholds:
        mask = np.uint8(masked <= level) * 255
        contours = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]
        for contour in contours:
            if len(contour) < 25:
                continue
            (x, y), (width, height), _ = cv2.fitEllipse(contour)
            radius = (width + height) / 4
            expected = diameter_mm * scale / 2000
            distance = math.hypot(x - offset[0], y - offset[1])
            if not 0.7 * expected <= radius <= 1.45 * expected or min(width, height) / max(width, height) < 0.7 or distance > min(18.0, diameter_mm * 0.98) * scale / 1000:
                continue
            q = cv2.contourArea(contour) / (math.pi * width * height / 4)
            if not 0.68 < q < 1.25:
                continue
            distance_px = (xx - x) ** 2 + (yy - y) ** 2
            inside = image[distance_px < (0.55 * radius) ** 2]
            outside = image[(distance_px > (1.13 * radius) ** 2) & (distance_px < (1.38 * radius) ** 2) & ~tags]
            if len(inside) < 12 or len(outside) < 30:
                continue
            contrast = float(np.median(outside)) - float(np.median(inside))
            if contrast < 26:
                continue
            score = contrast / 45 - abs(radius / expected - 1) * 1.5 - distance / (scale * 0.035) - 2 * abs(1 - q)
            candidates.append((score, x, y, radius))
    if not candidates:
        return None
    _, x, y, radius = max(candidates)
    centre = (np.array([x, y]) - offset) / scale + origin
    return (centre, 2 * radius * 1000 / scale)

def recenter(layout, centre):
    return LearnedLayout(layout.diameter_mm, (layout.corners - np.r_[centre, 0.0]).tolist())

def plane_angle(layout, detections, calibration, reference, upper_surface):
    if layout is None or reference is None:
        return None
    basis, origin = reference
    if len(detections) == 2:
        eye_geometry = np.column_stack((np.vstack((basis[:, :2], [[0.0, 0.0]])), np.r_[origin, 1.0]))
        transforms = [p @ eye_geometry for p in calibration]
    else:
        transforms = [calibration @ np.column_stack((basis[:, :2], origin))]
    sign = -1 if upper_surface else 1
    geometry = layout.corners[:, :, :2] * [1, sign] * 1000
    solutions = []
    for observed, transform in zip(detections, transforms):
        ids = sorted(observed)
        if len(ids) < 2:
            continue
        mm = cv2.perspectiveTransform(np.vstack([observed[i] for i in ids])[None], np.linalg.inv(transform))[0] * 1000
        actual = mm.reshape(-1, 4, 2)
        expected = geometry[ids]
        if not np.isfinite(actual).all():
            continue
        actual_center, expected_center = (actual.mean(axis=1), expected.mean(axis=1))
        actual_x = (actual[:, 1] - actual[:, 0] + actual[:, 2] - actual[:, 3]) / 2
        expected_x = (expected[:, 1] - expected[:, 0] + expected[:, 2] - expected[:, 3]) / 2
        axes = np.angle((actual_x[:, 0] + 1j * actual_x[:, 1]) / (expected_x[:, 0] + 1j * expected_x[:, 1]), deg=True)
        pairs = []
        for first, last in combinations(range(len(ids)), 2):
            a = actual_center[last] - actual_center[first]
            e = expected_center[last] - expected_center[first]
            distance = np.linalg.norm(e)
            if distance < 10 or not 0.78 < np.linalg.norm(a) / distance < 1.24:
                continue
            angle = np.angle(complex(*a) / complex(*e), deg=True)
            errors = np.abs((axes[[first, last]] - angle + 180) % 360 - 180)
            if np.max(errors) <= 14:
                pairs.append((angle, distance / (1 + float(np.mean(errors)) / 5)))
        if pairs:
            seed = max(pairs, key=lambda item: item[1])[0]
            agreed = [(angle, weight) for angle, weight in pairs if abs((angle - seed + 180) % 360 - 180) <= 4]
            angles, weights = zip(*agreed)
            radians = np.deg2rad(angles)
            solutions.append((math.degrees(math.atan2(np.dot(weights, np.sin(radians)), np.dot(weights, np.cos(radians)))), sum(weights)))
    if not solutions:
        return None
    if len(solutions) == 2 and abs((solutions[0][0] - solutions[1][0] + 180) % 360 - 180) > 4:
        return None
    angles, weights = zip(*solutions)
    radians = np.deg2rad(angles)
    return math.degrees(math.atan2(np.dot(weights, np.sin(radians)), np.dot(weights, np.cos(radians))))
