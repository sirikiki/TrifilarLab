from trifilar_i18n import tr, fmt
import json
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import time
import cv2
import numpy as np
from PySide6.QtCore import QSignalBlocker, QStandardPaths, QTimer, Qt, QTranslator, QLocale, QLibraryInfo, QSize, QPoint
from PySide6.QtGui import QFont, QIcon, QImage, QPixmap, QColor, QPainter, QPolygon
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QMessageBox, QHBoxLayout, QGridLayout, QGroupBox, QLabel, QLineEdit, QMainWindow, QPushButton, QSlider, QSpinBox, QVBoxLayout, QWidget
from cameras import settings_snapshot, save_settings, directshow_devices, sdk_devices, import_sdk, import_calibration
from trifilar_i18n import tr, language, set_language, local_path
from inertia_dialog import InertiaDialog
from measurement import Layout, in_reference, load_layout
from session import Capture, analyze_capture, assign_times, save_session
from stability import CenterTrack, PoseGate, fixed_preview_bounds, recorded_pose, replay_poses
from views import DiskView, Trace

class Window(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle(tr('三线摆测量'))
        icon_path = Path(getattr(sys, '_MEIPASS', Path(__file__).parent)) / 'app_icon.ico'
        self.setWindowIcon(QIcon(str(icon_path)))
        self.resize(1220, 820)
        self.config = settings_snapshot()
        self.capture = None
        self.document = None
        self.last_packet = None
        self.recording = False
        self.preview_paused = False
        self.inertia_dialog = None
        self.analysis_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix='Cycle analysis')
        self.analysis_task = None
        self.pending_result = None
        self.analysis_after = 0.0
        self.plot_after = 0.0
        self.disk_reference = None
        self.replay_start = None
        self.preview_crops = {}
        self.preview_tags = {}
        self.saved_center_layout = None
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(18, 15, 18, 15)
        root.setSpacing(10)
        self.settings_dialog = QDialog(self)
        self.settings_dialog.setWindowTitle(tr('设置'))
        self.settings_dialog.resize(1040, 290)
        settings_root = QVBoxLayout(self.settings_dialog)
        settings_root.setSpacing(12)
        camera_group = QGroupBox(tr('相机设置'))
        camera_grid = QGridLayout(camera_group)
        camera_grid.setHorizontalSpacing(14)
        camera_grid.setVerticalSpacing(9)
        experiment_group = QGroupBox(tr('实验设置'))
        experiment_grid = QGridLayout(experiment_group)
        experiment_grid.setHorizontalSpacing(14)
        experiment_grid.setVerticalSpacing(9)
        for grid in (camera_grid, experiment_grid):
            grid.setColumnStretch(1, 1)
            grid.setColumnStretch(3, 1)
        settings_root.addWidget(camera_group)
        settings_root.addWidget(experiment_group)
        self.source = QComboBox()
        self.source.setMinimumContentsLength(27)
        self.scan_button = QPushButton(tr('扫描相机'))
        self.scan_button.clicked.connect(self.scan_cameras)
        camera_row = QWidget()
        camera_row_layout = QHBoxLayout(camera_row)
        camera_row_layout.setContentsMargins(0,0,0,0)
        camera_row_layout.addWidget(self.source,1)
        camera_row_layout.addWidget(self.scan_button)
        self.devices = []
        self.target = QSpinBox()
        self.target.setRange(0, 999)
        self.target.setSpecialValueText(tr('手动结束'))
        self.target.setValue(30)
        self.target.setToolTip(tr('达到设定的有效完整周期数后自动结束。设为 0 时手动结束'))
        self.exposure = QComboBox()
        self.exposure.addItems([tr('自动曝光'), tr('沿用相机设置'), tr('手动曝光')])
        self.exposure_value = QDoubleSpinBox()
        self.exposure_value.setRange(-100, 1000000)
        self.exposure_value.setDecimals(0)
        self.exposure_value.setValue(self.config.get('exposure_value',312))
        self.exposure.setCurrentIndex({'auto':0,'device':1,'manual':2}.get(self.config.get('exposure_mode'),0))
        self.exposure_value.setToolTip(tr('曝光值使用设备驱动的单位'))
        self.diameter, self.tag = [QDoubleSpinBox() for _ in range(2)]
        for widget, default in zip((self.diameter, self.tag), (200, 26)):
            widget.setRange(3, 1000)
            widget.setDecimals(2)
            widget.setSuffix(' mm')
            widget.setValue(default)
        camera_grid.addWidget(QLabel(tr('相机')), 0, 0)
        camera_grid.addWidget(camera_row, 0, 1)
        camera_options = QWidget()
        option_row = QHBoxLayout(camera_options)
        option_row.setContentsMargins(0, 0, 0, 0)
        option_row.addWidget(self.exposure, 1)
        option_row.addWidget(self.exposure_value)
        camera_grid.addWidget(QLabel(tr('曝光')), 0, 2)
        camera_grid.addWidget(camera_options, 0, 3)
        self.language_box = QComboBox()
        self.language_box.addItem('English', 'en')
        self.language_box.addItem(tr('简体中文'), 'zh')
        self.language_box.setCurrentIndex(0 if language() == 'en' else 1)
        self.calibration_button = QPushButton(tr('导入相机标定文件'))
        self.calibration_button.clicked.connect(self.choose_calibration)
        self.sdk_button = QPushButton(tr('导入相机 SDK'))
        self.sdk_button.clicked.connect(self.choose_sdk)
        camera_grid.addWidget(self.calibration_button, 1, 0, 1, 2)
        camera_grid.addWidget(self.sdk_button, 1, 2, 1, 2)
        self.camera_details = QLabel()
        self.camera_details.setWordWrap(True)
        camera_grid.addWidget(self.camera_details, 2, 0, 1, 4)
        for row, col, label, widget in (
            (0, 0, tr('圆盘直径'), self.diameter),
            (0, 2, tr('标记黑框边长'), self.tag),
            (1, 0, tr('目标有效周期'), self.target),
            (1, 2, tr('语言'), self.language_box),
        ):
            experiment_grid.addWidget(QLabel(label), row, col)
            experiment_grid.addWidget(widget, row, col+1)
        settings_done = QPushButton(tr('完成'))
        settings_done.clicked.connect(self.apply_settings)
        settings_root.addWidget(settings_done, alignment=Qt.AlignRight)
        controls = QGridLayout()
        root.addLayout(controls)
        self.buttons = {}
        for key, label, handler in (('preview', tr('打开画面'), self.start_preview), ('close', tr('关闭相机'), self.close_camera), ('learn', tr('学习贴法'), self.learn), ('zero', tr('设为零位'), self.zero), ('record', tr('开始记录'), self.record), ('finish', tr('结束并测周期'), lambda: self.finish()), ('save', tr('保存实验'), self.save), ('load', tr('打开实验'), self.load), ('inertia', tr('惯量计算'), self.show_inertia), ('settings', tr('设置'), self.show_settings)):
            button = QPushButton(label)
            button.clicked.connect(handler)
            index = len(self.buttons)
            controls.addWidget(button, index // 6, index % 6)
            self.buttons[key] = button
            if key == 'inertia':
                button.setStyleSheet('QPushButton {background:#2675be;color:white;border:1px solid #1c61a2;border-radius:3px;padding:6px 9px;} QPushButton:hover {background:#1e69b1;} QPushButton:pressed {background:#195a98;} QPushButton:disabled {background:#e5eaf0;color:#a1a9b3;border-color:#c8d0d8;}')
        self.zoom = QPushButton(tr('放大预览'))
        self.zoom.setCheckable(True)
        self.zoom.setToolTip(tr('只放大界面中的圆盘区域'))
        self.zoom.toggled.connect(lambda checked: self.preview_crops.clear())
        controls.addWidget(self.zoom, 1, 4, 1, 2)
        self.status = QLabel()
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        visual = QHBoxLayout()
        root.addLayout(visual, 3)
        self.video = QLabel(tr('相机输入'))
        self.video.setAlignment(Qt.AlignCenter)
        self.video.setMinimumSize(370, 228)
        self.video.setStyleSheet('background:#172636;color:white;border-radius:5px;')
        self.disk = DiskView()
        visual.addWidget(self.video, 5)
        visual.addWidget(self.disk, 4)
        self.trace = Trace()
        root.addWidget(self.trace, 2)
        playback = QHBoxLayout()
        root.addLayout(playback)
        self.view_mode = QComboBox()
        self.view_mode.addItems([tr('三维盘面'), tr('盘心三维位置')])
        self.view_mode.currentIndexChanged.connect(self.change_view)
        playback.addWidget(self.view_mode)
        self.play = QPushButton()
        self.play.setFixedWidth(60)
        self.play.setMinimumHeight(32)
        self.play.setIconSize(QSize(18, 18))
        self.set_play_button(False)
        self.play.clicked.connect(self.start_replay)
        playback.addWidget(self.play)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.valueChanged.connect(self.seek)
        playback.addWidget(self.slider, 1)
        self.result = QLabel('')
        self.result.setWordWrap(True)
        self.result.setStyleSheet('font-weight:600;color:#174e7e;')
        outcome = QHBoxLayout()
        outcome.addWidget(self.result, 1)
        root.addLayout(outcome)
        self.timer = QTimer(self, interval=25, timerType=Qt.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.source.currentIndexChanged.connect(self.camera_changed)
        self.exposure.currentIndexChanged.connect(self.update_controls)
        self.scan_cameras()
        self.update_controls()

    def set_play_button(self, playing):
        icon = QIcon()
        for mode, color in ((QIcon.Normal, '#ffffff'), (QIcon.Disabled, '#aab2bc')):
            pixmap = QPixmap(36, 36)
            pixmap.setDevicePixelRatio(2.0)
            pixmap.fill(Qt.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(color))
            if playing:
                painter.drawRoundedRect(5, 3, 3, 12, 0.5, 0.5)
                painter.drawRoundedRect(10, 3, 3, 12, 0.5, 0.5)
            else:
                painter.drawPolygon(QPolygon([QPoint(5, 3), QPoint(14, 9), QPoint(5, 15)]))
            painter.end()
            icon.addPixmap(pixmap, mode)
        self.play.setIcon(icon)
        self.play.setToolTip(tr('暂停回放') if playing else tr('播放回放'))
        self.play.setAccessibleName(self.play.toolTip())
        self.play.setStyleSheet('QPushButton {background:' + ('#bc3939' if playing else '#25854f') + ';border-radius:5px;padding:3px;} QPushButton:disabled {background:#e3e7ec;}')

    def show_settings(self):
        if self.capture is None:
            self.scan_cameras()
        self.settings_dialog.show()

    def selected_device(self):
        index = self.source.currentIndex()-1
        return self.devices[index] if 0 <= index < len(self.devices) else None

    def scan_cameras(self, select_sdk=False):
        if self.capture is not None:
            return
        key = self.config.get('device_key','')
        try:
            devices = directshow_devices()
        except Exception:
            devices = []
        try:
            sdk = sdk_devices()
            devices += sdk
        except Exception as error:
            sdk = []
            self.status.setText(str(error))
        self.devices = devices
        if select_sdk and len(sdk)==1:
            key = sdk[0]['key']
        with QSignalBlocker(self.source):
            self.source.clear()
            self.source.addItem(tr('请选择相机') if devices else tr('未检测到相机'), '')
            for item in devices:
                self.source.addItem(item['name'],item['key'])
            self.source.setCurrentIndex(max(0,self.source.findData(key)))
        self.camera_changed()

    def camera_changed(self):
        device = self.selected_device()
        key = device['key'] if device else ''
        if device and key != self.config.get('device_key'):
            self.config.update(device_key=key, calibration='', camera_source='', rgbd_serial='')
        if device and device['mode']=='orbbec':
            self.config.update(camera_source='orbbec',rgbd_serial=device['serial'])
            self.camera_details.setText(tr('已连接 SDK 相机，可读取设备出厂标定参数'))
        elif device:
            self.config['camera_index'] = device['index']
            self.camera_details.setText(tr('标定文件已导入') if self.config.get('calibration') and Path(self.config['calibration']).is_file() else tr('请导入与相机和分辨率匹配的标定文件'))
        else:
            self.camera_details.setText(tr('连接相机后扫描；专用 SDK 相机请先导入受支持的 SDK'))
        self.update_controls()

    def choose_sdk(self):
        path, _ = QFileDialog.getOpenFileName(self, tr('导入相机 SDK'), '', 'Orbbec SDK v1 (OrbbecSDK.dll)', options=QFileDialog.DontUseNativeDialog)
        if path:
            try:
                import_sdk(path)
                self.scan_cameras(select_sdk=True)
                if not self.selected_device() or self.selected_device()['mode'] != 'orbbec':
                    self.camera_details.setText(tr('已导入 SDK。请选择检测到的 SDK 相机'))
            except Exception as error:
                QMessageBox.warning(self.settings_dialog,tr('设置'),str(error))

    def choose_calibration(self):
        path, _ = QFileDialog.getOpenFileName(self, tr('导入相机标定文件'), '', 'Calibration (*.npz *.json)', options=QFileDialog.DontUseNativeDialog)
        if path:
            try:
                saved, mode = import_calibration(path,self.selected_device())
                self.config.update(calibration=saved,camera_source=mode)
                self.camera_details.setText(tr('标定文件已导入'))
            except Exception as error:
                QMessageBox.warning(self.settings_dialog,tr('标定文件无效'),str(error))

    def apply_settings(self):
        selected = self.language_box.currentData()
        self.config.update(exposure_mode=('auto','device','manual')[self.exposure.currentIndex()], exposure_value=self.exposure_value.value())
        try:
            save_settings(self.config)
        except OSError as error:
            QMessageBox.warning(self.settings_dialog,tr('设置'),str(error))
            return
        if selected == language():
            self.settings_dialog.accept()
            return
        if self.capture is not None or self.recording or self.pending_result is not None:
            QMessageBox.information(self.settings_dialog, tr('语言'), tr('切换语言前请关闭相机并等待计算结束。'))
            return
        if self.document is not None and QMessageBox.question(self.settings_dialog, tr('语言'), tr('切换语言将重新打开界面。请先保存当前实验。继续吗？')) != QMessageBox.Yes:
            return
        if self.inertia_dialog is not None:
            self.inertia_dialog.calculate()
        try:
            set_language(selected)
        except OSError as error:
            QMessageBox.warning(self.settings_dialog, tr('设置'), str(error))
            return
        self.settings_dialog.accept()
        self.restart_settings = (dict(self.config), self.source.currentData(), self.target.value(), self.diameter.value(), self.tag.value(), self.exposure.currentIndex(), self.exposure_value.value())
        QApplication.instance().exit(77)
        self.close()

    def layout_values(self):
        layout = Layout(self.diameter.value(), self.diameter.value() * 0.34, self.tag.value())
        layout.check()
        return layout

    def update_controls(self):
        running = self.capture is not None
        available = self.document is not None
        idle = not self.recording and self.pending_result is None
        live = running and idle and (not self.preview_paused)
        enabled = {'preview': idle and (not running or self.preview_paused), 'close': running and idle, 'learn': live and self.capture.tag_size is not None, 'zero': live, 'record': live, 'finish': self.recording, 'save': available and (not self.recording), 'load': idle, 'inertia': idle, 'settings': idle}
        self.buttons['preview'].setText(tr('恢复画面') if self.preview_paused else tr('打开画面'))
        for name, button in self.buttons.items():
            button.setEnabled(enabled[name])
        self.slider.setEnabled(available and idle)
        self.play.setEnabled(available and idle)
        for widget in (self.source, self.diameter, self.tag):
            widget.setEnabled(not running)
        self.target.setEnabled(idle)
        self.scan_button.setEnabled(not running)
        self.sdk_button.setEnabled(not running)
        device = self.selected_device()
        self.calibration_button.setEnabled(not running and device is not None and device['mode']=='uvc')
        self.exposure.setEnabled(not running and device is not None)
        self.exposure_value.setEnabled(not running and device is not None and self.exposure.currentIndex()==2)

    def start_preview(self):
        self.replay_start = None
        self.set_play_button(False)
        if self.capture is not None and self.preview_paused:
            self.capture.preview_paused.clear()
            self.preview_paused = False
            self.preview_tags.clear()
            self.disk.set_track(CenterTrack())
            self.disk.layout = self.capture.layout
            self.disk_reference = None
            self.video.show()
            self.status.setText(tr('正在恢复相机画面…'))
            self.update_controls()
            return
        try:
            device = self.selected_device()
            if not device:
                raise ValueError(tr('请先在设置中选择相机'))
            source = self.config.get('camera_source','')
            learn = True
            layout, recenter = self.read_saved_layout()
            config = dict(self.config)
            config.update(exposure_mode=('auto','device','manual')[self.exposure.currentIndex()],exposure_value=self.exposure_value.value())
            calibration = config.get('calibration','')
            if source == 'orbbec':
                config['rgb_exposure_mode'] = config['exposure_mode']
                if config['rgb_exposure_mode'] == 'manual':
                    config.update(rgb_exposure=int(config['exposure_value']), rgb_gain=-1)
            elif source in ('mono','stereo') and Path(calibration).is_file():
                if source == 'stereo':
                    config['camera_source'] = 'packed_uvc'
                    from stereo_reconstruction import StereoGeometry
                    geometry = StereoGeometry(calibration)
                    w,h = map(int,geometry.parameters['image_size'])
                    config.update(camera_width=2*w,camera_height=h,camera_layout='sbs')
            else:
                raise ValueError(tr('请导入与相机和分辨率匹配的标定文件'))
            self.capture = Capture(source, config, calibration, layout, True, tag_size=self.tag.value() if learn else None, automatic_center=recenter)
            self.capture.failed.connect(self.failed)
            self.capture.finished.connect(self.camera_exited)
            self.last_packet = None
            self.disk_reference = None
            self.saved_center_layout = None
            self.preview_crops.clear()
            self.preview_tags.clear()
            self.video.show()
            self.disk.layout = None if recenter else layout
            self.status.setText(tr('正在准备画面…'))
            self.capture.start()
            self.update_controls()
        except (RuntimeError, OSError, ValueError) as error:
            self.status.setText(str(error))

    def close_camera(self):
        if self.capture:
            self.capture.request_stop()
            self.video.setText(tr('相机输入'))
            self.status.setText(tr('正在关闭相机…'))

    def camera_exited(self):
        capture = self.capture
        if self.recording and capture is not None:
            self.finish()
        self.capture = None
        self.preview_paused = False
        self.video.setText(tr('相机输入'))
        if self.status.text() == tr('正在关闭相机…'):
            self.status.clear()
        if capture:
            capture.deleteLater()
        self.update_controls()

    def failed(self, error):
        self.status.setText(error)

    @staticmethod
    def saved_layout_path():
        return local_path('disk_layout.json')

    def read_saved_layout(self):
        path = self.saved_layout_path()
        try:
            saved = json.loads(path.read_text(encoding='utf-8'))
            if saved['diameter_mm'] == self.diameter.value() and saved['tag_mm'] == self.tag.value() and (saved['surface'] == 0):
                return (load_layout(saved['layout']), saved.get('center_method') != 'hole')
        except (OSError, ValueError, TypeError, KeyError):
            pass
        return (None, False)

    def learn(self):
        self.document = None
        self.replay_start = None
        self.disk.pose = None
        self.disk.set_track(CenterTrack())
        self.trace.rows = []
        self.trace.extrema = []
        self.trace.crossings = []
        self.trace.cursor = None
        self.capture.start_learning(self.diameter.value())
        self.result.clear()
        self.trace.refresh_series()
        self.update_controls()

    def save_automatic_center(self, layout):
        self.disk.layout = layout
        self.saved_center_layout = layout
        self.result.setText(tr('已从圆孔定位盘心'))
        try:
            target = self.saved_layout_path()
            target.parent.mkdir(parents=True, exist_ok=True)
            state = dict(layout=vars(layout), diameter_mm=self.diameter.value(), tag_mm=self.tag.value(), surface=0, center_method='hole')
            temp = target.with_suffix('.tmp')
            temp.write_text(json.dumps(state), encoding='utf-8')
            temp.replace(target)
        except OSError as error:
            self.result.setText(str(error))

    def zero(self):
        try:
            self.capture.zero()
            self.result.setText(tr('已设零位'))
        except ValueError as error:
            self.result.setText(str(error))

    def record(self):
        try:
            self.capture.begin()
        except ValueError as error:
            self.result.setText(str(error))
            return
        self.document = None
        self.replay_start = None
        self.set_play_button(False)
        self.replay_display, self.replay_times = ([], [])
        self.replay_track = CenterTrack()
        self.recording = True
        self.progress_count = self.progress_available = 0
        self.progress_finish = None
        self.progress_next = 0.0
        self.last_ui_tick = time.perf_counter()
        self.ui_stalls = []
        if self.analysis_task is not None:
            self.analysis_task.cancel()
        self.analysis_task = None
        self.analysis_after = time.monotonic() + 0.25
        self.plot_after = 0.0
        self.video_after = 0.0
        self.disk.center_span = 0.012
        self.live_track = CenterTrack()
        self.live_track_count = 0
        self.disk.set_track(self.live_track)
        self.disk.pose = None
        self.preview_tags.clear()
        self.last_packet = None
        self.trace.extrema = []
        self.trace.crossings = []
        self.trace.cursor = None
        self.trace.rows = []
        self.trace.live = True
        self.trace.live_origin = self.capture.recording_origin / 1000000000.0
        self.trace.refresh_series()
        with QSignalBlocker(self.slider):
            self.slider.setRange(0, 0)
            self.slider.setValue(0)
        goal = self.target.value()
        self.result.setText(fmt(tr('有效周期 0 / {1} · 达标后自动结束'), {'1': f'{goal}'}) if goal else tr('正在记录 · 可点击「结束并测周期」'))
        self.update_controls()

    def finish(self, selection_count=None):
        capture = self.capture
        rows = capture.finish()
        self.recording = False
        if self.analysis_task is not None:
            self.analysis_task.cancel()
        self.analysis_task = None
        if not rows:
            self.result.setText(tr('没有收到录制帧'))
            self.update_controls()
            return
        layout = capture.layout
        basis, origin = capture.reference
        document = dict(version=2, source=capture.mode, layout=vars(layout), zero_basis=basis.tolist(), zero_camera_m=origin.tolist(), upper_surface=capture.upper_surface, camera_projection=capture.camera_projection.tolist(), camera_input=capture.stream_mode, ui_stalls=self.ui_stalls)
        self.pause_preview()
        self.pending_result = self.analysis_worker.submit(self.finish_recording, document, rows, self.target.value(), capture.recording_origin, selection_count)
        self.result.setText(tr('正在计算有效周期…'))
        self.update_controls()

    @staticmethod
    def finish_recording(document, rows, target, origin, selection_count):
        document.update(analyze_capture(rows, target, origin, selection_count=selection_count))
        return (document, replay_poses(document['rows']))

    def pause_preview(self):
        if self.capture is not None and (not self.preview_paused):
            with self.capture.lock:
                self.capture.recent.clear()
            self.capture.preview_paused.set()
            self.preview_paused = True
            self.status.clear()
            self.update_controls()

    def show_inertia(self):
        if self.inertia_dialog is None:
            self.inertia_dialog = InertiaDialog(self)
        self.inertia_dialog.show()
        self.inertia_dialog.raise_()
        self.inertia_dialog.activateWindow()

    def show_period_result(self):
        document = self.document
        period = document['period_s']
        if period is None:
            text = tr('连续有效的完整来回不足，暂未给出周期')
        else:
            period_text = f'{period:.4f}'
            first, last = (document['extrema'][0][0], document['extrema'][-1][0])
            text = fmt(tr('周期 {1} s · 选用 {3}–{5} s'), {'1': f'{period_text}', '3': f'{first:.1f}', '5': f'{last:.1f}'})
        self.result.setText(text)

    def show_document(self, document, display):
        self.document = document
        self.pause_preview()
        self.video.show()
        if self.capture is None:
            self.status.clear()
        self.replay_start = None
        self.set_play_button(False)
        self.trace.rows = document['rows']
        self.trace.extrema = document['extrema']
        self.trace.crossings = document.get('zero_crossings_s', [])
        self.trace.equilibrium = document.get('equilibrium_deg', 0.0)
        self.trace.cursor = None
        self.trace.live = False
        self.trace.refresh_series()
        self.disk.layout = load_layout(document['layout'])
        self.disk.set_camera(document.get('camera_projection'), document.get('zero_basis'), document.get('zero_camera_m'))
        self.replay_display = display
        self.replay_times = [row['time_s'] for row in self.trace.rows]
        self.replay_track = CenterTrack()
        for i, (row, pose) in enumerate(zip(self.trace.rows, self.replay_display)):
            center = pose['center_m'] if row['pose'] is not None and pose is not None else None
            self.replay_track.append(self.replay_times[i], center)
        tail = self.replay_track.previous
        if tail is not None and tail[0] > self.replay_track.times[-1]:
            self.replay_track.add_point(*tail, 1)
        centers = [pose['center_m'] for pose in display if pose is not None]
        self.replay_span = max(0.0015, float(np.percentile(np.linalg.norm(centers, axis=1), 98)) * 1.3) if centers else 0.012
        self.disk.center_span = self.replay_span
        self.show_period_result()
        self.slider.blockSignals(True)
        self.slider.setRange(0, len(self.trace.rows) - 1)
        self.slider.setValue(0)
        self.slider.blockSignals(False)
        self.seek(0, overview=True)
        self.update_controls()

    def save(self):
        path, _ = QFileDialog.getSaveFileName(self, tr('保存记录和 CSV'), tr('三线摆实验.json'), tr('实验 (*.json)'), options=QFileDialog.DontUseNativeDialog)
        if path:
            try:
                save_session(path, self.document)
            except (ValueError, OSError) as error:
                self.status.setText(str(error))

    def load(self):
        path, _ = QFileDialog.getOpenFileName(self, tr('打开实验'), '', tr('实验 (*.json)'), options=QFileDialog.DontUseNativeDialog)
        if path:
            self.replay_start = None
            self.set_play_button(False)
            self.result.setText(tr('正在打开实验…'))
            self.pending_result = self.analysis_worker.submit(self.read_experiment, path)
            self.update_controls()

    @staticmethod
    def read_experiment(path):
        doc = json.loads(Path(path).read_text(encoding='utf-8'))
        if doc.get('version') not in (1, 2) or not doc.get('rows'):
            raise ValueError(tr('这不是可回放的三线摆实验文件'))
        if doc['version'] == 1:
            gate = PoseGate()
            for row in doc['rows']:
                pose = row['pose']
                if pose is not None:
                    value = (np.asarray(pose['rotation']), np.asarray(pose['center_m']), pose['reprojection_px'])
                    if gate.accept(value, row['time_s']) is None:
                        row.update(pose=None, yaw_deg=None, reason=tr('已剔除姿态突跳'))
            doc['version'] = 2
        if doc.get('continuity_rule') != 1:
            doc.update(analyze_capture(doc['rows'], doc.get('target_cycles', 0), keep_times=True))
        return (doc, replay_poses(doc['rows']))

    def seek(self, index, *, overview=False):
        if self.document is None:
            return
        self.pause_preview()
        if self.disk_reference is not None:
            self.disk.layout = load_layout(self.document['layout'])
            self.disk.center_span = self.replay_span
            self.disk.set_camera(self.document.get('camera_projection'), self.document.get('zero_basis'), self.document.get('zero_camera_m'))
            self.disk_reference = None
        rows = self.document['rows']
        row = rows[index]
        self.trace.cursor = None if overview else row['time_s']
        self.disk.pose = self.replay_display[index]
        self.disk.held = self.disk.pose is not None and row['pose'] is None
        if self.disk.track is not self.replay_track:
            self.disk.set_track(self.replay_track)
        self.disk.trail_through = row['time_s']
        self.trace.update()
        self.disk.update()

    def start_replay(self):
        if self.replay_start is not None:
            self.replay_start = None
            self.set_play_button(False)
            return
        if self.slider.value() == self.slider.maximum():
            self.slider.setValue(0)
        self.seek(self.slider.value())
        self.replay_start = time.perf_counter() - self.replay_times[self.slider.value()]
        self.set_play_button(True)

    def change_view(self, index):
        self.disk.set_center_view(bool(index))

    def tick(self):
        now = time.monotonic()
        if self.recording:
            clock = time.perf_counter()
            delay = clock - self.last_ui_tick
            self.last_ui_tick = clock
            if delay >= 0.1:
                self.ui_stalls.append((clock - self.capture.recording_origin / 1000000000.0, delay * 1000))
        if self.pending_result is not None:
            task = self.pending_result
            if task.done():
                self.pending_result = None
                try:
                    self.show_document(*task.result())
                except (ValueError, TypeError, AttributeError, KeyError, OSError) as error:
                    self.result.setText(str(error))
                    self.update_controls()
        if self.recording and self.target.value():
            if self.analysis_task is not None and self.analysis_task.done():
                count, complete, analyzed_rows = self.analysis_task.result()
                self.analysis_task = None
                self.progress_available = min(count, self.target.value())
                if complete:
                    self.progress_finish = analyzed_rows
            if self.progress_count < self.progress_available and now >= self.progress_next:
                self.progress_count += 1
                self.result.setText(fmt(tr('有效周期 {1} / {3}'), {'1': f'{self.progress_count}', '3': f'{self.target.value()}'}))
                self.progress_next = now + 0.12
            if self.progress_finish is not None and self.progress_count == self.target.value() and (now >= self.progress_next):
                self.finish(self.progress_finish)
            if self.recording and self.progress_finish is None and (self.analysis_task is None) and (now >= self.analysis_after):
                self.analysis_after = now + 0.4
                self.analysis_task = self.analysis_worker.submit(analyze_capture, self.capture.samples(), self.target.value(), self.capture.recording_origin, progress_only=True)
        if self.replay_start is not None:
            elapsed = time.perf_counter() - self.replay_start
            index = max(0, bisect_right(self.replay_times, elapsed) - 1)
            self.slider.setValue(index)
            if index == self.slider.maximum():
                self.start_replay()
        capture = self.capture
        if capture is None or capture.stopping.is_set() or self.preview_paused:
            return
        if self.recording:
            if now >= self.plot_after:
                self.plot_after = now + 0.06
                with capture.lock:
                    rows = [dict(row) for row in capture.rows[-465:]]
                    added = capture.rows[self.live_track_count:]
                    self.live_track_count = len(capture.rows)
                    start = capture.recording_since
                assign_times(rows, start)
                self.trace.rows = rows
                if start is not None:
                    for row in added:
                        center = row['display_pose']['center_m'] if row['pose'] is not None else None
                        self.live_track.append((row['host_read_ns'] - start) / 1000000000.0, center)
                self.trace.refresh_series()
                if self.disk.center_only:
                    self.disk.update()
            else:
                self.trace.update()
        with capture.lock:
            packet = capture.packet
            reference = capture.reference
            auto_center = capture.auto_center_result
            layout = capture.layout
        if auto_center is not None and auto_center is not self.saved_center_layout:
            self.save_automatic_center(auto_center)
        if not packet or self.last_packet == packet[4]:
            return
        if now < getattr(self, 'video_after', 0.0):
            return
        self.video_after = now + 0.02
        views, detections, pose, reason, host, ms, projected, visual, decoded, flow, yaw = packet
        self.last_packet = host
        images = []
        height = max(1, self.video.height() - 8)
        width = max(1, (self.video.width() - 8) // len(views))
        for i, (view, detected) in enumerate(zip(views, detections)):
            ox = oy = 0
            if self.zoom.isChecked():
                if i not in self.preview_crops:
                    bounds = fixed_preview_bounds(view.shape, detected)
                    if bounds is not None:
                        self.preview_crops[i] = bounds
                if i in self.preview_crops:
                    ox, oy, u, v = self.preview_crops[i]
                    view = view[oy:v, ox:u]
            scale = min(width / view.shape[1], height / view.shape[0])
            img = cv2.resize(view, (max(1, int(view.shape[1] * scale)), max(1, int(view.shape[0] * scale))))
            factor = np.array([img.shape[1] / view.shape[1], img.shape[0] / view.shape[0]])
            origin = np.array([ox, oy])

            def pixels(quad):
                return np.rint((quad - origin + 0.5) * factor - 0.5).astype('int32')
            if capture.mode != 'demo':
                img = cv2.convertScaleAbs(img, alpha=1.15, beta=8)
            if projected is not None:
                for tag in sorted(set(range(3)) - detected.keys()):
                    corners = pixels(projected[i][tag])
                    cv2.polylines(img, [corners], True, (66, 159, 250), 1)
                    cv2.putText(img, str(tag), tuple(corners[0]), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (66, 159, 250), 1)
            else:
                for tag in sorted(set(range(3)) - detected.keys()):
                    previous = self.preview_tags.get((i, tag))
                    if previous is not None and host - previous[0] < 175000000:
                        outline = pixels(previous[1])
                        cv2.polylines(img, [outline], True, (170, 174, 179), 1)
            for tag, quad in detected.items():
                self.preview_tags[i, tag] = (host, quad)
                corners = pixels(quad)
                color = (170, 255, 110)
                cv2.polylines(img, [corners], True, color, 2)
                cv2.putText(img, str(tag), tuple(corners[0]), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)
            center = None
            if i == 0 and visual is not None and (capture.camera_projection is not None):
                ray = capture.camera_projection @ np.r_[visual[1], 1.0]
                if ray[2] > 0:
                    center = ray[:2] / ray[2]
            elif layout is not None and len(detected) >= 2:
                ids = sorted(detected)
                transform, _ = cv2.findHomography(layout.corners[ids, :, :2].reshape(-1, 2) * 1000, np.vstack([detected[k] for k in ids]))
                if transform is not None:
                    center = cv2.perspectiveTransform(np.zeros((1, 1, 2)), transform)[0, 0]
            if center is not None and np.isfinite(center).all():
                pixel = pixels(center)
                cv2.drawMarker(img, tuple(pixel), (255, 235, 80), cv2.MARKER_CROSS, 12, 1, cv2.LINE_AA)
            images.append(img)
        if len(images) == 1:
            image = images[0]
        else:
            canvas_height = max((img.shape[0] for img in images))
            canvases = [cv2.copyMakeBorder(img, 0, canvas_height - img.shape[0], 0, 0, cv2.BORDER_CONSTANT) for img in images]
            image = cv2.hconcat(canvases)
        qim = QImage(image.data, image.shape[1], image.shape[0], image.strides[0], QImage.Format_BGR888)
        self.video.setPixmap(QPixmap.fromImage(qim))
        observed = len(set.intersection(*(set(view) for view in detections)))
        labels = fmt(tr('检测标记 {1}/3'), {'1': f'{observed}'})
        details = f'{labels} · {tr(reason)}' if layout is None and reason else labels
        label = tr('模拟画面 · ') if capture.mode == 'demo' else ''
        status = label + details
        if status != self.status.text():
            self.status.setText(status)
        if reference is not None and reference is not self.disk_reference:
            self.disk.set_camera(capture.camera_projection, *reference)
            self.disk_reference = reference
        self.disk.pose = recorded_pose(in_reference(visual, reference)[:3]) if visual is not None and reference is not None else None
        self.disk.held = self.disk.pose is not None and pose is None
        self.disk.update()

    def closeEvent(self, event):
        if self.inertia_dialog is not None:
            self.inertia_dialog.calculate()
        if self.capture and self.capture.isRunning():
            self.capture.request_stop()
            if not self.capture.wait(2600):
                event.ignore()
                return
        self.analysis_worker.shutdown(wait=False, cancel_futures=True)
        event.accept()

def main():
    cv2.setNumThreads(2)
    app = QApplication(sys.argv)
    app.setApplicationName('TrifilarPendulumMeasurement')
    app.setOrganizationName('TrifilarMeasurement')
    app.setApplicationDisplayName(tr('三线摆测量'))
    app.setFont(QFont('Segoe UI' if language() == 'en' else 'Microsoft YaHei', 10))
    app.setStyle('Fusion')
    app.setStyleSheet('QMainWindow{background:#fbfcfe} QPushButton{padding:6px 9px} QLabel{color:#243d57}')
    settings = None
    while True:
        locale = QLocale('zh_CN' if language() == 'zh' else 'en_US')
        QLocale.setDefault(locale)
        app.setFont(QFont('Segoe UI' if language() == 'en' else 'Microsoft YaHei', 10))
        translator = QTranslator(app)
        if language() == 'zh':
            translator.load('qtbase_zh_CN', QLibraryInfo.path(QLibraryInfo.TranslationsPath))
        else:
            translator.load('qtbase_en', QLibraryInfo.path(QLibraryInfo.TranslationsPath))
        app.installTranslator(translator)
        app.setApplicationDisplayName(tr('三线摆测量'))
        window = Window()
        if settings:
            window.config, source, target, diameter, tag, exposure, exposure_value = settings
            window.source.setCurrentIndex(max(0,window.source.findData(source)))
            window.exposure.setCurrentIndex(exposure)
            for widget, value in ((window.target, target), (window.diameter, diameter), (window.tag, tag), (window.exposure_value, exposure_value)):
                widget.setValue(value)
        window.show()
        result = app.exec()
        settings = getattr(window, 'restart_settings', None)
        app.removeTranslator(translator)
        translator.deleteLater()
        window.timer.stop()
        window.deleteLater()
        if result != 77 and settings is None:
            return result
if __name__ == '__main__':
    sys.exit(main())
