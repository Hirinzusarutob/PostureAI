# 🏋️ PostureAI — Intelligent Exercise Posture Analysis System

[![Live Demo](https://img.shields.io/badge/Live-Demo-brightgreen)](https://postureai-1-bygd.onrender.com)

> Real-time AI-powered exercise posture analysis and correction using Computer Vision, MediaPipe, and Machine Learning.

**Live website:** https://postureai-1-bygd.onrender.com

[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-blue?logo=python&logoColor=white)](https://python.org)
[![Flask](https://img.shields.io/badge/Flask-3.0-green?logo=flask)](https://flask.palletsprojects.com)
[![MediaPipe](https://img.shields.io/badge/MediaPipe-Pose-orange?logo=google)](https://mediapipe.dev)
[![CI](https://github.com/Hirinzusarutob/PostureAI/actions/workflows/ci.yml/badge.svg)](https://github.com/Hirinzusarutob/PostureAI/actions/workflows/ci.yml)
[![License: GPL-3.0-only](https://img.shields.io/badge/License-GPL--3.0--only-blue.svg)](LICENSE)

---

## 📸 Features

- **🎯 Real-time Pose Detection** — MediaPipe tracks 33 body landmarks at 30 FPS
- **📐 Joint Angle Analysis** — Precise biomechanical angle computation for every rep
- **💬 Instant Feedback** — Color-coded overlay shows correct / incorrect posture live
- **🔢 Auto Rep Counter** — Counts repetitions automatically from movement patterns
- **📊 Form Score** — Real-time percentage score for exercise form quality
- **🤖 ML Classification** — Trained Random Forest / SVM models for posture classification
- **🌐 Web Interface** — Beautiful browser-based dashboard with live video
- **🖥️ Desktop Mode** — Standalone OpenCV window for power users

---

## 🎥 Live Camera & Workout Flow

- Click **Start Camera** to request browser webcam access and initialize the server-side MediaPipe Pose model on Render.
- The live webcam preview remains visible while MediaPipe initializes; processed frames then display the detected 33-point body skeleton and exercise feedback.
- Start Workout begins with a 3-second ready countdown, then tracks exercise repetitions and elapsed workout time.
- **Stop Workout** ends and saves the session. **Reset Workout** clears the current session and counters without saving it.
- Pause and Resume remain available during an active workout. All 15 exercise analyzers are retained.

## 🏃 Supported Exercises

PostureAI currently includes **15 exercise analyzers**: five dedicated analyzers and ten additional rule-based MediaPipe analyzers.

| **Exercise** | **Key Joints / Movement Analyzed** | **Feedback** |
|---|---|---|
| **Squat** | Knee angle, hip angle, back alignment | Squat depth, back rounding, knee symmetry |
| **Push-up** | Elbow angle, shoulder-to-hip body alignment | Push-up depth, hip sag/pike, body form |
| **Bicep Curl** | Elbow angle, shoulder movement | Swing detection, controlled range of motion |
| **Lunge** | Front knee angle, torso alignment | Knee tracking, upright torso, lunge depth |
| **Shoulder Press** | Elbow extension, shoulder symmetry | Full extension, balanced shoulder alignment |
| **Jumping Jacks** | Arm and leg position, shoulder and hip movement | Coordinated arm/leg movement and full range |
| **Plank** | Shoulder, hip and ankle alignment; body line | Hip sag/pike and maintaining a straight body line |
| **Deadlift** | Hip hinge, knee angle, torso alignment | Hip-hinge technique, neutral back, avoiding an excessive squat |
| **Lateral Raises** | Shoulder/arm angle, left-right symmetry | Raise arms evenly, control the lift, avoid shrugging |
| **Glute Bridge** | Hip extension and body alignment | Glute engagement, hip lift, avoiding back over-arching |
| **Mountain Climbers** | Hip and knee position, alternating knee drive | Alternate knees while keeping shoulders over wrists |
| **Calf Raises** | Ankle and heel movement | Controlled heel lift and balanced movement |
| **Front Raises** | Shoulder and arm movement | Controlled forward arm lift and shoulder positioning |
| **Triceps Extension** | Elbow angle and upper-arm position | Controlled elbow extension and stable upper arms |
| **Side Lunges** | Hip and knee movement, lateral leg position | Lateral depth, knee tracking and balanced form |


---

## 🚀 Quick Start

### Prerequisites

- **Python 3.9 – 3.12** installed ([download here](https://python.org/downloads/))
  - Windows: ✅ Check **"Add Python to PATH"** during installation
  - macOS: use `brew install python` or the official installer
  - Linux: use your package manager, e.g. `sudo apt install python3 python3-venv`
- **Webcam** connected to your computer
- **Git** installed

### 1 · Clone

```bash
git clone https://github.com/Hirinzusarutob/PostureAI.git
cd PostureAI
```

### 2 · Launch

| Platform | Command |
|---|---|
| **Windows** | Double-click `START.bat` **or** run it in a terminal |
| **macOS / Linux** | `bash start.sh` |

The launcher will automatically:
1. ✅ Create a Python virtual environment
2. ✅ Install all packages from `requirements.txt`
3. ✅ Train ML models (first run only, ~30 s)
4. ✅ Run a system diagnostic
5. ✅ Open your browser to **http://localhost:5000**

---

## 📁 Project Structure

```
PostureAI/
├── config.py                    # Central configuration & thresholds
├── main_app.py                  # Standalone OpenCV desktop app
├── web_app.py                   # Flask web application
├── data_collector.py            # Training data collection tool
├── train_model.py               # ML model training pipeline
├── check_system.py              # Full system diagnostic (13 checks)
├── test_system.py               # Automated test suite
├── verify_setup.py              # Quick dependency check
├── requirements.txt             # Python dependencies
├── START.bat                    # One-click launcher (auto-setup)
├── STOP.bat                     # Graceful shutdown
├── run.bat                      # Interactive menu
│
├── utils/
│   ├── pose_detector.py         # MediaPipe Pose wrapper
│   ├── angle_calculator.py      # Joint angle mathematics
│   └── feedback_generator.py    # Visual & text feedback engine
│
├── exercises/
│   ├── squat_analyzer.py        # Squat posture analysis
│   ├── pushup_analyzer.py       # Push-up posture analysis
│   ├── bicep_curl_analyzer.py   # Bicep curl posture analysis
│   ├── lunge_analyzer.py        # Lunge posture analysis
│   └── shoulder_press_analyzer.py # Shoulder press analysis
│
├── models/                      # Pre-trained ML model files (.pkl)
│
├── data/
│   ├── collected/               # Raw pose data CSVs
│   └── processed/               # Synthetic training data
│
├── templates/                   # Flask HTML templates
│   ├── index.html               # Home page with exercise selection
│   ├── exercise.html            # Live analysis dashboard
│   └── history.html             # Workout history (coming soon)
│
└── static/
    ├── css/style.css             # Premium dark theme UI
    └── js/main.js                # Dashboard real-time updates
```

---

## 🔧 Manual Setup

If you prefer to set things up yourself:

```bash
# ── 1. Create & activate a virtual environment ──────────────────────────────

[![Live Demo](https://img.shields.io/badge/Live-Demo-brightgreen)](https://postureai-1-bygd.onrender.com)
python -m venv venv

# Windows

[![Live Demo](https://img.shields.io/badge/Live-Demo-brightgreen)](https://postureai-1-bygd.onrender.com)
venv\Scripts\activate

# macOS / Linux

[![Live Demo](https://img.shields.io/badge/Live-Demo-brightgreen)](https://postureai-1-bygd.onrender.com)
source venv/bin/activate

# ── 2. Install dependencies ──────────────────────────────────────────────────

[![Live Demo](https://img.shields.io/badge/Live-Demo-brightgreen)](https://postureai-1-bygd.onrender.com)
pip install -r requirements.txt

# ── 3. Train ML models (one-time, ~30 seconds) ──────────────────────────────

[![Live Demo](https://img.shields.io/badge/Live-Demo-brightgreen)](https://postureai-1-bygd.onrender.com)
python train_model.py
# Select option 2 → "Train all exercises"

[![Live Demo](https://img.shields.io/badge/Live-Demo-brightgreen)](https://postureai-1-bygd.onrender.com)

# ── 4. Verify the installation ───────────────────────────────────────────────

[![Live Demo](https://img.shields.io/badge/Live-Demo-brightgreen)](https://postureai-1-bygd.onrender.com)
python check_system.py

# ── 5. Run ───────────────────────────────────────────────────────────────────

[![Live Demo](https://img.shields.io/badge/Live-Demo-brightgreen)](https://postureai-1-bygd.onrender.com)
python web_app.py          # web interface → http://localhost:5000
# or

[![Live Demo](https://img.shields.io/badge/Live-Demo-brightgreen)](https://postureai-1-bygd.onrender.com)
python main_app.py         # standalone OpenCV desktop window
```

### GPU / CPU note

MediaPipe runs on **CPU by default** — no GPU or CUDA setup is required.
If you have a machine with a supported GPU and want to experiment with
`model_complexity=2` (heavy model), see the `MODEL_COMPLEXITY` setting in
`config.py`.

---

## 📱 Installable Web App and Android

- The website includes a web app manifest and service worker for browser installation and caching of selected static assets.
- An Android app wrapper is included in `android-app/` and loads the hosted website at the Live Demo URL.
- An internet connection is required for the Android wrapper to load the hosted application. The service worker does **not** make the complete application available offline.

To work with the Android project, install Node.js and Android Studio, then follow the Capacitor/Android build workflow for the project.

---

## 🖥️ Desktop App (OpenCV)

```bash
python main_app.py
```

### Keyboard Controls

| Key | Action |
|:---:|---|
| `1` | Switch to Squat |
| `2` | Switch to Push-up |
| `3` | Switch to Bicep Curl |
| `4` | Switch to Lunge |
| `5` | Switch to Shoulder Press |
| `R` | Reset rep counter |
| `Q` / `ESC` | Quit |

---

## 🧪 System Tools

| Script | Purpose |
|---|---|
| `START.bat` | **One-click launcher** — auto-setup + run |
| `STOP.bat` | Gracefully stop the running app |
| `run.bat` | Interactive menu for all tools |
| `check_system.py` | Full diagnostic (13 automated checks) |
| `test_system.py` | Run automated test suite |
| `data_collector.py` | Collect training data with webcam |
| `train_model.py` | Train/retrain ML models |

---

## 🛠️ Technology Stack

| Component | Technology |
|---|---|
| **Pose Detection** | MediaPipe Pose (33 landmarks) |
| **Computer Vision** | OpenCV |
| **Web Framework** | Flask |
| **ML Models** | Scikit-learn (Random Forest, SVM, Gradient Boosting) |
| **Data Processing** | NumPy, Pandas |
| **Visualization** | Matplotlib, Seaborn |
| **Frontend** | HTML5, CSS3, Vanilla JavaScript |
| **Voice Feedback** | pyttsx3 (optional) |

---

## 📋 System Requirements

| | Minimum |
|---|---|
| **OS** | Windows 10/11, macOS 12+, Ubuntu 20.04+ |
| **Python** | 3.9 – 3.12 (3.10 recommended) |
| **RAM** | 4 GB |
| **Webcam** | Any USB or built-in camera |
| **Browser** | Chrome, Firefox, or Edge (for web app) |

> **Note:** No GPU or CUDA is required. MediaPipe performs all pose estimation on CPU.

---

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/my-feature`
3. Commit changes: `git commit -m "Add my feature"`
4. Push to branch: `git push origin feature/my-feature`
5. Open a Pull Request

---

## 📄 License

Copyright (C) 2026 PostureAI

Modified: 17 December 2026.

This project is licensed under the GNU General Public License, version 3 only (GPL-3.0-only). See [LICENSE](LICENSE) for the complete license text.

This software is provided WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See Section 15 of the GNU GPL.

Third-party components retain their respective licenses and notices.

---

## 🙏 Acknowledgments

- [MediaPipe](https://mediapipe.dev/) by Google for pose estimation
- [OpenCV](https://opencv.org/) for computer vision
- [Scikit-learn](https://scikit-learn.org/) for machine learning
- [Flask](https://flask.palletsprojects.com/) for the web framework

---

<p align="center">
  <b>Built with ❤️ for fitness enthusiasts who want perfect form</b><br>
  <i>Intelligent Computer Vision System for Exercise Posture Analysis and Correction</i>
</p>

## Live Demo

Visit the deployed PostureAI website:

https://postureai-1-bygd.onrender.com

