<div align="center">

# Trifilar Lab

**From camera images to measurable rotational motion.**

A new approach to the traditional photogate-based trifilar pendulum experiment.

A Windows desktop application for measuring the oscillation period and moment of inertia using computer vision and ArUco markers, with a built-in calculator for conventional measurements.

![Platform](https://img.shields.io/badge/platform-Windows%20x64-0078D6)
![Python](https://img.shields.io/badge/Python-3.11-3776AB)
![Interface](https://img.shields.io/badge/UI-PySide6-41CD52)
![Languages](https://img.shields.io/badge/languages-English%20%2F%20Simplified%20Chinese-64748B)
![Release](https://img.shields.io/badge/release-1.0-2e8b57)

[Quick start](#quick-start) · [Features](#features) · [How it works](#how-it-works) · [Calculator](#inertia-calculator) · [Experimental results](#experimental-results) · [Build from source](BUILD.md)

**Experimental team lead · Sirui Yang**

</div>

## Overview

Trifilar Lab replaces manual timing with image-based observation of the lower disk. Three ArUco 4×4 (DICT_4X4_50) markers attached to the disk establish its planar geometry. The application learns their actual layout, estimates the disk pose, plots its twist angle over time, identifies valid oscillation cycles, and translates a measured period into moment of inertia.

The project was developed for an undergraduate physics experiment comparing vision-based measurements with conventional photogate timing across three loading configurations: an empty disk, a disk with an annular ring, and a disk with eight steel balls.

<p align="center"><img src="README-assets/main-interface.png" alt="Live ArUco detection and 3D disk view" width="1000"></p>

## Experimental contributions

I led the team and worked on the measurement software, algorithm design, camera tuning and repeated sampling. We ran three vision trials for each loading condition and used 30 selected cycles per trial. The [experimental results](#experimental-results) compare the two measurement methods against the theoretical inertia.

## Features

- Discover connected cameras and use your own compatible camera with imported calibration or a supported camera SDK.
- ArUco marker layout learning and central-hole-assisted disk center localization.
- Real-time twist-angle curve, 3D disk visualization and disk center position.
- Automatic stop at a target number of qualified complete cycles, or manual stop.
- Timestamped JSON experiments with CSV export and replay.
- Moment of inertia calculator with theoretical, vision-based and photogate-based results for disk, ring and steel-ball configurations.
- English and Simplified Chinese support.

## Quick start

1. Download the Trifilar Lab 1.0 portable Windows x64 archive from [Releases](https://github.com/sirikiki/TrifilarLab/releases).
2. Extract the entire archive to a writable directory. Keep the executable, `_internal`, `native`, and `THIRD_PARTY_LICENSES` together.
3. Double-click `Trifilar Lab.exe`.
4. Attach three ArUco markers (IDs 0, 1 and 2) to the lower disk, with a visible central hole and clear marker borders. Mount the camera rigidly at a slightly oblique angle and provide adequate lighting.
5. Open **Settings** and complete camera setup and experiment settings as described below. Click **Done** before opening the camera.
6. Choose **Open preview**. Confirm that the three markers can be detected, click **Learn marker layout**, and wait for the disk center to be located. With the disk stationary and at its equilibrium position, click **Set zero**.
7. Click **Start recording**, gently release the disk into torsional motion, and wait for the target cycles or use **Stop and measure**. Save the experiment to keep the JSON and CSV together.
8. Open **Inertia calculator**, enter independently measured dimensions and masses, then import the measured period. Repeat for the desired loading conditions. Photogate periods are entered separately.

A fresh installation starts with English selected. To switch languages, close the camera, save any open experiment, select **Settings → Language → Simplified Chinese → Done**.

## Build from source

The complete application source is available in [`source/`](source/), along with pinned Python dependencies and a Windows build script. See [BUILD.md](BUILD.md) to run from source or build the portable application.

## Camera setup and calibration

### 1. Position the camera and prepare the markers

Mount the camera on a rigid stand with a clear, slightly oblique view of the upper face of the suspended lower disk. Place three ArUco 4×4 markers (dictionary `DICT_4X4_50`, IDs 0, 1 and 2) flat on the disk. Keep all marker borders and the central hole visible throughout the pendulum's small-angle motion. Use sufficient, even lighting and prevent camera movement or contact with the pendulum.

<p align="center"><img src="README-assets/camera-setup.png" alt="Reference arrangement of the camera, tripod and three-marker trifilar pendulum disk" width="340"></p>

<p align="center"><em>Example camera and pendulum arrangement.</em></p>

### 2. Connect and configure your camera

In **Settings → Camera settings**, connect the camera by USB and click **Scan cameras**. Select the appropriate device from the list. Choose one of the following two workflows according to your camera.

| Button | What it does | When to use it |
| --- | --- | --- |
| **Import calibration** | Loads the intrinsic parameters, distortion coefficients and image resolution required for metric measurements. | Standard USB/UVC cameras, including compatible monocular and packed stereo cameras. |
| **Import camera SDK** | Loads supported manufacturer camera runtime libraries so Trifilar Lab can discover SDK devices and use their factory-calibrated RGB stream. | A supported vendor camera that exposes its calibration through its SDK. |

#### Option A — Ordinary USB/UVC camera

1. Connect your camera, click **Scan cameras**, and select its Windows camera entry (for example, *USB Camera*).
2. Click **Import calibration** and select a calibration file for this specific camera, lens and image resolution. A monocular `.npz` or `.json` must contain `K` (the 3 × 3 intrinsic matrix), `D` (OpenCV distortion coefficients), and `image_size` (`[width, height]` in pixels).
3. For a packed stereo camera, choose a compatible stereo NPZ containing the physical calibration parameters `K_left`, `D_left`, `K_right`, `D_right`, `R`, `T`, `image_size` and `units="m"`. The size refers to each eye. The camera must deliver a side-by-side stream with the same eye order as the calibration.
4. Confirm that the calibration was imported. Continue with exposure and experiment settings below.

Trifilar Lab uses pre-existing calibration data. Calibrate your camera in a suitable calibration application before measuring. For packed stereo rigs, [Stereo Motion Measurement](https://github.com/sirikiki/Stereo-Motion-Measurement) provides guided stereo calibration and compatible NPZ export.

#### Option B — Camera using a manufacturer SDK

1. Obtain the supported Windows x64 SDK for your device and extract it into a directory with its companion runtime DLLs. Install the manufacturer's device driver if required.
2. Connect your camera, click **Import camera SDK**, and select the SDK library. For the Orbbec SDK v1 adapter currently supported, select `OrbbecSDK.dll` from this directory, keeping its companion DLLs alongside it.
3. Click **Scan cameras** again and select the camera entry marked **(SDK)**. The SDK supplies the camera's factory RGB calibration, so a separate calibration-file import is unnecessary for this workflow.
4. Confirm that the SDK device is selected, then configure exposure and experiment settings. Click **Done** to save the camera selection and open **Open preview** when ready.

This interface supports the currently implemented SDK adapter. Cameras from other manufacturers can use the calibrated UVC workflow when they provide a compatible Windows video stream. Additional vendor SDK interfaces require a matching adapter.

### 3. Set exposure

Choose the exposure mode in **Camera settings → Exposure** before opening the preview.

| Mode | When to choose it |
| --- | --- |
| **Auto exposure** | Start here under stable lighting. The camera adjusts its exposure automatically. |
| **Camera settings** | Use the camera's existing exposure configuration, especially if you have already set it in the manufacturer's software or driver. |
| **Manual exposure** | Useful when auto exposure fluctuates or produces blurred markers. Set a driver-appropriate exposure value and check the live image. |

Aim for clearly visible black and white marker edges with minimal blur as the disk moves. Avoid saturating the reflective metal surface or allowing the black marker border to disappear in shadow. Shorter exposure can reduce motion blur when there is sufficient light. Manual units and permitted ranges depend on the camera driver. If a mode is rejected, choose **Camera settings**. Close the camera before making further changes.

### 4. Enter experiment settings

| Setting | What to enter |
| --- | --- |
| **Disk diameter** | The measured outside diameter of the suspended lower disk, in millimeters. |
| **Marker black border size** | The measured side length of the square ArUco marker's outer black border, in millimeters. Measure the printed marker, including its black border and excluding any surrounding white margin. |
| **Target valid cycles** | The number of complete accepted oscillation cycles to record before automatically stopping. For example, enter `30` to collect 30 valid cycles, or use `0` to finish manually. |
| **Language** | English or Simplified Chinese. |

Enter the actual dimensions of your apparatus and click **Done**. Open the preview, check marker detection, learn the marker layout, and set zero before starting a measurement. If the marker position or disk geometry changes, learn the layout again.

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

<p align="center"><img src="README-assets/calculator-results.png" alt="Completed inertia calculation with theoretical, vision and photogate results" width="1000"></p>

<p align="center"><em>Reference values from the original experiment, shown for illustration. Enter the actual values from your own apparatus.</em></p>

**Automatic calculation:** as soon as the required measurements are entered or a recorded period is imported, the calculator fills the corresponding inertia and error results.

<p align="center"><img src="README-assets/calculator-import.gif" alt="Import the current measured period and automatically calculate inertia and errors" width="1000"></p>

## Experimental results

The project report compares three repeated vision-based trials per loading configuration with conventional photogate measurements. Each vision trial used 30 selected cycles.

<p align="center"><img src="README-assets/period-comparison.png" alt="Vision and photogate period comparison" width="851"></p>

<p align="center"><img src="README-assets/inertia-error-comparison.png" alt="System inertia absolute percentage error relative to theoretical inertia" width="839"></p>

<table align="center">
  <thead>
    <tr><th>Configuration</th><th>Vision absolute error</th><th>Photogate absolute error</th></tr>
  </thead>
  <tbody>
    <tr><td>Empty disk</td><td align="right">0.080%</td><td align="right">1.207%</td></tr>
    <tr><td>Disk + ring</td><td align="right">0.107%</td><td align="right">1.349%</td></tr>
    <tr><td>Disk + 8 steel balls</td><td align="right">1.255%</td><td align="right">3.214%</td></tr>
  </tbody>
</table>

These percentages refer to total system inertia in the reported experiment. The results depend on the apparatus, dimensions, camera calibration, marker visibility and small-angle assumptions. Subtracting the empty-disk value to obtain a small added inertia can amplify relative uncertainty.

For the eight steel balls alone, the absolute percentage error was **10.847% with vision** and **19.600% with the photogate**. The theoretical inertia of the balls was about one eighth of the empty disk’s inertia. The difference between two measured system values therefore had a much larger relative error when expressed as a fraction of the load inertia.

## Data and limitations

- JSON recordings support replay and retain timestamped measurements, pose and cycle information. Companion CSV files are intended for independent analysis.
- Camera and layout calibration, user preferences and experiment data are local to the application. The clean distribution contains no historical recordings or developer calibration.
- Measurements depend on sufficient marker visibility, focus, illumination, camera geometry and a stable pendulum. Check the setup and inspect the recorded waveform before accepting a period.
- The inertia calculator accepts measured periods from experimental recordings and manually entered photogate or vision periods.
- The application implements the small-angle physical model and does not establish a universal accuracy specification for other apparatus or camera models.

## Experimental feedback

For issues with cycle selection or pose estimation, include the camera configuration, marker dimensions and a short recording with identifying details removed.

## Acknowledgements and licensing

- [OpenCV](https://opencv.org/) — image processing, ArUco detection and calibrated pose estimation.
- [NumPy](https://numpy.org/) and [SciPy](https://scipy.org/) — numerical processing and signal analysis.
- [Qt for Python / PySide6](https://doc.qt.io/qtforpython-6/) — desktop interface.
- [Orbbec SDK](https://github.com/orbbec/OrbbecSDK) — camera acquisition.
- [PyInstaller](https://pyinstaller.org/) — portable Windows packaging.

Developed with AI-assisted software coding and debugging, alongside hands-on experimental setup and measurement. Third-party components retain their respective licenses. See the bundled third-party notices. A separate project-wide license has not been selected.
