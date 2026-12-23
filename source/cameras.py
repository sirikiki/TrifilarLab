"""Camera discovery, calibration import and acquisition."""
from trifilar_i18n import tr, fmt
import json
import ctypes as C
import shutil
import hashlib
from trifilar_i18n import local_path
from pathlib import Path
import sys
import time
import cv2
import numpy as np

def settings_snapshot():
    defaults = {'camera_source': '', 'camera_index': 0, 'camera_backend': 'DSHOW', 'camera_width': 1280, 'camera_height': 480, 'camera_fps': 30, 'camera_format': 'DEFAULT', 'camera_layout': 'sbs', 'camera_swap': False, 'calibration': '', 'rgbd_serial': '', 'rgbd_mode': '640x400', 'rgbd_fps': 30, 'device_key': '', 'exposure_mode': 'auto', 'exposure_value': 312}
    try:
        saved = json.loads(local_path('camera_settings.json').read_text('utf8'))
        defaults.update({key: saved[key] for key in defaults if key in saved})
    except (OSError, ValueError, TypeError):
        pass
    return defaults


def save_settings(config):
    path = local_path('camera_settings.json')
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(config, ensure_ascii=False, indent=2), 'utf8')
    temporary.replace(path)


def directshow_devices():
    # DirectShow enumeration order matches OpenCV's CAP_DSHOW indices.
    if sys.platform != 'win32':
        return []
    class Guid(C.Structure):
        _fields_ = [('bytes', C.c_ubyte * 16)]
    def guid(s):
        parts=s.split('-')
        raw = b''.join(bytes.fromhex(p)[::-1] for p in parts[:3]) + bytes.fromhex(''.join(parts[3:]))
        return Guid((C.c_ubyte * 16).from_buffer_copy(raw))
    def call(obj, slot, restype, argtypes, *args):
        table = C.cast(obj, C.POINTER(C.POINTER(C.c_void_p))).contents
        return C.WINFUNCTYPE(restype, C.c_void_p, *argtypes)(table[slot])(obj, *args)
    def release(obj):
        if obj:
            call(obj, 2, C.c_ulong, ())
    def property_value(bag, key):
        value = (C.c_ubyte * 24)()
        hr = call(bag, 3, C.c_long, (C.c_wchar_p, C.c_void_p, C.c_void_p), key, C.byref(value), None)
        try:
            if hr >= 0 and C.c_ushort.from_buffer(value).value == 8:
                address = C.c_void_p.from_buffer(value, 8).value
                return C.wstring_at(address) if address else ''
            return ''
        finally:
            C.windll.oleaut32.VariantClear(C.byref(value))
    ole = C.windll.ole32
    hr = ole.CoInitializeEx(None, 2)
    initialized = hr >= 0
    if hr < 0 and hr != -2147417850:
        return []
    dev_enum, monikers = C.c_void_p(), C.c_void_p()
    devices = []
    try:
        cls = guid('62BE5D10-60EB-11D0-BD3B-00A0C911CE86')
        iid = guid('29840822-5B84-11D0-BD3B-00A0C911CE86')
        if ole.CoCreateInstance(C.byref(cls), None, 1, C.byref(iid), C.byref(dev_enum)) < 0:
            return []
        category = guid('860BB310-5D01-11D0-BD3B-00A0C911CE86')
        if call(dev_enum, 3, C.c_long, (C.POINTER(Guid), C.POINTER(C.c_void_p), C.c_ulong), C.byref(category), C.byref(monikers), 0) != 0:
            return []
        bag_iid = guid('55272A00-42CB-11CE-8135-00AA004BB851')
        index = 0
        while True:
            moniker, bag = C.c_void_p(), C.c_void_p()
            fetched = C.c_ulong()
            if call(monikers, 3, C.c_long, (C.c_ulong, C.POINTER(C.c_void_p), C.POINTER(C.c_ulong)), 1, C.byref(moniker), C.byref(fetched)) != 0:
                break
            try:
                if call(moniker, 9, C.c_long, (C.c_void_p, C.c_void_p, C.POINTER(Guid), C.POINTER(C.c_void_p)), None, None, C.byref(bag_iid), C.byref(bag)) >= 0:
                    name = property_value(bag, 'FriendlyName') or property_value(bag, 'Description') or f'Camera {index}'
                    identity = property_value(bag, 'DevicePath') or f'{name}:{index}'
                    key = 'uvc:' + hashlib.sha256(identity.encode()).hexdigest()
                    devices.append(dict(name=name, key=key, mode='uvc', index=index))
            finally:
                release(bag)
                release(moniker)
            index += 1
        return devices
    finally:
        release(monikers)
        release(dev_enum)
        if initialized:
            ole.CoUninitialize()


def sdk_devices():
    if not local_path('camera_sdk/OrbbecSDK.dll').is_file():
        return []
    import orbbec_sdk as sdk
    if getattr(sdk.sdk, 'ob_set_logger_severity', None) is not None:
        sdk.bind('ob_set_logger_severity', None, sdk.I)
        sdk.set_logger_severity(3)
    context = sdk.create_context()
    devices = []
    try:
        listing = sdk.query_device_list(context)
        try:
            for index in range(sdk.device_list_device_count(listing)):
                device = sdk.device_list_get_device(listing,index)
                try:
                    info = sdk.device_get_device_info(device)
                    try:
                        serial = sdk.device_info_serial_number(info)
                        if serial:
                            devices.append(dict(name=sdk.device_info_name(info) + ' (SDK)', key='sdk:' + hashlib.sha256(serial.encode()).hexdigest(), mode='orbbec', serial=serial))
                    finally:
                        sdk.delete_device_info(info)
                finally:
                    sdk.delete_device(device)
        finally:
            sdk.delete_device_list(listing)
    finally:
        sdk.delete_context(context)
    return devices


def import_sdk(path):
    source = Path(path).parent
    if Path(path).name.lower() != 'orbbecsdk.dll':
        raise ValueError(tr('请选择受支持的 Orbbec SDK v1 DLL'))
    target = local_path('camera_sdk')
    if target.exists() and 'orbbec_sdk' in sys.modules:
        raise ValueError(tr('请重启软件后再更换 SDK'))
    names = ('OrbbecSDK.dll','ob_usb.dll','live555.dll','depthengine_2_0.dll','LICENSE.txt')
    if not all((source / item).is_file() for item in names[:-1]):
        raise ValueError(tr('SDK 文件夹缺少必要的 DLL'))
    target.mkdir(parents=True, exist_ok=True)
    for name in names:
        if (source / name).is_file():
            shutil.copy2(source / name, target / name)


def mono_calibration(path):
    if Path(path).suffix.lower() == '.json':
        data = json.loads(Path(path).read_text('utf8'))
    else:
        with np.load(path, allow_pickle=False) as doc:
            data = {key: doc[key] for key in doc.files}
    k = np.asarray(data['K'], dtype=float)
    d = np.asarray(data['D'], dtype=float).reshape(-1)
    size = np.asarray(data['image_size'], dtype=int).reshape(-1)
    if k.shape != (3,3) or len(size) != 2 or min(size) <= 0 or len(d) not in (4,5,8,12,14) or not np.isfinite(k).all() or not np.isfinite(d).all() or min(k[0,0],k[1,1]) <= 0 or not np.allclose(k[2], [0,0,1]):
        raise ValueError(tr('单目标定参数无效'))
    return k,d,tuple(map(int,size))


def import_calibration(path, device):
    if not device or device['mode'] != 'uvc':
        raise ValueError(tr('请选择普通相机后导入标定文件'))
    try:
        mono_calibration(path)
        mode = 'mono'
    except (OSError, ValueError, KeyError, TypeError):
        from stereo_reconstruction import StereoGeometry
        StereoGeometry(path)
        mode = 'stereo'
    target = local_path('calibration_' + device['key'].split(':')[1] + Path(path).suffix.lower())
    target.parent.mkdir(parents=True, exist_ok=True)
    if Path(path).resolve() != target.resolve():
        shutil.copy2(path,target)
    return str(target), mode


def apply_uvc_exposure(cap,config):
    mode = config.get('exposure_mode','auto')
    if mode == 'device':
        return
    if not cap.set(cv2.CAP_PROP_AUTO_EXPOSURE,1 if mode == 'auto' else 0):
        raise RuntimeError(tr('相机驱动不支持所选曝光模式，请使用相机设置'))
    if mode == 'manual' and not cap.set(cv2.CAP_PROP_EXPOSURE,float(config['exposure_value'])):
        raise RuntimeError(tr('相机驱动拒绝手动曝光值'))


class MonoCamera:
    stream_mode = 'mono'
    def __init__(self, config, calibration):
        self.K, distortion, self.size = mono_calibration(calibration)
        self.maps = cv2.initUndistortRectifyMap(self.K,distortion,np.eye(3),self.K,self.size,cv2.CV_32FC1)
        self.capture = cv2.VideoCapture(config['camera_index'],cv2.CAP_DSHOW)
        try:
            if not self.capture.isOpened():
                raise RuntimeError(tr('无法打开所选相机'))
            self.capture.set(cv2.CAP_PROP_FRAME_WIDTH,self.size[0])
            self.capture.set(cv2.CAP_PROP_FRAME_HEIGHT,self.size[1])
            self.capture.set(cv2.CAP_PROP_FPS,config.get('camera_fps',30))
            apply_uvc_exposure(self.capture,config)
        except Exception:
            self.capture.release()
            raise
    def read(self):
        ok,frame = self.capture.read()
        now = time.perf_counter_ns()
        if not ok:
            raise RuntimeError(tr('相机未返回新帧'))
        if frame.shape[1::-1] != self.size:
            raise RuntimeError(tr('RGB 画面尺寸与相机标定不符'))
        return ([cv2.remap(frame,*self.maps,cv2.INTER_LINEAR)],self.K,now,None,None,None)
    def close(self):
        self.capture.release()

class StereoCamera:
    stream_mode = 'stereo'
    timestamp_label = tr('主机读帧完成时间')

    def __init__(self, config, calibration):
        from camera_setup import open_device
        from stereo_reconstruction import StereoGeometry
        self.geometry = StereoGeometry(calibration)
        p = self.geometry.parameters
        self.projection = (p['P1'], p['P2'])
        self.config = config
        self.capture = open_device(config)
        try:
            apply_uvc_exposure(self.capture,config)
        except Exception:
            self.capture.release()
            raise

    def read(self):
        from camera_setup import split_frame
        ok, frame = self.capture.read()
        now = time.perf_counter_ns()
        if not ok:
            raise RuntimeError(tr('双目相机读取失败'))
        if frame.shape[1::-1] != (self.config['camera_width'], self.config['camera_height']):
            raise RuntimeError(tr('RGB 画面尺寸与相机标定不符'))
        views = self.geometry.rectify_views(split_frame(frame, self.config))
        return (views, self.projection, now, None, None, None)

    def close(self):
        self.capture.release()

def start_color_stream(config, source_type):
    """Open only the calibrated RGB stream, using the existing SDK device selection."""
    from rgbd import _camera_matrix, _distortion, _matches_intrinsics, color_mode, resolve_stream_modes
    source = source_type(config, enumerate_only=True)
    sdk = source.o
    try:
        source.config.update(resolve_stream_modes(source.config, source.capabilities))
        width, height = map(int, color_mode(source.config).split('x'))
        fps = source.config['rgbd_fps']
        candidates = [item for item in source.capabilities[2] if item[:3] == (width, height, fps)]
        _, _, _, fmt, index = min(candidates, key=lambda item: item[3] != 5)
        profiles = source.keep('stream_profile_list', sdk.pipeline_get_stream_profile_list(source.pipe, 2))
        cfg = source.keep('config', sdk.create_config())
        stream = sdk.stream_profile_list_get_profile(profiles, index)
        try:
            sdk.config_enable_stream(cfg, stream)
        finally:
            sdk.delete_stream_profile(stream)
        source.color_size = (width, height)
        source.selected = [dict(sensor=2, width=width, height=height, fps=fps, format=fmt)]
        sdk.config_set_align_mode(cfg, 0)
        sdk.pipeline_start_with_config(source.pipe, cfg)
        source.started = True
        try:
            params = sdk.struct_dict(sdk.pipeline_get_camera_param(source.pipe))
        except RuntimeError:
            params = {}
        if 'rgbIntrinsic' not in params or not _matches_intrinsics(params['rgbIntrinsic'], source.color_size):
            params, _ = source.calibrate_native_color(params)
        if not _matches_intrinsics(params['rgbIntrinsic'], source.color_size):
            raise RuntimeError(tr('RGB 标定尺寸与实际画面不符'))
        source.K = _camera_matrix(params['rgbIntrinsic'])
        source.maps = cv2.initUndistortRectifyMap(source.K, _distortion(params['rgbDistortion']), np.eye(3), source.K, source.color_size, cv2.CV_32FC1)
        source.apply_color_controls()
        return source
    except Exception:
        source.close()
        raise

class OrbbecCamera:
    timestamp_label = tr('优先使用 RGB 相机帧时间')

    def __init__(self, config):
        from rgbd import OrbbecSource
        import orbbec_sdk as sdk
        if getattr(sdk.sdk, 'ob_set_logger_severity', None) is not None:
            sdk.bind('ob_set_logger_severity', None, sdk.I)
            sdk.set_logger_severity(3)
        self.config = dict(config, camera_source='orbbec')
        self.source_type = OrbbecSource
        self.last_frame = None
        self.stream_mode = 'rgb_only'
        self.received_frame = False
        try:
            self.source = start_color_stream(self.config, self.source_type)
        except (RuntimeError, OSError, ValueError, KeyError):
            self.open_compatible_stream()

    def open_compatible_stream(self):
        self.source = self.source_type(self.config, choose_available=True)
        self.stream_mode = 'rgbd_compatible'
        self.last_frame = None

    def read(self):
        try:
            frame = self.read_color()
        except RuntimeError:
            if self.received_frame or self.stream_mode != 'rgb_only':
                raise
            self.source.close()
            self.open_compatible_stream()
            frame = self.read_color()
        self.received_frame = True
        return frame

    def read_color(self):
        camera = self.source
        sdk = camera.o
        end = time.monotonic() + 2
        while time.monotonic() < end:
            pair = sdk.pipeline_wait_for_frameset(camera.pipe, 200)
            now = time.perf_counter_ns()
            if not pair:
                continue
            rgb = None
            try:
                rgb = sdk.frameset_color_frame(pair)
                if not rgb:
                    continue
                index = sdk.frame_index(rgb)
                if index == self.last_frame:
                    continue
                self.last_frame = index
                device_us = sdk.frame_time_stamp_us(rgb)
                received_us = sdk.frame_system_time_stamp_us(rgb)
                frame = sdk.frame_array(rgb)
                if frame is None or frame.shape[1::-1] != camera.color_size:
                    raise RuntimeError(tr('RGB 画面尺寸与相机标定不符'))
                view = cv2.remap(frame, *camera.maps, cv2.INTER_LINEAR)
                return ([view], camera.K, now, int(device_us) * 1000 if device_us else None, int(received_us) * 1000 if received_us else None, int(index) if index else None)
            finally:
                if rgb:
                    sdk.delete_frame(rgb)
                sdk.delete_frame(pair)
        raise RuntimeError(tr('没有收到新的 RGB 帧，请检查 USB 和相机占用'))

    def close(self):
        self.source.close()
