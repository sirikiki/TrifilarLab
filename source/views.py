from trifilar_i18n import tr, fmt
from bisect import bisect_left, bisect_right
from math import ceil, floor, log10
from time import perf_counter
import numpy as np
from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QTransform
from PySide6.QtWidgets import QWidget
from measurement import sample_breaks

class Trace(QWidget):

    def __init__(self):
        super().__init__()
        self.rows, self.extrema = ([], [])
        self.crossings = []
        self.equilibrium = 0.0
        self.cursor = None
        self.live = False
        self.live_origin = None
        self.background = None
        self.setMinimumHeight(156)
        self.refresh_series()

    def refresh_series(self):
        self.times = [row['time_s'] for row in self.rows]
        self.angles = [row['yaw_deg'] for row in self.rows]
        self.breaks = sample_breaks(self.times, [a is not None for a in self.angles])
        self.live_path = QPainterPath()
        if self.live:
            previous = False
            for stamp, value, broken in zip(self.times, self.angles, self.breaks):
                if value is not None:
                    (self.live_path.lineTo if previous and (not broken) else self.live_path.moveTo)(stamp, value)
                previous = value is not None
        values = [a for a in self.angles if a is not None]
        if values:
            self.center = self.equilibrium if self.extrema else float(np.mean(np.percentile(values, [12, 88])))
            self.half_range = max(1.1 * abs(max(values) - self.center), 1.1 * abs(min(values) - self.center), 0.1)
        else:
            self.center, self.half_range = (0.0, 1.0)
        self.background = None
        self.update()

    def time_window(self):
        end = self.times[-1] if self.times else 0.0
        if self.cursor is not None:
            length = min(10.0, max(1.0, end))
            start = max(0.0, min(end - length, self.cursor - length / 2))
            return (start, start + length, self.cursor)
        if self.live and self.times:
            pointer = min(end + 0.14, max(end, perf_counter() - self.live_origin)) if self.live_origin else end
            return (max(0.0, pointer - 14.0), max(14.0, pointer), end)
        return (0.0, max(1.0, end) if self.times else 10.0, end)

    def paintEvent(self, event):
        painter = QPainter(self)
        if self.cursor is not None or self.live:
            self.draw_series(painter)
            return
        ratio = self.devicePixelRatioF()
        pixels = QSize(ceil(self.width() * ratio), ceil(self.height() * ratio))
        if self.background is None or self.background.size() != pixels or self.background.devicePixelRatio() != ratio:
            self.background = QPixmap(pixels)
            self.background.setDevicePixelRatio(ratio)
            background = QPainter(self.background)
            self.draw_series(background)
            background.end()
        painter.drawPixmap(0, 0, self.background)

    def draw_series(self, painter):
        painter.setFont(self.font())
        painter.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        painter.fillRect(self.rect(), QColor('#f3f7fc'))
        painter.setPen(QColor('#30465f'))
        painter.drawText(12, 20, tr('扭转角（°）'))
        top, bottom = (33, self.height() - 27)
        middle = (top + bottom) / 2
        left, right = (62, self.width() - 18)
        start, end, revealed = self.time_window()

        def point(ti, ai):
            return QPointF(left + (ti - start) / (end - start) * (right - left), middle - (ai - self.center) / self.half_range * (bottom - top) / 2)
        painter.setPen(QColor('#b6c8d9'))
        for y in (top, middle, bottom):
            painter.drawLine(QPointF(left, y), QPointF(right, y))
        painter.drawLine(QPointF(left, top), QPointF(left, bottom))
        values = ((top, self.center + self.half_range), (middle, self.center), (bottom, self.center - self.half_range))
        if not self.times:
            values = ((middle, 0.0),)
        painter.setPen(QColor('#30465f'))
        for y, value in values:
            label = '0' if abs(value) < 0.0005 else f'{value:.2f}'
            painter.drawText(9, int(y + 4), label)
        if self.times and abs(self.center) <= self.half_range and (abs(self.center) > 0.001):
            zero = point(start, 0).y()
            painter.setPen(QPen(QColor('#8799aa'), 1, Qt.DashLine))
            painter.drawLine(QPointF(left, zero), QPointF(right, zero))
        scale = 10 ** floor(log10((end - start) / 6))
        step = next((value * scale for value in (1, 2, 5, 10) if value * scale >= (end - start) / 6))
        for stamp in np.arange(ceil(start / step) * step, end + step * 0.0001, step):
            x = point(stamp, self.center).x()
            painter.setPen(QColor('#b6c8d9'))
            painter.drawLine(QPointF(x, bottom), QPointF(x, bottom + 4))
            painter.setPen(QColor('#30465f'))
            label = f'{stamp:g} s'
            painter.drawText(QPointF(x - painter.fontMetrics().horizontalAdvance(label) / 2, bottom + 19), label)
        painter.save()
        painter.setClipRect(left - 5, top - 5, right - left + 10, bottom - top + 10)
        first = max(0, bisect_left(self.times, start) - 1)
        final = bisect_right(self.times, min(end, revealed))
        painter.setPen(QPen(QColor('#1e649c'), 1.8))
        if self.live:
            transform = QTransform()
            transform.translate(left, middle)
            transform.scale((right - left) / (end - start), -(bottom - top) / (2 * self.half_range))
            transform.translate(-start, -self.center)
            path = transform.map(self.live_path)
        else:
            path = QPainterPath()
            previous = False
            for i in range(first, final):
                value = self.angles[i]
                if value is not None:
                    coordinate = point(self.times[i], value)
                    (path.lineTo if previous and (not self.breaks[i]) else path.moveTo)(coordinate)
                previous = value is not None
        painter.drawPath(path)
        painter.setPen(Qt.NoPen)
        if self.cursor is not None and final > first and (self.angles[final - 1] is not None):
            painter.setBrush(QColor('#1e649c'))
            painter.drawEllipse(point(self.times[final - 1], self.angles[final - 1]), 3.0, 3.0)
        for t, angle, sign in self.extrema:
            if start <= t <= revealed:
                painter.setBrush(QColor('#ba481e' if sign > 0 else '#087a61'))
                painter.drawEllipse(point(t, angle), 4.0, 4.0)
        painter.setPen(QPen(QColor('#815594'), 1.5))
        for stamp in self.crossings:
            if start <= stamp <= revealed:
                pos = point(stamp, self.equilibrium)
                painter.drawLine(pos + QPointF(0, -5), pos + QPointF(0, 5))
        painter.restore()

class DiskView(QWidget):

    def __init__(self):
        super().__init__()
        self.layout = None
        self.pose = None
        self.track = None
        self.trail_through = float('inf')
        self.center_only = False
        self.center_span = 0.012
        self.held = False
        self.azimuth, self.elevation = (-38.0, 28.0)
        self.drag_at = None
        self.trail_key = None
        t = np.linspace(0, 2 * np.pi, 72)
        self.unit_rim = np.column_stack((np.cos(t), np.sin(t), np.zeros_like(t)))
        self.set_camera(None, None, None)
        self.setMinimumSize(330, 240)

    def set_track(self, track):
        self.track = track
        self.trail_through = float('inf')
        self.trail_key = None
        self.update()

    def set_center_view(self, enabled):
        self.center_only = enabled
        self.drag_at = None
        self.setCursor(Qt.OpenHandCursor if enabled else Qt.ArrowCursor)
        self.update()

    def mousePressEvent(self, event):
        if self.center_only and event.button() == Qt.LeftButton:
            self.drag_at = event.position()
            self.setCursor(Qt.ClosedHandCursor)
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.drag_at is None:
            super().mouseMoveEvent(event)
            return
        delta = event.position() - self.drag_at
        self.azimuth = (self.azimuth - 0.45 * delta.x()) % 360
        self.elevation = min(83.0, max(9.0, self.elevation + 0.42 * delta.y()))
        self.drag_at = event.position()
        self.update()
        event.accept()

    def mouseReleaseEvent(self, event):
        if self.drag_at is not None and event.button() == Qt.LeftButton:
            self.drag_at = None
            self.setCursor(Qt.OpenHandCursor)
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def set_camera(self, projection, basis, origin):
        self.projection = np.asarray(projection) if projection is not None else np.column_stack((np.eye(3), np.zeros(3)))
        self.basis = np.asarray(basis) if basis is not None else np.eye(3)
        self.origin = np.asarray(origin) if origin is not None else np.array([0.0, 0.0, 0.65])

    def project(self, values):
        values = np.atleast_2d(values)
        xyz = values @ self.basis.T + self.origin
        hom = np.column_stack((xyz, np.ones(len(xyz)))) @ self.projection.T
        return hom[:, :2] / np.maximum(0.001, hom[:, 2, None])

    def center_projection(self, span, origin_px):
        azimuth, elevation = np.deg2rad((self.azimuth, self.elevation))
        horizontal = np.array([np.cos(azimuth), np.sin(azimuth), 0.0])
        up = np.array([-np.sin(azimuth) * np.sin(elevation), np.cos(azimuth) * np.sin(elevation), np.cos(elevation)])
        matrix = np.column_stack((horizontal, -up))
        scale = min(self.width() * 0.34, (self.height() - 48) * 0.39) / span

        def points(values):
            return [QPointF(x, y) for x, y in np.atleast_2d(values) @ matrix * scale + origin_px]
        return points

    def draw_space(self, painter, points, span):
        floor_z = -0.55
        extent, step = (12, 0.55)
        lines = []
        for n in range(-extent, extent + 1):
            coordinate, edge = (n * step, extent * step)
            lines.extend(([-edge, coordinate, floor_z], [edge, coordinate, floor_z], [coordinate, -edge, floor_z], [coordinate, edge, floor_z]))
        grid = points(np.array(lines) * span)
        painter.setPen(QPen(QColor('#c5d8e7'), 1, Qt.DashLine))
        for a, b in zip(grid[::2], grid[1::2]):
            painter.drawLine(a, b)
        axis = points(span * np.array([[0.0, 0.0, floor_z], [1.35, 0.0, floor_z], [0.0, 1.35, floor_z], [0.0, 0.0, 0.82]]))
        painter.setPen(QPen(QColor('#99b8cf'), 1.1, Qt.DashLine))
        for label, tip in zip('XYZ', axis[1:]):
            painter.drawLine(axis[0], tip)
            painter.drawText(tip + QPointF(4, -3), label)

    def draw_trail(self, painter, points, key):
        if self.track is None or not self.track.times:
            return
        end = bisect_right(self.track.times, self.trail_through)
        if key != self.trail_key or end < self.trail_size:
            self.trail_key = key
            self.trail_size = 0
            self.trail_solid = QPainterPath()
            self.trail_bridge = QPainterPath()
            self.trail_last = None
        if self.trail_size < end:
            start = self.trail_size
            for i, point in enumerate(points(self.track.points[start:end]), start):
                link = self.track.links[i]
                if link == 1 and self.trail_last is not None:
                    self.trail_solid.lineTo(point)
                else:
                    if link == 2 and self.trail_last is not None:
                        self.trail_bridge.moveTo(self.trail_last)
                        self.trail_bridge.lineTo(point)
                    self.trail_solid.moveTo(point)
                self.trail_last = point
            self.trail_size = end
        painter.setPen(QPen(QColor('#a45a10'), 2.0))
        painter.drawPath(self.trail_solid)
        painter.setPen(QPen(QColor('#c89151'), 1.65, Qt.DashLine))
        painter.drawPath(self.trail_bridge)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        gradient = QLinearGradient(0, 0, 0, self.height())
        gradient.setColorAt(0.0, QColor('#f4f8fb'))
        gradient.setColorAt(1.0, QColor('#e7f0f7'))
        painter.fillRect(self.rect(), gradient)
        painter.setPen(QColor('#30465f'))
        painter.drawText(12, 21, tr('盘心三维位置') if self.center_only else tr('三维盘面'))
        if self.layout is None:
            return
        rad = self.layout.diameter_mm / 2000
        disk = rad * self.unit_rim
        span = self.center_span if self.center_only else rad
        origin_px = np.array([self.width() / 2, self.height() / 2 + 7])
        if self.center_only:
            points = self.center_projection(span, origin_px)
            painter.save()
            painter.setClipRect(0, 28, self.width(), self.height() - 51)
            self.draw_space(painter, points, span)
            key = (self.width(), self.height(), span, self.azimuth, self.elevation)
            self.draw_trail(painter, points, key)
            painter.restore()
        else:
            anchor = self.project([0, 0, 0])[0]
            extents = np.max(np.abs(self.project(disk) - anchor), axis=0)
            scale = min(self.width() * 0.41 / max(0.001, extents[0]), (self.height() - 45) * 0.42 / max(0.001, extents[1]))

            def points(values):
                return [QPointF(x, y) for x, y in (self.project(values) - anchor) * scale + origin_px]
        if self.pose is None:
            return
        centre = np.asarray(self.pose['center_m'])
        x, y, z = centre * 1000
        painter.setPen(QColor('#30465f'))
        painter.drawText(12, self.height() - 12, f'X {x:+.2f}   Y {y:+.2f}   Z {z:+.2f} mm')
        if not self.center_only:
            rotation = np.asarray(self.pose['rotation'])
            painter.setPen(QPen(QColor('#2368aa'), 2))
            painter.setBrush(QColor(59, 128, 193, 48))
            painter.drawPolygon(QPolygonF(points(disk @ rotation.T + centre)))
            painter.setBrush(QColor('#2368aa'))
            for marker_id, marker in enumerate(points(self.layout.corners.mean(axis=1) @ rotation.T + centre)):
                painter.drawEllipse(marker, 4, 4)
                painter.drawText(marker + QPointF(7, -3), str(marker_id))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor('#c76519'))
        painter.drawEllipse(points(centre)[0], 4, 4)
