<div align="center">

# Trifilar Lab

**From camera images to measurable rotational motion.**

A Windows desktop application for measuring the oscillation period and moment of inertia of a trifilar pendulum using computer vision and ArUco markers.

![Platform](https://img.shields.io/badge/platform-Windows%20x64-0078D6)
![Python](https://img.shields.io/badge/Python-3.11-3776AB)
![Interface](https://img.shields.io/badge/UI-PySide6-41CD52)
![Languages](https://img.shields.io/badge/languages-English%20%2F%20Simplified%20Chinese-64748B)
![Status](https://img.shields.io/badge/status-experimental-orange)

[Quick start](#quick-start) · [Features](#features) · [How it works](#how-it-works) · [Calculator](#inertia-calculator) · [Experimental results](#experimental-results)

**A software made by Siri.y**

</div>

## Overview

Trifilar Lab replaces manual timing with image-based observation of the lower disk. Three ArUco 4×4 (DICT_4X4_50) markers attached to the disk establish its planar geometry. The application learns their actual layout, estimates the disk pose, plots its twist angle over time, identifies valid oscillation cycles, and translates a measured period into moment of inertia.

The project was developed for an undergraduate physics experiment comparing vision-based measurements with conventional photogate timing across three loading configurations: an empty disk, a disk with an annular ring, and a disk with eight steel balls.

<p align="center"><img src="README-assets/main-interface.png" alt="Live ArUco detection and 3D disk view" width="1000"></p>

## Features

- Camera discovery for Windows UVC devices and compatible cameras using the separately imported Orbbec SDK v1. Supports calibrated monocular RGB and packed stereo input.
- ArUco marker layout learning and central-hole-assisted disk center localization.
- Real-time twist-angle curve, 3D disk visualization and disk center position.
- Automatic stop at a target number of qualified complete cycles, or manual stop.
- Timestamped JSON experiments with CSV export and replay.
- Moment of inertia calculator with theoretical, vision-based and photogate-based results for disk, ring and steel-ball configurations.
- English interface by default, with Simplified Chinese available in Settings.

## Quick start

1. Download the portable Windows x64 archive when it is available in [Releases](https://github.com/sirikiki/Trifilar-Lab/releases).
2. Extract the entire archive to a writable directory. Keep the executable, `_internal`, `native`, and `THIRD_PARTY_LICENSES` together.
3. Double-click `Trifilar Lab.exe`. Python installation is unnecessary for the portable build.
4. Attach three ArUco markers (IDs 0, 1 and 2) to the lower disk, with a visible central hole and clear marker borders. Mount the camera rigidly at a slightly oblique angle and provide adequate lighting.
5. In **Settings**, scan and select your camera, import the required calibration or SDK as described below, enter the disk diameter and marker black-border side length, and choose a target cycle count.
6. Choose **Open preview**, **Learn marker layout**, and **Set zero** after the disk has settled. Check that the markers and disk center are located reliably.
7. Click **Start recording**, gently release the disk into torsional motion, and wait for the target cycles or use **Stop and measure**. Save the experiment to keep the JSON and CSV together.
8. Open **Inertia calculator**, enter independently measured dimensions and masses, then import the measured period. Repeat for the desired loading conditions. Photogate periods are entered separately.

A fresh installation starts with English selected. To switch languages, close the camera, save any open experiment, select **Settings → Language → Simplified Chinese → Done**.

## Camera setup and calibration

- **Standard USB/UVC camera:** connect the device, click **Scan cameras**, select the detected camera, and import a camera-specific calibration matching the actual resolution and lens. A monocular `.npz` or `.json` must contain `K` (3 × 3 intrinsic matrix), `D` (OpenCV distortion coefficients), and `image_size` (`[width, height]` in pixels).
- **Packed stereo UVC camera:** import a compatible stereo NPZ containing the original physical parameters (`K_left`, `D_left`, `K_right`, `D_right`, `R`, `T`, `image_size`, `units="m"`; per-eye image size). Use a side-by-side stream with matching eye order.
- **Supported SDK camera:** import the Windows x64 Orbbec SDK v1 by selecting `OrbbecSDK.dll` alongside its companion DLLs, scan cameras, and select the detected SDK device. The application uses its factory RGB calibration. This adapter is specific to the supported SDK interface.

Select **Auto exposure**, **Camera settings** (leave the existing device controls in place), or **Manual exposure**. Auto and manual controls use the device driver or SDK; if the camera rejects a control, use Camera settings. Manual values follow the driver’s units and range.

Trifilar Lab is a lightweight measurement application. For your own camera calibration, use a suitable calibration workflow before measurement. For packed stereo rigs, the guided calibration workflow in [Stereo Motion Measurement](https://github.com/sirikiki/Stereo-Motion-Measurement) can create a compatible NPZ file. No developer calibration or SDK binaries are preinstalled with Trifilar Lab.

## Live measurement and replay

The camera view shows detected markers and the disk center. The reconstructed disk pose and twist-angle curve update during data acquisition. Recording stops automatically after the requested number of qualified cycles, or manually with **Stop and measure**.

<p align="center"><img src="README-assets/live-measurement.gif" alt="Live marker tracking, disk pose and twist-angle measurement" width="1000"></p>

After a measurement, the complete waveform shows the selected extrema used to find valid oscillation cycles.

<p align="center"><img src="README-assets/selected-cycles.png" alt="Twist-angle curve with selected peaks and troughs" width="1000"></p>

Use the play/pause control or drag the progress slider to replay the timestamped pose and twist-angle curve. Replay follows the saved measurement timeline.

<p align="center"><img src="README-assets/recording-replay.gif" alt="Playback of the measured twist-angle waveform and timeline" width="1000"></p>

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

## Inertia calculator

The calculator is also useful for traditional trifilar pendulum experiments with a photogate. Open **Inertia calculator** directly from the main window and enter the measured masses, suspension geometry, vertical separation and oscillation periods. A camera and vision recording are optional.

- **Lower suspension R / Upper suspension r:** enter a single measured suspension radius in millimeters, or enter three positive center-to-center distances between the suspension points separated by spaces (e.g. `164 165 163`). For an approximately equilateral three-point layout, the calculator averages the three side lengths and divides by √3 to obtain the suspension radius. It displays the converted radius below the input.
- **Periods:** enter one value or multiple period measurements separated by spaces for each configuration. The calculator averages these values. **Add current period** imports the qualified vision-based period from the currently loaded experiment into the selected row; **Add from file** imports a saved experiment.
- **Automatic results:** theoretical inertia, vision-based inertia, photogate-based inertia and relative errors update as the required inputs become available. No separate calculation button is needed. The photogate column works independently with manually entered periods.

<p align="center"><img src="README-assets/calculator-import.gif" alt="Import the current measured period and automatically calculate inertia and errors" width="1000"></p>

<p align="center"><img src="README-assets/calculator-results.png" alt="Completed inertia calculation with theoretical, vision and photogate results" width="1000"></p>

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
- The inertia calculator accepts measured periods from experimental recordings and manually entered photogate or vision periods.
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
