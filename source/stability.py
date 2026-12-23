"""Reject isolated pose jumps and smooth the rendered rigid transform."""
from trifilar_i18n import tr, fmt
import math
from collections import deque
import cv2
import numpy as np

def rotation_offset(previous, current):
    return cv2.Rodrigues(previous.T @ current)[0].ravel()

def close_pose(first, second, elapsed):
    max_angle = max(4.5, min(16.0, 110.0 * elapsed))
    max_shift = max(0.0055, min(0.018, 0.13 * elapsed))
    angle = math.degrees(np.linalg.norm(rotation_offset(first[0], second[0])))
    return angle <= max_angle and np.linalg.norm(first[1] - second[1]) <= max_shift

class PoseGate:

    def __init__(self):
        self.last = None
        self.pending = None
        self.pending_count = 0

    def accept(self, pose, stamp):
        if pose is None:
            self.pending_count = 0
            return None
        if self.last is not None:
            old, old_stamp = self.last
            elapsed = max(0.0, stamp - old_stamp)
            if not close_pose(old, pose, elapsed):
                if self.pending_count and stamp - self.pending[1] <= 0.12 and close_pose(self.pending[0], pose, 0.025):
                    self.pending_count += 1
                else:
                    self.pending_count = 1
                self.pending = (pose, stamp)
                if self.pending_count < 4 or elapsed < 0.23:
                    return None
        self.pending_count = 0
        self.last = (pose, stamp)
        return pose

class PoseDisplay:

    def __init__(self):
        self.pose = None
        self.stamp = None

    def update(self, pose, stamp):
        if pose is None:
            return self.pose if self.stamp is not None and 0 <= stamp - self.stamp < 0.55 else None
        if self.pose is None or self.stamp is None or stamp - self.stamp >= 0.4 or (stamp < self.stamp):
            self.pose = pose
        else:
            previous, center, _ = self.pose
            rotation, position, error = pose
            dt = stamp - self.stamp
            alpha_angle = 1 - math.exp(-dt / 0.06)
            alpha_position = 1 - math.exp(-dt / 0.115)
            step = rotation_offset(previous, rotation) * alpha_angle
            self.pose = (previous @ cv2.Rodrigues(step)[0], center + alpha_position * (position - center), error)
        self.stamp = stamp
        return self.pose

class AngleGate:

    def __init__(self):
        self.last = None
        self.previous_stamp = None
        self.steps = deque(maxlen=15)
        self.offsets = deque(maxlen=18)
        self.method = 'missing'

    def accept(self, angle, stamp, pose_angle=None):
        """Use a corroborated current pose when the planar estimate is rejected."""
        self.method = 'missing'
        if self.previous_stamp is not None:
            interval = stamp - self.previous_stamp
            if 0.008 <= interval <= 0.1:
                self.steps.append(interval)
        self.previous_stamp = stamp
        nominal = float(np.median(self.steps)) if len(self.steps) >= 5 else 0.0

        def plausible(value):
            if value is None or not math.isfinite(value):
                return False
            if self.last is None:
                return True
            before, previous = self.last
            elapsed = stamp - previous
            delta = (value - before + 180) % 360 - 180
            return elapsed >= 0.22 or abs(delta) <= max(4.0, 145 * max(elapsed, nominal))
        while self.offsets and stamp - self.offsets[0][0] > 1.0:
            self.offsets.popleft()
        if plausible(angle):
            self.method = 'plane'
            if pose_angle is not None and math.isfinite(pose_angle):
                difference = (angle - pose_angle + 180) % 360 - 180
                if abs(difference) <= 7.0:
                    self.offsets.append((stamp, difference))
        elif pose_angle is not None and math.isfinite(pose_angle) and (len(self.offsets) >= 4):
            corrected = pose_angle + float(np.median([value for _, value in self.offsets]))
            if not plausible(corrected):
                return None
            angle = corrected
            self.method = 'pose'
        else:
            return None
        if self.last is not None:
            before, _ = self.last
            angle = before + (angle - before + 180) % 360 - 180
        self.last = (angle, stamp)
        return angle

def recorded_pose(pose):
    if pose is None:
        return None
    rotation, center, error = pose
    return dict(rotation=rotation.tolist(), center_m=center.tolist(), reprojection_px=error)

def replay_poses(rows):
    smoother = PoseDisplay()
    visible = []
    for row in rows:
        measured = row['pose']
        pose = None if measured is None else (np.asarray(measured['rotation']), np.asarray(measured['center_m']), measured['reprojection_px'])
        visible.append(recorded_pose(smoother.update(pose, row['time_s'])))
    return visible

class CenterTrack:
    """Keep the measured trail; mark short display-only joins across missing poses."""

    def __init__(self):
        self.times = []
        self.points = []
        self.links = []
        self.previous = None
        self.missing = False

    def append(self, stamp, point):
        if point is None:
            self.missing = True
            return
        if self.previous is None:
            self.add_point(stamp, point, 0)
        else:
            last, last_point = self.previous
            if self.missing or stamp - last > 0.1:
                if self.times[-1] < last:
                    self.add_point(last, last_point, 1)
                link = 2 if stamp - last <= 0.45 else 0
                self.add_point(stamp, point, link)
            elif stamp - self.times[-1] >= 0.07:
                self.add_point(stamp, point, 1)
        self.previous = (stamp, point)
        self.missing = False

    def add_point(self, stamp, point, link):
        self.times.append(stamp)
        self.points.append(point)
        self.links.append(link)

def fixed_preview_bounds(shape, detections):
    """Pick a crop once, from the first suitable detection set."""
    if len(detections) < 2:
        return None
    points = np.vstack(list(detections.values()))
    center = np.mean(points, axis=0)
    margin = max(70, int(np.ptp(points, axis=0).max() * 0.95))
    left, top = np.maximum(np.floor(center - margin).astype(int), 0)
    right, bottom = np.minimum(np.ceil(center + margin).astype(int), (shape[1], shape[0]))
    return (int(left), int(top), int(right), int(bottom))
