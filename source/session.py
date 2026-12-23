from trifilar_i18n import tr, fmt
import csv
import json
from pathlib import Path
import threading
import time
import cv2
import numpy as np
from PySide6.QtCore import QThread, Signal
from cameras import OrbbecCamera, StereoCamera, MonoCamera
from frame_buffer import CameraBuffer
from measurement import LayoutLearning, Tracker, average_reference, equilibrium_angle, in_reference, project_tags, qualified_cycles, timing_summary, zero_crossings
from plane import locate_hole, plane_angle, recenter
from stability import AngleGate, PoseDisplay, PoseGate, close_pose, recorded_pose

def demo_frame(seconds, layout):
    width, height = (700, 480)
    k = np.array([[830.0, 0, width / 2], [0, 830.0, height / 2], [0, 0, 1.0]])
    angle = 0.093 * np.sin(2 * np.pi * seconds / 1.84) * np.exp(-seconds / 55) if seconds >= 0 else 0
    v = np.array([0.22, -0.12, 0.0])
    spin = cv2.Rodrigues(np.array([0.0, 0.0, angle]))[0]
    r = cv2.Rodrigues(v)[0] @ spin
    c = np.array([0.002 * np.sin(2 * np.pi * max(0, seconds) / 2.5), 0.0, 0.64 - 0.0015 * (angle / 0.093) ** 2])
    model = layout.corners
    points = cv2.projectPoints(model.reshape(12, 3), cv2.Rodrigues(r)[0], c, k, None)[0].reshape(3, 4, 2)
    from measurement import DICTIONARY, MARKER_IDS
    frame = np.full((height, width, 3), 235, dtype='uint8')
    square = np.array([[0, 0], [119, 0], [119, 119], [0, 119]], dtype='float32')
    for marker_id, quad in zip(MARKER_IDS, points):
        image = cv2.aruco.generateImageMarker(DICTIONARY, marker_id, 120)
        h = cv2.getPerspectiveTransform(square, quad.astype('float32'))
        cv2.warpPerspective(cv2.cvtColor(image, cv2.COLOR_GRAY2BGR), h, (width, height), dst=frame, flags=cv2.INTER_NEAREST, borderMode=cv2.BORDER_TRANSPARENT)
    return ([frame], k, time.perf_counter_ns(), None)

class Capture(QThread):
    failed = Signal(str)

    def __init__(self, mode, config, calibration, layout, upper_surface, tag_size=None, automatic_center=False):
        super().__init__()
        self.mode = mode
        self.config = config
        self.calibration = calibration
        self.layout = layout
        self.upper_surface = upper_surface
        self.lock = threading.Lock()
        self.packet = None
        self.recent = []
        self.rows = []
        self.recording_origin = None
        self.reference = None
        self.recording_since = None
        self.stopping = threading.Event()
        self.camera_buffer = None
        self.stream_mode = mode
        self.preview_paused = threading.Event()
        self.cadence = 1 / 30
        self.tag_size = tag_size
        self.learning = None
        self.draft = None
        self.hole_samples = []
        self.hole_diameter_mm = 19.6
        self.auto_center_result = None
        self.camera_projection = None
        if automatic_center:
            self.draft, self.layout = (layout, None)

    def start_learning(self, diameter_mm):
        with self.lock:
            self.learning = LayoutLearning(diameter_mm, self.tag_size)
            self.learning_started = time.monotonic()
            self.layout = None
            self.draft = None
            self.hole_samples.clear()
            self.auto_center_result = None
            self.reference = None
            self.recent.clear()

    def zero(self):
        with self.lock:
            if len(self.recent) < 10 or self.recent[-1][0] - self.recent[0][0] < 420000000.0 or time.perf_counter_ns() - self.recent[-1][0] > 250000000.0:
                raise ValueError(tr('请让至少两个标记可见，并等圆盘的晃动小一些'))
            self.reference = average_reference([p for _, p in self.recent], self.upper_surface)

    def begin(self):
        with self.lock:
            if self.reference is None:
                raise ValueError(tr('请先在圆盘静止时归零'))
            self.rows = []
            self.packet = None
            self.recording_since = self.recording_origin = time.perf_counter_ns()

    def finish(self):
        with self.lock:
            self.recording_since = None
            rows, self.rows = (self.rows, [])
            return rows

    def samples(self):
        with self.lock:
            return list(self.rows)

    def request_stop(self):
        self.stopping.set()
        camera = self.camera_buffer
        if camera is not None:
            camera.request_stop()

    def run(self):
        camera = None
        try:
            if self.mode == 'orbbec':
                camera = CameraBuffer(lambda: OrbbecCamera(self.config), capacity=8, max_age_s=0.24, profile=True)
            elif self.mode == 'mono':
                camera = CameraBuffer(lambda: MonoCamera(self.config, self.calibration), capacity=8, max_age_s=0.24, profile=True)
            elif self.mode == 'stereo':
                camera = CameraBuffer(lambda: StereoCamera(self.config, self.calibration), capacity=8, max_age_s=0.24, profile=True)
            self.camera_buffer = camera
            tracker = Tracker(self.layout)
            gate, display, angle_gate = (PoseGate(), PoseDisplay(), AngleGate())
            previous_reference = None
            previous_recording = None
            paused = False
            while not self.stopping.is_set():
                if self.preview_paused.is_set():
                    if not paused and camera:
                        camera.set_paused(True)
                    paused = True
                    self.stopping.wait(0.05)
                    continue
                if paused:
                    if camera:
                        camera.set_paused(False)
                    tracker = Tracker(self.layout)
                    gate, display, angle_gate = (PoseGate(), PoseDisplay(), AngleGate())
                    paused = False
                recording = self.recording_since
                if recording is not None and recording != previous_recording:
                    if camera:
                        camera.clear()
                    tracker = Tracker(self.layout)
                    gate, display, angle_gate = (PoseGate(), PoseDisplay(), AngleGate())
                previous_recording = recording
                started = time.perf_counter()
                if camera:
                    views, calibration, host, device, received, frame_index, read_started, ready, dropped = camera.read()
                    self.stream_mode = camera.stream_mode
                else:
                    with self.lock:
                        record = self.recording_since
                    elapsed = started - record / 1000000000.0 if record else -1.0
                    views, calibration, host, device = demo_frame(elapsed, self.layout)
                    received, frame_index = (None, None)
                    read_started, ready, dropped = (host, host, 0)
                analysis_start = time.perf_counter_ns()
                if self.camera_projection is None:
                    self.camera_projection = calibration[0] if len(views) == 2 else np.column_stack((calibration, np.zeros(3)))
                with self.lock:
                    model = self.layout
                    learner = self.learning
                    draft = self.draft
                    reference = self.reference
                    recording = self.recording_since
                if tracker.layout is not model:
                    tracker.layout = model
                    tracker.previous = None
                    gate, display, angle_gate = (PoseGate(), PoseDisplay(), AngleGate())
                if previous_reference is not reference:
                    angle_gate = AngleGate()
                    previous_reference = reference
                detections = [tracker.detect(view, eye) for eye, view in enumerate(views)]
                detected_at = time.perf_counter_ns()
                decoded = [tracker.decoded_ids[eye] for eye in range(len(views))]
                flow = [tracker.flow_ids[eye] for eye in range(len(views))]
                dependable = [{key: quad for key, quad in view.items() if key not in tracker.assisted_ids[i]} for i, view in enumerate(detections)]
                fit_views = dependable if len(set.intersection(*(set(view) for view in dependable))) >= 2 else detections
                if draft is not None:
                    sample = locate_hole(views[0], draft, detections[0], self.hole_diameter_mm)
                    if sample is not None:
                        with self.lock:
                            if self.draft is draft:
                                self.hole_samples.append(sample)
                                self.hole_samples = self.hole_samples[-14:]
                                centers = np.asarray([p for p, r in self.hole_samples])
                                center = np.median(centers, axis=0)
                                supported = np.linalg.norm(centers - center, axis=1) <= 0.0018
                                if supported.sum() >= 7:
                                    result = recenter(draft, np.median(centers[supported], axis=0))
                                    self.layout, self.draft = (result, None)
                                    self.auto_center_result = result
                                    self.recent.clear()
                raw_angle = plane_angle(model, fit_views, calibration, reference, self.upper_surface)
                candidate, reason = tracker.fit(fit_views, calibration, update_prior=False)
                if gate.last is not None:
                    previous_pose, previous_stamp = gate.last
                    dt = host / 1000000000.0 - previous_stamp
                    if dt < 0.13 and (candidate is None or not close_pose(previous_pose, candidate, dt)):
                        alternative = tracker.retry_without_outlier(fit_views, calibration, previous_pose)
                        if alternative is not None and close_pose(previous_pose, alternative, dt):
                            candidate, reason = (alternative, '')
                pose = gate.accept(candidate, host / 1000000000.0)
                if pose is not None:
                    tracker.remember(pose)
                elif candidate is not None:
                    reason = tr('已剔除姿态突跳')
                pose_angle = in_reference(pose, reference)[3] if pose is not None and reference is not None and (pose[2] <= 1.8) else None
                yaw = angle_gate.accept(raw_angle, host / 1000000000.0, pose_angle)
                visual = display.update(pose, host / 1000000000.0)
                projected = project_tags(model, visual, calibration, len(views) == 2) if visual is not None and model is not None else None
                if learner is not None:
                    learner.add({key: detections[0][key] for key in decoded[0]})
                    elapsed = time.monotonic() - self.learning_started
                    if len(learner.samples) >= 18 or (elapsed >= 2.8 and len(learner.samples) >= 8):
                        finished_layout = learner.model()
                        reason = ''
                    elif elapsed >= 9:
                        finished_layout = None
                        reason = tr('学习未完成，请提亮画面或靠近后重试')
                    else:
                        finished_layout = None
                        reason = ''
                    with self.lock:
                        if self.learning is learner and (finished_layout or elapsed >= 9):
                            self.draft = finished_layout
                            self.learning = None
                ms = (time.perf_counter_ns() - analysis_start) / 1000000.0
                row = None
                if recording is not None and host >= recording:
                    direct = sorted(set.intersection(*decoded))
                    image_measured = sorted(set.intersection(*(set(view) for view in detections)))
                    row = dict(host_read_ns=host, device_rgb_ns=device, sdk_rgb_ns=received, rgb_frame_index=frame_index, processing_ms=ms, queue_ms=(analysis_start - host) / 1000000.0, direct_marker_ids=direct, read_wait_ms=(host - read_started) / 1000000.0, prepare_ms=(ready - host) / 1000000.0, ready_queue_ms=(analysis_start - ready) / 1000000.0, detect_ms=(detected_at - analysis_start) / 1000000.0, pose_ms=(time.perf_counter_ns() - detected_at) / 1000000.0, dropped_frames=dropped, image_tracked_ids=[tag for tag in image_measured if tag not in direct], reason=reason, pose=None, yaw_deg=yaw, plane_yaw_deg=raw_angle, pose_yaw_deg=pose_angle, yaw_method=angle_gate.method)
                    if pose is not None and reference is not None:
                        r, c, error, _ = in_reference(pose, reference)
                        shown = in_reference(visual, reference)
                        row.update(pose=recorded_pose((r, c, error)), display_pose=recorded_pose(shown[:3]))
                with self.lock:
                    if self.draft is not None:
                        reason = ''
                    self.packet = (views, detections, pose, reason, host, ms, projected, visual, decoded, flow, yaw)
                    self.recent = [(stamp, p) for stamp, p in self.recent if host - stamp < 1350000000.0]
                    if pose is not None and model is self.layout:
                        self.recent.append((host, pose))
                    if row is not None and self.recording_since == recording and (reference is self.reference):
                        self.rows.append(row)
                if camera is None:
                    self.stopping.wait(max(0.0, self.cadence - (time.perf_counter() - started)))
        except Exception as err:
            if not self.stopping.is_set():
                self.failed.emit(str(err))
        finally:
            if camera:
                camera.close()
            self.camera_buffer = None

def assign_times(rows, record_start=None, *, stable=False):
    if not rows:
        return 'host_read_ns'
    reference = rows[:60] if stable else rows
    host_elapsed = (reference[-1]['host_read_ns'] - reference[0]['host_read_ns']) / 1000000000.0
    clock = 'host_read_ns'
    if len(reference) > 2:
        for key, drift in (('device_rgb_ns', 0.02), ('sdk_rgb_ns', 0.008)):
            stamps = [row.get(key) for row in reference]
            if any((stamp is None or stamp <= 0 for stamp in stamps)):
                continue
            deltas = np.diff(np.asarray(stamps, dtype=np.int64))
            if deltas.min() > 0 and abs((stamps[-1] - stamps[0]) / 1000000000.0 - host_elapsed) <= max(0.15, drift * host_elapsed):
                clock = key
                break
    origin = rows[0][clock]
    offset = max(0.0, (rows[0]['host_read_ns'] - record_start) / 1000000000.0) if record_start is not None else 0.0
    if stable and clock != 'host_read_ns':
        previous = rows[0]
        previous['time_s'] = offset
        fallback = False
        for row in rows[1:]:
            host_step = (row['host_read_ns'] - previous['host_read_ns']) / 1000000000.0
            first, last = (previous.get(clock), row.get(clock))
            device_step = (last - first) / 1000000000.0 if first and last else 0.0
            if device_step > 0 and abs(device_step - host_step) <= max(0.15, 0.2 * abs(host_step)):
                step = device_step
            else:
                step = host_step
                fallback = True
            row['time_s'] = previous['time_s'] + step
            previous = row
        return f'{clock}_with_host_fallback' if fallback else clock
    for row in rows:
        row['time_s'] = (row[clock] - origin) / 1000000000.0 + offset
    return clock

def analyze_capture(rows, target=0, record_start=None, *, progress_only=False, keep_times=False, selection_count=None):
    if progress_only:
        keys = ('host_read_ns', 'device_rgb_ns', 'sdk_rgb_ns', 'yaw_deg')
        rows = [{key: row.get(key) for key in keys} for row in rows]
    else:
        rows = [dict(row) for row in rows]
    clock = None if keep_times else assign_times(rows, record_start, stable=True)
    selection = rows[:selection_count] if selection_count is not None else rows
    skip_startup = 0 if keep_times else 3
    all_cycles = qualified_cycles(selection, skip_startup=skip_startup)
    complete = bool(target and len(all_cycles) >= target)
    if progress_only:
        return (len(all_cycles), complete, len(rows))
    cycles = all_cycles[:target] if complete else all_cycles
    extrema = sorted({peak for cycle in cycles for peak in cycle})
    cycles_seconds = [last[0] - first[0] for first, _, last in cycles]
    equilibrium = equilibrium_angle(selection)
    crossings = zero_crossings(rows, extrema, cycles=cycles, equilibrium=equilibrium)
    result = dict(rows=rows, extrema=extrema, zero_crossings_s=crossings, equilibrium_deg=equilibrium, cycle_intervals_s=cycles_seconds, cycle_segments_s=[[first[0], last[0]] for first, _, last in cycles], period_s=float(np.median(cycles_seconds)) if cycles_seconds else None, target_cycles=target, auto_complete=complete, sampling=timing_summary(rows), continuity_rule=1, startup_peaks_skipped=skip_startup)
    if clock is not None:
        result['clock'] = clock
    return result

def save_session(path, document):
    path = Path(path)
    rows = document['rows']
    diagnostics = ('sdk_rgb_ns', 'rgb_frame_index', 'read_wait_ms', 'prepare_ms', 'ready_queue_ms', 'detect_ms', 'pose_ms', 'dropped_frames', 'plane_yaw_deg', 'pose_yaw_deg', 'yaw_method')
    keys = ('time_s', 'host_read_ns', 'device_rgb_ns', 'yaw_deg', 'pose', 'processing_ms', 'queue_ms', *diagnostics, 'direct_marker_ids', 'image_tracked_ids', 'reason')
    replay = dict(document, version=2, rows=[{key: row[key] for key in keys if key in row} for row in rows])
    path.write_text(json.dumps(replay, ensure_ascii=False, allow_nan=False, separators=(',', ':')), encoding='utf-8')
    with path.with_suffix('.csv').open('w', newline='', encoding='utf-8-sig') as stream:
        writer = csv.writer(stream)
        writer.writerow(['time_s', 'host_read_ns', 'device_rgb_ns', 'yaw_deg', 'x_mm', 'y_mm', 'z_mm', 'reprojection_px', 'processing_ms', 'queue_ms', 'direct_marker_ids', 'image_tracked_ids', 'reason', *diagnostics])
        for row in rows:
            pose = row['pose']
            center = [d * 1000 for d in pose['center_m']] if pose else [None] * 3
            writer.writerow([row['time_s'], row['host_read_ns'], row['device_rgb_ns'], row['yaw_deg'], *center, pose['reprojection_px'] if pose else None, row['processing_ms'], row.get('queue_ms'), ' '.join(map(str, row.get('direct_marker_ids', ()))), ' '.join(map(str, row.get('image_tracked_ids', ()))), row['reason'], *(row.get(field) for field in diagnostics)])
