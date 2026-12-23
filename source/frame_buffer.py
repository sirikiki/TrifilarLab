"""Keep camera acquisition independent of occasional expensive processing frames."""
from trifilar_i18n import tr, fmt
from collections import deque
from threading import Condition, Thread
from time import perf_counter_ns

class CameraBuffer:

    def __init__(self, factory, capacity=20, max_age_s=None, *, profile=False):
        self.factory = factory
        self.frames = deque(maxlen=capacity)
        self.max_age_ns = None if max_age_s is None else int(max_age_s * 1000000000.0)
        self.profile = profile
        self.stream_mode = None
        self.received_frame = False
        self.dropped = 0
        self.changed = Condition()
        self.stopping = False
        self.paused = False
        self.discard = 0
        self.finished = False
        self.error = None
        self.thread = Thread(target=self.capture, name='Camera input', daemon=True)
        self.thread.start()

    def capture(self):
        camera = None
        try:
            camera = self.factory()
            while True:
                with self.changed:
                    self.changed.wait_for(lambda: not self.paused or self.stopping)
                    if self.stopping:
                        break
                started = perf_counter_ns()
                frame = camera.read()
                self.stream_mode = getattr(camera, 'stream_mode', None)
                if self.profile:
                    ready = perf_counter_ns()
                    frame = (*frame, started, ready)
                with self.changed:
                    if self.stopping:
                        break
                    if self.paused:
                        continue
                    if self.discard:
                        self.discard -= 1
                        continue
                    if len(self.frames) == self.frames.maxlen:
                        self.dropped += 1
                    self.frames.append(frame)
                    self.received_frame = True
                    self.changed.notify()
        except Exception as error:
            self.error = error
        finally:
            try:
                if camera is not None:
                    camera.close()
            finally:
                with self.changed:
                    self.finished = True
                    self.changed.notify_all()

    def read(self):
        with self.changed:
            self.changed.wait_for(lambda: self.frames or self.finished or self.stopping, timeout=3.5 if self.received_frame else 8.0)
            if self.stopping:
                raise RuntimeError(tr('相机已关闭'))
            if self.frames:
                if self.max_age_ns is not None:
                    latest = perf_counter_ns() - self.max_age_ns
                    while len(self.frames) > 1 and self.frames[0][2] < latest:
                        self.frames.popleft()
                        self.dropped += 1
                frame = self.frames.popleft()
                return (*frame, self.dropped) if self.profile else frame
            if self.error is not None:
                raise self.error
            raise RuntimeError(tr('相机未返回新帧'))

    def set_paused(self, paused):
        with self.changed:
            self.paused = paused
            self.frames.clear()
            self.discard = 3
            self.changed.notify_all()

    def clear(self):
        with self.changed:
            self.frames.clear()
            self.dropped = 0

    def request_stop(self):
        with self.changed:
            self.stopping = True
            self.frames.clear()
            self.changed.notify_all()

    def close(self):
        self.request_stop()
        self.thread.join()
