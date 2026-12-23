"""Trifilar pendulum geometry and time-domain measurements. SI units throughout."""
from trifilar_i18n import tr, fmt
from dataclasses import dataclass
from pathlib import Path
import math
import time
import cv2
import numpy as np
DICTIONARY = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
MARKER_IDS = (0, 1, 2)
MARKER_CELLS = np.array([cv2.aruco.generateImageMarker(DICTIONARY, key, 6) > 0 for key in MARKER_IDS])
MARKER_CODES = np.array([np.rot90(code[1:-1, 1:-1], rotation).ravel() for code in MARKER_CELLS for rotation in range(4)])

@dataclass(frozen=True)
class Layout:
    diameter_mm: float
    radius_mm: float
    side_mm: float

    @property
    def corners(self):
        angles = np.arange(3) * (2 * np.pi / 3) - np.pi / 2
        centres = self.radius_mm * np.column_stack((np.cos(angles), np.sin(angles)))
        quad = self.side_mm / 2 * np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]])
        return np.pad(centres[:, None, :] + quad, ((0, 0), (0, 0), (0, 1))) / 1000

    def check(self):
        corners = self.corners[:, :, :2] * 1000
        if np.max(np.linalg.norm(corners, axis=2)) + self.side_mm / 6 >= self.diameter_mm / 2:
            raise ValueError(tr('标记及白边超出圆盘，请减小标记半径或边长'))
        if self.radius_mm < self.side_mm:
            raise ValueError(tr('标记间距太近，请增大标记半径或减小边长'))

@dataclass(frozen=True)
class LearnedLayout:
    diameter_mm: float
    corners_m: list

    @property
    def corners(self):
        return np.asarray(self.corners_m, dtype=float)

def load_layout(data):
    return LearnedLayout(**data) if 'corners_m' in data else Layout(**data)

class LayoutLearning:
    """Register unknown tag placement in the plane of tag 0."""

    def __init__(self, diameter_mm, side_mm):
        self.diameter_mm = diameter_mm
        h = side_mm / 2000
        self.square = np.array([[-h, -h], [h, -h], [h, h], [-h, h]])
        self.samples = []

    def add(self, detections):
        if len(detections) != 3 or len(self.samples) >= 18:
            return
        anchor = detections[0]
        if np.min(np.linalg.norm(np.roll(anchor, -1, axis=0) - anchor, axis=1)) < 12:
            return
        transform = cv2.getPerspectiveTransform(anchor.astype('float32'), self.square.astype('float32'))
        corners = cv2.perspectiveTransform(np.stack([detections[i] for i in MARKER_IDS]), transform)
        sides = np.linalg.norm(np.roll(corners, -1, axis=1) - corners, axis=2)
        side = 2 * self.square[1, 0]
        if not np.isfinite(corners).all() or np.max(np.abs(sides / side - 1)) > 0.32:
            return
        adjusted = []
        square = np.pad(self.square, ((0, 0), (0, 1)))
        for quad in corners:
            rotation, center = rigid_transform(square, np.pad(quad, ((0, 0), (0, 1))))
            adjusted.append(square @ rotation.T + center)
        self.samples.append(np.array(adjusted))

    def model(self):
        if len(self.samples) < 8:
            return None
        median = np.median(self.samples, axis=0)
        distances = np.max(np.linalg.norm(self.samples - median, axis=-1), axis=(1, 2))
        keep = distances <= max(0.0015, np.median(distances) * 2.3)
        nominal = np.median(np.asarray(self.samples)[keep], axis=0)
        square = np.pad(self.square, ((0, 0), (0, 1)))
        corners = []
        for tag in nominal:
            rotation, center = rigid_transform(square, tag)
            corners.append(square @ rotation.T + center)
        return LearnedLayout(self.diameter_mm, np.asarray(corners).tolist())

def place_disk_center(layout, detected, image_point):
    ids = sorted(detected)
    if len(ids) < 2:
        raise ValueError(tr('请在至少两个标记可见时点选盘心'))
    corners = layout.corners
    source = np.vstack([detected[i] for i in ids])
    target = np.vstack([corners[i, :, :2] for i in ids])
    transform, _ = cv2.findHomography(source, target)
    if transform is None:
        raise ValueError(tr('无法定位盘心，请重试'))
    center = cv2.perspectiveTransform(np.asarray(image_point, dtype=float).reshape(1, 1, 2), transform)[0, 0]
    if not np.isfinite(center).all() or np.max(np.linalg.norm(corners.mean(axis=1)[:, :2] - center, axis=1)) > layout.diameter_mm / 2000:
        raise ValueError(tr('请点圆盘中央小圆的中心'))
    shifted = corners - np.r_[center, 0.0]
    return LearnedLayout(layout.diameter_mm, shifted.tolist())

def print_layout(path, layout):
    layout.check()
    corners = layout.corners[:, 0, :2] * 1000
    extent = max(55.0, float(np.abs(corners + layout.side_mm / 2).max()) + layout.side_mm / 2 + 9)
    width, height = (2 * extent, 2 * extent + 22)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}mm" height="{height}mm" viewBox="{-extent} {-extent} {width} {height}">', f'<rect x="{-extent}" y="{-extent}" width="{width}" height="{height}" fill="white"/>', '<path d="M-4 0H4M0 -4V4" stroke="black" stroke-width="0.24"/>']
    for marker_id, (x, y) in zip(MARKER_IDS, corners):
        cells = cv2.aruco.generateImageMarker(DICTIONARY, marker_id, 6)
        unit = layout.side_mm / len(cells)
        for row, col in zip(*np.where(cells == 0)):
            parts.append(f'<rect x="{x + col * unit:.6f}" y="{y + row * unit:.6f}" width="{unit:.6f}" height="{unit:.6f}" fill="black" shape-rendering="crispEdges"/>')
    y = extent + 5
    parts += [f'<path d="M-25 {y}H25 M-25 {y - 2}v4 M25 {y - 2}v4" stroke="black" stroke-width="0.24"/>', f'<text x="0" y="{y + 7}" text-anchor="middle" font-size="3.5">50 mm · 100% actual size</text>', f'<text x="0" y="{y + 13}" text-anchor="middle" font-size="3.3">R = {layout.radius_mm:g} mm · Tag = {layout.side_mm:g} mm</text>', '</svg>']
    Path(path).write_text('\n'.join(parts), encoding='utf-8')

def rigid_transform(object_points, camera_points):
    a, b = (object_points.mean(axis=0), camera_points.mean(axis=0))
    u, _, vt = np.linalg.svd((object_points - a).T @ (camera_points - b))
    correction = np.diag([1.0, 1.0, np.linalg.det(vt.T @ u.T)])
    rotation = vt.T @ correction @ u.T
    return (rotation, b - rotation @ a)

class Tracker:

    def __init__(self, layout):
        self.layout = layout
        params = cv2.aruco.DetectorParameters()
        params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
        params.adaptiveThreshWinSizeMax = 33
        self.detector = cv2.aruco.ArucoDetector(DICTIONARY, params)
        self.enhance = cv2.createCLAHE(clipLimit=2.4, tileGridSize=(6, 6))
        self.previous = None
        self.previous_center = None
        self.rois = {}
        self.frame_index = {}
        self.rescued_at = {}
        self.image_history = {}
        self.clean_references = {}
        self.planar_references = {}
        self.flow_ids = {}
        self.decoded_ids = {}
        self.assisted_ids = {}

    def decode(self, gray):
        corners, ids, _ = self.detector.detectMarkers(gray)
        if ids is None:
            return {}
        values = ids.ravel()
        return {int(i): c.reshape(4, 2).astype('float64') for c, i in zip(corners, values) if i in MARKER_IDS and np.count_nonzero(values == i) == 1}

    @staticmethod
    def crop(gray, points, margin):
        height, width = gray.shape
        x, y = np.maximum(np.floor(points.min(axis=0)).astype(int) - margin, 0)
        right, bottom = np.minimum(np.ceil(points.max(axis=0)).astype(int) + margin, (width, height))
        return (gray[y:bottom, x:right], np.array([x, y]))

    def detect(self, frame, eye=0):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        stamp = time.monotonic()
        frame_index = self.frame_index.get(eye, 0)
        self.frame_index[eye] = frame_index + 1
        old_image, old_quads, decoded_at = self.image_history.get(eye, (None, {}, {}))
        prior = self.rois.get(eye, {})
        if old_image is None or old_image.shape != gray.shape:
            old_image, old_quads, decoded_at, prior = (None, {}, {}, {})
            self.clean_references.pop(eye, None)
            self.planar_references.pop(eye, None)
        if len(prior) >= 2 and frame_index % 8:
            points = np.vstack(list(prior.values()))
            side = max((np.ptp(quad, axis=0).max() for quad in prior.values()))
            region, offset = self.crop(gray, points, max(42, int(1.45 * side)))
            if region.size < 0.72 * gray.size:
                local = self.decode(region)
                direct = {tag: quad + offset for tag, quad in local.items()}
                if len(direct) < 2:
                    direct.update(self.decode(gray))
            else:
                direct = self.decode(gray)
        else:
            direct = self.decode(gray)
        missing = [tag for tag in MARKER_IDS if tag in prior and tag not in direct]
        if missing and (len(direct) < 2 or frame_index % 2 == 0):
            tag = min(missing, key=lambda key: (self.rescued_at.get((eye, key), 0), key))
            self.rescued_at[eye, tag] = stamp
            shifts = [(quad - prior[key]).mean(axis=0) for key, quad in direct.items() if key in prior]
            expected = prior[tag] + (np.median(shifts, axis=0) if shifts else 0)
            size = float(np.ptp(expected, axis=0).max())
            roi, offset = self.crop(gray, expected, max(24, int(size * 0.9)))
            if roi.size and min(roi.shape) >= 12:
                scale = min(2.0, max(1.0, 48.0 / max(size, 1.0)))
                enlarged = cv2.resize(roi, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC) if scale > 1 else roi
                recovery = self.decode(self.enhance.apply(enlarged))
                for key, quad in recovery.items():
                    direct.setdefault(key, quad / scale + offset)
        elif len(direct) < len(MARKER_IDS) and (not missing) and (frame_index % 6 == 0):
            if direct:
                points = np.vstack(list(direct.values()))
                roi, offset = self.crop(gray, points, max(75, int(np.ptp(points, axis=0).max())))
                fallback = self.decode(self.enhance.apply(roi))
                for key, quad in fallback.items():
                    direct.setdefault(key, quad + offset)
            elif frame_index % 12 == 0:
                direct = self.decode(self.enhance.apply(gray))
        assisted = {}
        if len(direct) == 2:
            tag = next((key for key in MARKER_IDS if key not in direct))
            recovered = None
            clean = self.clean_references.get(eye)
            if clean is not None:
                clean_image, clean_quads, clean_stamp = clean
                if stamp - clean_stamp < 0.26:
                    recovered = self.follow_visible_cells(clean_image, gray, tag, clean_quads, direct)
            if recovered is None:
                recovered = self.locate_occluded(gray, tag, direct, self.planar_references.get(eye))
            if recovered is not None:
                assisted[tag] = recovered
        elif len(direct) == 3:
            self.clean_references[eye] = (gray, direct, stamp)
            self.planar_references[eye] = direct
        recent_missing = [tag for tag in old_quads if tag not in direct and tag not in assisted and (stamp - decoded_at.get(tag, 0) < 0.95)]
        moved = self.follow_corners(old_image, gray, recent_missing, old_quads) if recent_missing and len(direct) < 2 else {}
        if recent_missing and len(direct) < 2:
            anchors = {key: quad for key, quad in {**direct, **moved}.items() if key in old_quads}
            pending = [key for key in recent_missing if key not in moved]
            if len(anchors) >= 2 and pending:
                key = pending[0]
                quad = self.follow_visible_cells(old_image, gray, key, old_quads, anchors)
                if quad is not None:
                    assisted[key] = quad
        for tag in direct:
            decoded_at[tag] = stamp
        detected = {**assisted, **moved, **direct}
        self.decoded_ids[eye] = set(direct)
        self.flow_ids[eye] = set(moved) | set(assisted)
        self.assisted_ids[eye] = set(assisted)
        self.image_history[eye] = (gray, detected, decoded_at)
        self.rois[eye] = {tag: quad for tag, quad in {**prior, **detected}.items() if tag in detected or stamp - decoded_at.get(tag, 0.0) < 1.45}
        return detected

    def locate_occluded(self, gray, tag, anchors, reference):
        ids = sorted(anchors)
        target = np.vstack([anchors[key] for key in ids]).astype(np.float32)
        predictions = []
        if reference is not None:
            source = np.vstack([reference[key] for key in ids]).astype(np.float32)
            old = reference[tag]
            affine, _ = cv2.estimateAffine2D(source, target, ransacReprojThreshold=2.0, maxIters=35, refineIters=5)
            if affine is not None:
                predictions.append(old @ affine[:, :2].T + affine[:, 2])
            warp, _ = cv2.findHomography(source, target)
            if warp is not None:
                predictions.append(cv2.perspectiveTransform(old[None], warp)[0])
        if self.layout is not None:
            model = self.layout.corners[:, :, :2] * 1000
            warp, _ = cv2.findHomography(model[ids].reshape(-1, 2), target)
            if warp is not None:
                predictions.append(cv2.perspectiveTransform(model[tag:tag + 1], warp)[0])
        for expected in predictions:
            recovered = self.locate_code(gray, tag, expected)
            if recovered is not None:
                return recovered
        return None

    @staticmethod
    def locate_code(gray, tag, expected):
        """Locate an intact part of the known code within a bounded projected region."""
        if not np.isfinite(expected).all():
            return None
        expected = expected.astype(np.float32)
        edges = np.linalg.norm(np.roll(expected, -1, axis=0) - expected, axis=1)
        if not cv2.isContourConvex(expected) or edges.min() < 10 or edges.max() > 4 * edges.min() or (not np.all((expected >= 0) & (expected < np.array(gray.shape[::-1])))):
            return None
        square = np.float32([[26, 26], [85, 26], [85, 85], [26, 85]])
        transform = cv2.getPerspectiveTransform(expected, square)
        patch = cv2.warpPerspective(gray, transform, (112, 112))
        averaged = cv2.boxFilter(patch, cv2.CV_32F, (5, 5))
        centers = np.arange(6) * 10 + 31
        pattern = MARKER_CELLS[tag].ravel()
        inner = np.arange(36).reshape(6, 6)[1:-1, 1:-1].ravel()

        def compare(shifts):
            x = centers[None, None, :] + shifts[:, None, 0:1]
            y = centers[None, :, None] + shifts[:, 1:2, None]
            values = averaged[y, x].reshape(-1, 36)
            black = np.median(values[:, ~pattern], axis=1)
            white = np.median(values[:, pattern], axis=1)
            contrast = white - black
            observed = values > (black + 0.48 * contrast)[:, None]
            differences = observed != pattern
            wrong_inside = differences[:, inner].sum(axis=1)
            wrong_border = differences.sum(axis=1) - wrong_inside
            alternatives = np.count_nonzero(observed[:, None, inner] != MARKER_CODES[None], axis=2)
            alternatives[:, tag * 4] = 16
            unique = alternatives.min(axis=1) - wrong_inside
            valid = (contrast >= 30) & (wrong_inside <= 3) & (wrong_border <= 6) & (unique >= 1) & (observed[:, pattern].sum(axis=1) >= max(3, int(pattern.sum()) - 2))
            norm = np.clip((values - black[:, None]) / np.maximum(contrast[:, None], 1.0), 0.0, 1.0)
            mismatch = np.abs(norm - pattern)
            score = 3 * wrong_inside + wrong_border + 0.65 * mismatch[:, inner].sum(axis=1)
            score += 0.12 * mismatch.sum(axis=1) + 0.035 * np.linalg.norm(shifts, axis=1)
            score[~valid] = np.inf
            best = int(np.argmin(score))
            return (shifts[best], score[best])
        offsets = np.arange(-21, 22, 3)
        grid = np.array(np.meshgrid(offsets, offsets)).reshape(2, -1).T
        shift, score = compare(grid)
        if not np.isfinite(score):
            return None
        local = np.array(np.meshgrid(np.arange(-2, 3), np.arange(-2, 3))).reshape(2, -1).T + shift
        shift, refined = compare(local)
        if not np.isfinite(refined):
            return None
        result = cv2.perspectiveTransform((square + shift).astype(np.float32)[None], np.linalg.inv(transform))[0]
        return result.astype(float)

    @staticmethod
    def matches_cells(gray, tag, quad, max_inner, *, partial=False):
        square = np.array([[0, 0], [59, 0], [59, 59], [0, 59]], dtype='float32')
        transform = cv2.getPerspectiveTransform(quad.astype('float32'), square)
        patch = cv2.warpPerspective(gray, transform, (60, 60))
        samples = np.arange(6)[:, None] * 10 + np.arange(3, 8)
        cells = np.median(patch[samples[:, None, :, None], samples[None, :, None, :]], axis=(2, 3)).astype('uint8')
        if float(np.ptp(cells)) < 28:
            return False
        _, bits = cv2.threshold(cells, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
        expected = cv2.aruco.generateImageMarker(DICTIONARY, tag, 6)
        differences = bits != expected
        if differences.sum() <= 6 and differences[1:-1, 1:-1].sum() <= max_inner:
            return True
        if not partial:
            return False
        for a, b in ((0, 2), (2, 0), (0, 1), (1, 0), (0, 0)):
            for c, d in ((0, 2), (2, 0), (0, 1), (1, 0), (0, 0)):
                if not 1 <= a + b + c + d <= 3 or (6 - a - b) * (6 - c - d) < 23:
                    continue
                visible = np.zeros((6, 6), dtype=bool)
                visible[a:6 - b, c:6 - d] = True
                interior = visible[1:-1, 1:-1]
                if interior.sum() >= 11 and (expected[visible] == 255).sum() >= 3 and (differences[visible].sum() <= 2) and (differences[1:-1, 1:-1][interior].sum() <= 1):
                    return True
        return False

    @staticmethod
    def follow_corners(old_gray, gray, missing, old_quads):
        original = np.vstack([old_quads[tag] for tag in missing]).astype('float32')
        old_gray, offset = Tracker.crop(old_gray, original, 38)
        x, y = offset
        height, width = old_gray.shape
        gray = gray[y:y + height, x:x + width]
        original -= offset
        moved, ok, error = cv2.calcOpticalFlowPyrLK(old_gray, gray, original, None, winSize=(15, 15), maxLevel=2)
        if moved is None or not np.isfinite(moved).all():
            return {}
        back, reverse, _ = cv2.calcOpticalFlowPyrLK(gray, old_gray, moved, None, winSize=(15, 15), maxLevel=2)
        if back is None:
            return {}
        valid = (ok.ravel() > 0) & (reverse.ravel() > 0) & (error.ravel() < 21) & (np.linalg.norm(back - original, axis=1) < 0.85)
        output = {}
        for tag, old, new, points_ok in zip(missing, original.reshape(-1, 4, 2), moved.reshape(-1, 4, 2), valid.reshape(-1, 4)):
            measured = int(points_ok.sum())
            if measured < 3:
                continue
            if measured == 3:
                repair = cv2.getAffineTransform(old[points_ok], new[points_ok])
                new[~points_ok] = old[~points_ok] @ repair[:, :2].T + repair[:, 2]
            if not cv2.isContourConvex(new) or not 0.72 < cv2.contourArea(new) / max(1.0, cv2.contourArea(old)) < 1.34:
                continue
            if Tracker.matches_cells(gray, tag, new, 2 if measured == 3 else 4):
                output[tag] = new.astype('float64') + offset
        return output

    @staticmethod
    def follow_visible_cells(old_gray, gray, tag, old_quads, anchors):
        """Verify the projected tag against its visible pixels after a partial occlusion."""
        old = old_quads[tag].astype('float32')
        warp, _ = cv2.findHomography(np.vstack([old_quads[k] for k in anchors]), np.vstack(list(anchors.values())))
        if warp is None:
            return None
        expected = cv2.perspectiveTransform(old[None], warp)[0]
        if not np.isfinite(expected).all() or np.max(np.abs(expected - old)) > 34:
            return None
        if not cv2.isContourConvex(expected) or not Tracker.matches_cells(gray, tag, expected, 3, partial=True):
            return None
        region, offset = Tracker.crop(old_gray, np.vstack((old, expected)), 22)
        if region.size == 0:
            return None
        x, y = offset
        height, width = region.shape
        current = gray[y:y + height, x:x + width]
        mask = np.zeros(region.shape, dtype='uint8')
        cv2.fillConvexPoly(mask, np.rint(old - offset).astype('int32'), 255)
        points = cv2.goodFeaturesToTrack(region, 22, 0.035, 2.2, mask=mask, blockSize=3)
        if points is None or len(points) < 6:
            return None
        initial = cv2.perspectiveTransform((points + offset).astype('float32'), warp) - offset
        initial = initial.astype('float32')
        new, ok, error = cv2.calcOpticalFlowPyrLK(region, current, points, initial.copy(), winSize=(13, 13), maxLevel=1, flags=cv2.OPTFLOW_USE_INITIAL_FLOW)
        if new is None or not np.isfinite(new).all():
            return None
        back, reverse, _ = cv2.calcOpticalFlowPyrLK(current, region, new, None, winSize=(13, 13), maxLevel=1)
        if back is None:
            return None
        valid = (ok.ravel() > 0) & (reverse.ravel() > 0) & (error.ravel() < 29)
        valid &= np.linalg.norm((back - points).reshape(-1, 2), axis=1) < 1.0
        residuals = (new - initial).reshape(-1, 2)
        valid &= np.linalg.norm(residuals, axis=1) < 3.0
        if valid.sum() < 5:
            return None
        displacement = np.median(residuals[valid], axis=0)
        valid &= np.linalg.norm(residuals - displacement, axis=1) < 1.35
        if valid.sum() < 5:
            return None
        covered = cv2.contourArea(cv2.convexHull(points[valid].reshape(-1, 2)))
        if covered < 0.105 * cv2.contourArea(old):
            return None
        result = expected + displacement
        return result.astype('float64') if Tracker.matches_cells(gray, tag, result, 3, partial=True) else None

    def stereo(self, detections, projection):
        ids = sorted(set(detections[0]).intersection(detections[1]))
        if len(ids) < 2:
            return (None, tr('两眼共同看见的标记少于两个'))
        left, right = [np.vstack([view[i] for i in ids]) for view in detections]
        if np.max(np.abs(left[:, 1] - right[:, 1])) > 2.5:
            return (None, tr('两眼角点未对齐，请检查双目标定'))
        h = cv2.triangulatePoints(*projection, left.T, right.T).T
        if np.any(np.abs(h[:, 3]) < 1e-10):
            return (None, tr('三角化退化'))
        xyz = h[:, :3] / h[:, 3, None]
        if np.min(xyz[:, 2]) <= 0 or not np.all(np.isfinite(xyz)):
            return (None, tr('三角化深度无效'))
        model = self.layout.corners[ids].reshape(-1, 3)
        r, c = rigid_transform(model, xyz)
        predicted = model @ r.T + c
        residual = np.linalg.norm(predicted - xyz, axis=1)
        if np.sqrt(np.mean(residual ** 2)) > 0.006:
            return (None, tr('三维角点与贴纸排版不符'))
        errors = []
        for p, observed in zip(projection, (left, right)):
            image = np.column_stack((predicted, np.ones(len(model)))) @ p.T
            errors.extend(np.linalg.norm(image[:, :2] / image[:, 2, None] - observed, axis=1))
        return ((r, c, float(np.sqrt(np.mean(np.square(errors))))), '')

    def color(self, detection, k):
        ids = sorted(detection)
        if len(ids) < 2:
            return (None, tr('至少需要两个可见标记'))
        model = self.layout.corners[ids].reshape(-1, 3)
        image = np.vstack([detection[i] for i in ids])
        choices = []
        if self.previous is not None:
            rv, tv = cv2.solvePnPRefineLM(model, image, k, None, cv2.Rodrigues(self.previous)[0], self.previous_center.reshape(3, 1).copy())
            r = cv2.Rodrigues(rv)[0]
            c = tv.ravel()
            projected = cv2.projectPoints(model, rv, tv, k, None)[0].reshape(-1, 2)
            error = float(np.sqrt(np.mean(np.sum((image - projected) ** 2, axis=1))))
            if np.isfinite(error) and c[2] > 0 and (np.dot(r[:, 2], c) > 0):
                prior_fit = (r, c, error)
                if error <= 1.2 and np.linalg.norm(r - self.previous) < 0.105 and (np.linalg.norm(c - self.previous_center) < 0.005):
                    return (prior_fit, '')
                choices.append(prior_fit)
        _, rotations, translations, _ = cv2.solvePnPGeneric(model, image, k, None, flags=cv2.SOLVEPNP_IPPE)
        for rv, tv in zip(rotations, translations):
            r = cv2.Rodrigues(rv)[0]
            c = tv.ravel()
            if not np.isfinite(r).all() or c[2] <= 0 or np.dot(r[:, 2], c) <= 0:
                continue
            rv, tv = cv2.solvePnPRefineLM(model, image, k, None, rv, tv)
            projected = cv2.projectPoints(model, rv, tv, k, None)[0].reshape(-1, 2)
            error = float(np.sqrt(np.mean(np.sum((image - projected) ** 2, axis=1))))
            choices.append((cv2.Rodrigues(rv)[0], tv.ravel(), error))
        choices = [item for item in choices if np.isfinite(item[2])]
        if not choices:
            return (None, tr('盘面姿态求解失败'))
        best = min((p[2] for p in choices))
        nearby = [p for p in choices if p[2] <= best + 0.32]
        if self.previous is not None:
            chosen = min(nearby, key=lambda p: np.linalg.norm(p[0] - self.previous) + 12 * np.linalg.norm(p[1] - self.previous_center))
        elif len(nearby) > 1 and np.linalg.norm(nearby[0][0] - nearby[1][0]) > 0.16:
            return (None, tr('视角近似正对且姿态有歧义，请稍微斜拍'))
        else:
            chosen = min(choices, key=lambda p: p[2])
        return (chosen, '')

    def retry_without_outlier(self, detections, calibration, prior):
        """Try the two corroborating image observations if one square shifts alone."""
        if len(detections) != 1 or len(detections[0]) != 3:
            return None
        observed = detections[0]
        predicted = project_tags(self.layout, prior, calibration, False)[0]
        deviations = np.asarray([observed[tag] - predicted[tag] for tag in MARKER_IDS])
        shift = np.median(deviations.reshape(-1, 2), axis=0)
        errors = np.sqrt(np.mean(np.sum((deviations - shift) ** 2, axis=2), axis=1))
        worst = int(np.argmax(errors))
        if errors[worst] < max(2.1, 1.75 * float(np.median(errors))):
            return None
        fit, _ = self.fit([{key: value for key, value in observed.items() if key != MARKER_IDS[worst]}], calibration, update_prior=False)
        return fit

    def measure(self, views, calibration):
        detections = [self.detect(view, eye) for eye, view in enumerate(views)]
        pose, reason = self.fit(detections, calibration)
        return (detections, pose, reason)

    def fit(self, detections, calibration, *, update_prior=True):
        if self.layout is None:
            return (None, tr('请学习现有贴法'))
        pose, reason = self.stereo(detections, calibration) if len(detections) == 2 else self.color(detections[0], calibration)
        if pose is not None:
            if not np.isfinite(pose[2]) or pose[2] > 2.2:
                return (None, fmt(tr('重投影误差 {1} px，请检查贴法或重新学习'), {'1': f'{pose[2]:.1f}'}))
            if update_prior:
                self.remember(pose)
        return (pose, reason)

    def remember(self, pose):
        self.previous, self.previous_center = pose[:2]

def project_tags(layout, pose, calibration, stereo):
    rotation, center, _ = pose
    model = layout.corners.reshape(-1, 3)
    if stereo:
        xyz = np.column_stack((model @ rotation.T + center, np.ones(len(model))))
        pixels = [xyz @ p.T for p in calibration]
        return [(view[:, :2] / view[:, 2, None]).reshape(3, 4, 2) for view in pixels]
    rv = cv2.Rodrigues(rotation)[0]
    return [cv2.projectPoints(model, rv, center, calibration, None)[0].reshape(3, 4, 2)]

def average_reference(poses, upper_surface):
    rotations = np.array([p[0] for p in poses])
    centres = np.array([p[1] for p in poses])
    u, _, vt = np.linalg.svd(rotations.mean(axis=0))
    mean = u @ np.diag([1.0, 1.0, np.linalg.det(u @ vt)]) @ vt
    if np.quantile(np.linalg.norm(rotations - mean, axis=(1, 2)), 0.85) > 0.09:
        raise ValueError(tr('当前晃动较大，请等幅度小些再设零'))
    centre = np.median(centres, axis=0)
    if np.quantile(np.linalg.norm(centres - centre, axis=1), 0.85) > 0.012:
        raise ValueError(tr('当前平移较大，请等幅度小些再设零'))
    sign = -1 if upper_surface else 1
    return (mean @ np.diag([1, sign, sign]), centre)

def in_reference(pose, reference):
    basis, origin = reference
    r, c, error = pose
    rotation = basis.T @ r
    centre = basis.T @ (c - origin)
    angle = math.degrees(math.atan2(rotation[1, 0], rotation[0, 0]))
    return (rotation, centre, error, angle)

def periods(rows):
    """Find signed extrema using local quadratic fits on observed times only."""
    samples = np.array([(r['time_s'], r['yaw_deg']) for r in rows if r['yaw_deg'] is not None], dtype=float)
    if len(samples) < 30:
        return ([], [], None)
    times, angles = samples.T
    delta = np.diff(times)
    dt = np.median(delta)
    if not dt > 0:
        return ([], [], None)
    gap_limit = max(3.5 * dt, 0.1)
    spans = np.split(np.arange(len(times)), np.flatnonzero(delta > gap_limit) + 1)
    center = equilibrium_angle(rows)
    candidates = []
    amplitude = float(np.percentile(angles, 95) - np.percentile(angles, 5))
    threshold = max(0.2, 0.12 * amplitude)
    for span in spans:
        if len(span) < 13:
            continue
        t, a = (times[span], angles[span])
        smooth = np.convolve(np.pad(a, 2, mode='edge'), [1, 2, 3, 2, 1], mode='valid') / 9
        found = []
        current, before, after = (smooth[4:-4], smooth[3:-5], smooth[5:-3])
        high = (current >= before) & (current > after) & (current >= center + threshold)
        low = (current <= before) & (current < after) & (current <= center - threshold)
        for index in np.flatnonzero(high | low):
            i = index + 4
            is_max = high[index]
            local = slice(i - 3, i + 4)
            x = t[local] - t[i]
            q, m, b = np.polynomial.polynomial.polyfit(x, a[local], 2)[::-1]
            if is_max and q >= 0 or (not is_max and q <= 0):
                continue
            offset = -m / (2 * q)
            if offset < t[i - 1] - t[i] or offset > t[i + 1] - t[i]:
                continue
            item = (float(t[i] + offset), float(q * offset ** 2 + m * offset + b), 1 if is_max else -1)
            if found and found[-1][2] == item[2]:
                if abs(item[1] - center) > abs(found[-1][1] - center):
                    found[-1] = item
            else:
                found.append(item)
        if len(found) >= 3:
            candidates.append(found)
    return select_continuous_cycles(candidates, dt)

def select_continuous_cycles(spans, dt):
    """Find repeatable runs, then combine only those with a common period."""
    pieces = []
    candidates = []
    for points in spans:
        gaps = np.diff([peak[0] for peak in points])
        full = gaps[:-1] + gaps[1:]
        balance = np.minimum(gaps[:-1], gaps[1:]) / full
        levels = np.asarray([p[1] for p in points])
        half_amplitudes = np.abs(np.diff(levels))
        pair_amplitude = np.minimum(half_amplitudes[:-1], half_amplitudes[1:]) / np.maximum(half_amplitudes[:-1], half_amplitudes[1:])
        usable = (balance >= 0.3) & (pair_amplitude >= 0.55) & (full > 12 * dt)
        candidates.append((points, full, usable))
        seen = set()
        for index in np.flatnonzero(usable):
            trial = full[index]
            nearby = usable & (np.abs(full - trial) <= np.maximum(2.6 * dt, 0.11 * trial))
            boundaries = np.r_[-1, np.flatnonzero(~nearby), len(nearby)]
            insertion = np.searchsorted(boundaries, index)
            start, end = (boundaries[insertion - 1] + 1, boundaries[insertion])
            if end - start < 4 or (start, end) in seen:
                continue
            seen.add((start, end))
            support = full[start:end]
            spread = float(np.median(np.abs(support - np.median(support))))
            pieces.append((len(support), -spread, points[start:end + 2], support.tolist()))
    if not pieces:
        return ([], [], None)
    _, _, _, strongest = max(pieces, key=lambda item: item[:2])
    baseline = float(np.median(strongest))
    extrema, cycles = (set(), {})
    tolerance = max(2.6 * dt, 0.085 * baseline)
    for points, durations, usable in candidates:
        for index in np.flatnonzero(usable & (np.abs(durations - baseline) <= tolerance)):
            first, middle, last = points[index:index + 3]
            extrema.update((first, middle, last))
            cycles[first[0], last[0]] = float(durations[index])
    intervals = [cycles[pair] for pair in sorted(cycles)]
    if len(intervals) < 4:
        return ([], [], None)
    return (sorted(extrema), intervals, float(np.median(intervals)))

def equilibrium_angle(rows):
    angles = [row['yaw_deg'] for row in rows if row['yaw_deg'] is not None]
    return float(np.mean(np.percentile(angles, [8, 92]))) if angles else 0.0

def sample_breaks(times, available):
    """Return the boundaries the plot must leave open, including one missing sample."""
    times = np.asarray(times, dtype=float)
    available = np.asarray(available, dtype=bool)
    boundaries = np.zeros(len(times), dtype=bool)
    if len(times) > 1:
        steps = np.diff(times)
        positive = steps[steps > 0]
        limit = max(0.025, 1.7 * float(np.median(positive))) if len(positive) else 0.025
        boundaries[1:] = (steps > limit) | (steps <= 0) | ~available[:-1] | ~available[1:]
    return boundaries

def confirmed_extrema(times, angles, dt, reversal):
    """Confirm a turning point only after a genuine reversal of the swing."""
    if len(times) < 13:
        return []
    t = times[2:-2]
    smooth = np.convolve(angles, [1, 2, 3, 2, 1], mode='valid') / 9
    fit_half = max(3, min(6, round(0.15 / dt)))
    direction = 0
    candidate = high = low = 0
    peaks = []
    for i in range(1, len(smooth)):
        if direction == 0:
            if smooth[i] >= smooth[high]:
                high = i
            if smooth[i] <= smooth[low]:
                low = i
            if smooth[high] - smooth[low] >= reversal:
                direction = 1 if low < high else -1
                candidate = high if direction == 1 else low
            continue
        if direction * (smooth[i] - smooth[candidate]) >= 0:
            candidate = i
            continue
        if direction * (smooth[candidate] - smooth[i]) < reversal or i - candidate < fit_half:
            continue
        stamp, value = (t[candidate], smooth[candidate])
        if candidate >= fit_half:
            local = slice(candidate - fit_half, candidate + fit_half + 1)
            x = t[local] - stamp
            b, m, q = np.polynomial.polynomial.polyfit(x, smooth[local], 2)
            if direction * q < 0:
                offset = -m / (2 * q)
                if x[0] <= offset <= x[-1]:
                    stamp, value = (stamp + offset, q * offset ** 2 + m * offset + b)
        if peaks:
            reversal = max(0.2, 0.1 * abs(value - peaks[-1][1]))
        peaks.append((float(stamp), float(value), direction))
        direction = -direction
        candidate = candidate + 1 + int(np.argmax(direction * smooth[candidate + 1:i + 1]))
    return peaks

def qualified_cycles(rows, *, skip_startup=0):
    """Confirm complete, independently observed swings in chronological order."""
    samples = np.array([(row['time_s'], row['yaw_deg']) for row in rows if row['yaw_deg'] is not None], dtype=float)
    if len(samples) < 60:
        return []
    times, angles = samples.T
    initial = angles[:60]
    dt = float(np.median(np.diff(times[:60])))
    if not dt > 0:
        return []
    reversal = max(0.2, 0.1 * float(np.percentile(initial, 95) - np.percentile(initial, 5)))
    gaps = np.diff(times)
    breaks = np.flatnonzero((gaps > max(0.12, 3.5 * dt)) | (gaps <= 0)) + 1
    spans = np.split(np.arange(len(times)), breaks)
    output = []
    pending = None
    peak_count = 0
    for span in spans:
        peaks = confirmed_extrema(times[span], angles[span], dt, reversal)
        for i, (first, middle, last) in enumerate(zip(peaks, peaks[1:], peaks[2:])):
            if first[2] != 1 or peak_count + i < skip_startup:
                continue
            duration = last[0] - first[0]
            if duration <= 12 * dt or not 0.32 < (middle[0] - first[0]) / duration < 0.68:
                continue
            swings = (first[1] - middle[1], last[1] - middle[1])
            if min(swings) < 0.4 or min(swings) < 0.55 * max(swings):
                continue
            left, right = np.searchsorted(times, (first[0], last[0]))
            if right - left < 0.75 * duration / dt:
                continue
            cycle = (first, middle, last)
            if not output:
                if pending is None:
                    pending = cycle
                    continue
                previous = pending[-1][0] - pending[0][0]
                if abs(duration - previous) <= max(3 * dt, 0.12 * previous):
                    output.append(pending)
                else:
                    pending = cycle
                    continue
            baseline = float(np.median([end[0] - start[0] for start, _, end in output[-8:]]))
            if abs(duration - baseline) <= max(3 * dt, 0.12 * baseline):
                output.append(cycle)
        peak_count += len(peaks)
    return output

def timing_summary(rows):
    times = np.array([row['time_s'] for row in rows])
    if len(times) < 2:
        return dict(gaps=0, longest_ms=0.0)
    dt = np.diff(times)
    return dict(gaps=int(np.count_nonzero(dt > max(0.085, 2.5 * np.median(dt)))), longest_ms=float(np.max(dt) * 1000))

def zero_crossings(rows, extrema, *, cycles=None, equilibrium=None):
    """Find observed brackets for the equilibrium crossings between opposite ends."""
    samples = [(row['time_s'], row['yaw_deg']) for row in rows if row['yaw_deg'] is not None]
    if len(samples) < 2:
        return []
    t, a = np.array(samples).T
    a = a - (equilibrium_angle(rows) if equilibrium is None else equilibrium)
    dt = float(np.median(np.diff(t)))
    if len(extrema) < 2:
        return []
    max_half_period = 1.55 * np.median(np.diff([peak[0] for peak in extrema]))
    output = []
    pairs = zip(extrema, extrema[1:]) if cycles is None else (pair for first, middle, last in cycles for pair in ((first, middle), (middle, last)))
    for left, right in pairs:
        if left[2] == right[2] or right[0] - left[0] > max_half_period:
            continue
        start, stop = np.searchsorted(t, (left[0], right[0]))
        choices = []
        for i in range(start, min(stop, len(t) - 1)):
            if t[i + 1] - t[i] > max(0.1, 3.5 * dt):
                continue
            if a[i] * left[2] >= 0 and a[i + 1] * left[2] < 0:
                stamp = t[i] - a[i] * (t[i + 1] - t[i]) / (a[i + 1] - a[i])
                choices.append(float(stamp))
        if choices:
            middle = (left[0] + right[0]) / 2
            output.append(min(choices, key=lambda stamp: abs(stamp - middle)))
    return output
