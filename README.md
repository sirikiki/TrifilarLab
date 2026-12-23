<div align="center">

# Trifilar Lab

**From camera images to measurable rotational motion.**

A Windows desktop application for measuring the oscillation period and moment of inertia of a trifilar pendulum using computer vision and ArUco markers.

![Platform](https://img.shields.io/badge/platform-Windows%20x64-0078D6)
![Python](https://img.shields.io/badge/Python-3.11-3776AB)
![Interface](https://img.shields.io/badge/UI-PySide6-41CD52)
![Languages](https://img.shields.io/badge/languages-English%20%2F%20Simplified%20Chinese-64748B)
![Status](https://img.shields.io/badge/status-experimental-orange)

[Quick start](#quick-start) · [Features](#features) · [How it works](#how-it-works) · [Experimental results](#experimental-results)

**A software made by Siri.y**

</div>

## Overview

Trifilar Lab replaces manual timing with image-based observation of the lower disk. Three ArUco 4×4 (DICT_4X4_50) markers attached to the disk establish its planar geometry. The application learns their actual layout, estimates the disk pose, plots its twist angle over time, identifies valid oscillation cycles, and translates a measured period into moment of inertia.

The project was developed for an undergraduate physics experiment comparing vision-based measurements with conventional photogate timing across three loading configurations: an empty disk, a disk with an annular ring, and a disk with eight steel balls.

## Features

- Live RGB acquisition from an Orbbec Gemini camera, or compatible packed stereo UVC input with matching calibration.
- ArUco marker layout learning and central-hole-assisted disk center localization.
- Real-time twist-angle curve, 3D disk visualization and disk center position.
- Automatic stop at a target number of qualified complete cycles, or manual stop.
- Timestamped JSON experiments with CSV export and replay.
- Moment of inertia calculator with theoretical, vision-based and photogate-based results for disk, ring and steel-ball configurations.
- English interface by default, with Simplified Chinese available in Settings.

## Quick start

1. Download the portable Windows x64 archive when it is available in [Releases](https://github.com/sirikiki/Trifilar-Lab/releases).
2. Extract the entire archive to a writable directory. Keep the executable, `_internal`, `native`, `orbbec_sdk`, and `THIRD_PARTY_LICENSES` together.
3. Double-click `Trifilar Lab.exe`. Python installation is unnecessary for the portable build.
4. Attach three ArUco markers (IDs 0, 1 and 2) to the lower disk, with a visible central hole and clear marker borders. Mount the camera rigidly at a slightly oblique angle and provide adequate lighting.
5. In **Settings**, select your camera, enter the actual disk diameter and marker black-border side length, and choose a target cycle count. For packed stereo, select a matching NPZ calibration file and ensure your camera uses the expected side-by-side stream and eye order.
6. Choose **Open preview**, **Learn marker layout**, and **Set zero** after the disk has settled. Check that the markers and disk center are located reliably.
7. Click **Start recording**, gently release the disk into torsional motion, and wait for the target cycles or use **Stop and measure**. Save the experiment to keep the JSON and CSV together.
8. Open **Inertia calculator**, enter independently measured dimensions and masses, then import the measured period. Repeat for the desired loading conditions. Photogate periods are entered separately.

A fresh installation starts with English selected. To switch languages, close the camera, save any open experiment, select **Settings → Language → Simplified Chinese → Done**.

## How it works

```mermaid
flowchart LR
    A[Calibrated camera images] --> B[ArUco detection]
    B --> C[Learn marker layout and disk center]
    C --> D[Disk pose and relative twist angle]
    D --> E[Valid complete oscillation cycles]
    E --> F[Period estimate]
    F --> G[Moment of inertia]
    D --> H[Live plots and recording]
```

The small-angle trifilar pendulum relationship is

$$J = \frac{mgrRT^2}{4\pi^2H}$$

where $m$ is the suspended mass, $g$ is gravitational acceleration, $r$ and $R$ are the upper and lower suspension radii, $H$ is their vertical separation at equilibrium, and $T$ is the measured period. The inertia of an added load is obtained by subtracting the empty-disk inertia from the loaded-system inertia.

The measurement combines calibrated camera geometry, planar marker-layout learning and pose estimation. When observations cannot support a reliable pose, missing measurements are retained as gaps. Selected complete cycles are used to estimate the period for the experiment.

## Experimental results

The project report compares three repeated vision-based trials per loading configuration with conventional photogate measurements. Each vision trial used 30 selected cycles.

<p align="center"><img src="README-assets/period-comparison.png" alt="Vision and photogate period comparison" width="851"></p>

<p align="center"><img src="README-assets/inertia-error-comparison.png" alt="System inertia absolute percentage error relative to theoretical inertia" width="839"></p>

| Configuration | Vision absolute error | Photogate absolute error |
| --- | ---: | ---: |
| Empty disk | 0.080% | 1.207% |
| Disk + ring | 0.107% | 1.349% |
| Disk + 8 steel balls | 1.255% | 3.214% |

These percentages refer to total system inertia in the reported experiment. The results depend on the apparatus, dimensions, camera calibration, marker visibility and small-angle assumptions. Subtracting the empty-disk value to obtain a small added inertia can amplify relative uncertainty.

## Data and limitations

- JSON recordings support replay and retain timestamped measurements, pose and cycle information. Companion CSV files are intended for independent analysis.
- Camera and layout calibration, user preferences and experiment data are local to the application. The clean distribution contains no historical recordings or developer calibration.
- Measurements depend on sufficient marker visibility, focus, illumination, camera geometry and a stable pendulum. Check the setup and inspect the recorded waveform before accepting a period.
- The demo input can be used to explore the interface. The inertia calculator accepts measured periods from actual experiment recordings or manually entered values.
- The application implements the small-angle physical model and does not establish a universal accuracy specification for other apparatus or camera models.

## Support & get involved

- ⭐ **Star** the repository if you find the project useful.
- 🍴 **Fork** it to explore adaptations, subject to the applicable licensing terms.
- 💬 **Open an issue** to share experimental observations or reproducible problems.

When sharing recordings or screenshots, review them for identifying details and include your camera configuration and measured setup dimensions where relevant.

## Acknowledgements and licensing

- [OpenCV](https://opencv.org/) — image processing, ArUco detection and calibrated pose estimation.
- [NumPy](https://numpy.org/) and [SciPy](https://scipy.org/) — numerical processing and signal analysis.
- [Qt for Python / PySide6](https://doc.qt.io/qtforpython-6/) — desktop interface.
- [Orbbec SDK](https://github.com/orbbec/OrbbecSDK) — camera acquisition.
- [PyInstaller](https://pyinstaller.org/) — portable Windows packaging.

Developed with AI-assisted software coding and debugging, alongside hands-on experimental setup and measurement. Third-party components retain their respective licenses. See the bundled third-party notices. A separate project-wide license has not been selected.

---

<div align="center">

**A software developed by Siri.y — and no, not *that* Siri on your iPhone :D**

Built for experiments that can be inspected, replayed, and questioned.

</div>
