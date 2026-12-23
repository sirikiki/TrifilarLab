# Build Trifilar Lab 1.0

The source in this repository targets Windows x64 and Python 3.11. It contains the desktop interface, ArUco tracking, camera integration, period analysis, replay, inertia calculator, translation catalogs, and native depth-reprojection helper.

## Requirements

| Dependency | Version | Purpose |
| --- | --- | --- |
| Python | 3.11.9 (64-bit) | Python runtime |
| NumPy | 2.4.6 | Numerical calculations |
| OpenCV (`opencv-python`) | 5.0.0.93 | Camera acquisition and ArUco detection |
| PySide6 | 6.12.0 | Qt desktop interface |
| PyInstaller | 6.22.3 | Windows portable packaging |
| PyInstaller hooks | 2026.8 | Dependency collection |
| MinGW-w64 GCC | x86_64; tested with 8.1.0 | Native helper compilation |

The Python dependencies are pinned in `requirements.txt` and `requirements-build.txt`.

## Run from source

Open PowerShell and run the following commands with [Git](https://git-scm.com/) and [64-bit Python 3.11](https://www.python.org/downloads/) installed.

```powershell
git clone https://github.com/sirikiki/TrifilarLab.git
cd TrifilarLab
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe source/main.py
```

Trifilar Lab opens in English on its first launch. A compatible camera and its calibration are needed for vision measurements. Follow the [camera setup guide](README.md#camera-setup-and-calibration) to scan for devices, import calibration or a supported camera SDK, and configure the experiment. The calculator can also be used independently of a camera. For depth reprojection, the source includes a Python fallback when the optional native helper has not been compiled.

## Build the portable Windows application

1. Install [MinGW-w64](https://www.mingw-w64.org/) with a 64-bit GCC toolchain and add its `bin` directory to PATH. Confirm the target with `gcc -dumpmachine` (expected output `x86_64-w64-mingw32`).
2. From the repository root, install the build dependencies and run the build script.

   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
   .\.venv\Scripts\python.exe build.py
   ```

3. The portable application is created at `dist/Trifilar Lab/`. Launch `Trifilar Lab.exe` inside that directory. To distribute it, archive the entire directory, including `_internal`, `native`, and `THIRD_PARTY_LICENSES`. The build script compiles the native helper and collects the runtime dependencies and both language catalogs.

## Repository layout

| Path | Contents |
| --- | --- |
| `source/` | Application Python modules, translation catalog and icon |
| `native/depth_reprojection.c` | Native helper source |
| `requirements.txt` | Application dependencies |
| `requirements-build.txt` | Packaging dependencies |
| `build.py` | Native compilation and PyInstaller build |
| `THIRD_PARTY_LICENSES/` | Third-party notices from the 1.0 distribution |

## Camera SDK and local data

The camera integration wrapper loads a supported, user-supplied SDK at runtime. Obtain the appropriate SDK and drivers from the camera manufacturer and use **Settings → Import camera SDK**. For the supported Orbbec v1 SDK workflow, select the Windows x64 `OrbbecSDK.dll` from the extracted vendor SDK. For ordinary Windows camera devices, scan and select the device, then import a compatible calibration. See the README for both workflows.

Application settings and imported camera files are stored under `user_data/` in the repository root when running from source, or beside the executable in a portable build. Save experiments to a directory of your choice. A fresh build starts with default settings and empty experiment inputs. The `.gitignore` excludes local data, camera SDKs, calibration files and generated build artifacts.

The official 1.0 binary distribution also includes third-party notices for libraries present in its original runtime. The source build uses the pinned direct dependencies listed above.
