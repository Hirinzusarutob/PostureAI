/*
 * PostureAI browser pose worker.
 * MediaPipe runs off the UI thread; camera frames never travel to Flask.
 * Input frames are downscaled before inference and landmarks are smoothed.
 * SPDX-License-Identifier: GPL-3.0-or-later
 * Copyright (C) 2026 PostureAI contributors
 */
// MediaPipe's WASM runtime uses importScripts internally. It must therefore
// run in a classic worker, not a module worker.
const TASKS_VERSION = "0.10.36-rc.20260613";
const TASKS_SCRIPT = `https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@${TASKS_VERSION}/vision_bundle.js`;
const WASM_ROOT = `https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@${TASKS_VERSION}/wasm`;
const MODEL_URL = "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task";

let landmarker = null;
let busy = false;
let lastTimestamp = 0;
let landmarkFilters = [];
let lastPoseSeenAt = 0;

// One Euro filtering: suppresses small landmark jitter while increasing
// responsiveness automatically when a joint moves quickly.
function smoothingAlpha(cutoff, deltaSeconds) {
    const safeCutoff = Math.max(0.001, cutoff);
    const tau = 1 / (2 * Math.PI * safeCutoff);
    return 1 / (1 + tau / Math.max(0.001, deltaSeconds));
}

function filterCoordinate(value, state, key, timestampSeconds) {
    if (!state[key]) {
        state[key] = {
            raw: value,
            filtered: value,
            derivative: 0,
            timestamp: timestampSeconds
        };
        return value;
    }

    const point = state[key];
    const dt = Math.max(0.001, Math.min(0.1, timestampSeconds - point.timestamp));
    const rawDerivative = (value - point.raw) / dt;
    const derivativeAlpha = smoothingAlpha(1.0, dt);
    point.derivative += derivativeAlpha * (rawDerivative - point.derivative);

    // A higher base cutoff reduces visible follow-behind while retaining light jitter control.
    const adaptiveCutoff = Math.min(36, 14 + 0.35 * Math.abs(point.derivative));
    const alpha = smoothingAlpha(adaptiveCutoff, dt);
    point.filtered += alpha * (value - point.filtered);
    point.raw = value;
    point.timestamp = timestampSeconds;
    return point.filtered;
}

function smoothPose(rawLandmarks, timestampMs) {
    const timestampSeconds = timestampMs / 1000;
    if (!rawLandmarks || rawLandmarks.length < 33) {
        if (timestampMs - lastPoseSeenAt > 650) landmarkFilters = [];
        return [];
    }

    lastPoseSeenAt = timestampMs;
    return rawLandmarks.map((point, index) => {
        if (!landmarkFilters[index]) landmarkFilters[index] = {};
        const state = landmarkFilters[index];
        return [
            filterCoordinate(point[0], state, "x", timestampSeconds),
            filterCoordinate(point[1], state, "y", timestampSeconds),
            filterCoordinate(point[2], state, "z", timestampSeconds),
            point[3]
        ];
    });
}

async function initialize() {
    if (!self.Vision) {
        importScripts(TASKS_SCRIPT);
    }
    const vision = self.Vision;
    const fileset = await vision.FilesetResolver.forVisionTasks(WASM_ROOT);
    const options = {
        baseOptions: { modelAssetPath: MODEL_URL, delegate: "GPU" },
        runningMode: "VIDEO",
        numPoses: 1,
        minPoseDetectionConfidence: 0.5,
        minPosePresenceConfidence: 0.5,
        minTrackingConfidence: 0.5,
        outputSegmentationMasks: false
    };

    try {
        landmarker = await vision.PoseLandmarker.createFromOptions(fileset, options);
        self.postMessage({ type: "ready", delegate: "GPU" });
    } catch (gpuError) {
        options.baseOptions.delegate = "CPU";
        landmarker = await vision.PoseLandmarker.createFromOptions(fileset, options);
        self.postMessage({ type: "ready", delegate: "CPU" });
    }
}

self.onmessage = async (event) => {
    const message = event.data || {};

    if (message.type === "init") {
        try {
            await initialize();
        } catch (error) {
            self.postMessage({
                type: "fatal",
                message: error && error.message ? error.message : "Browser AI model could not load."
            });
        }
        return;
    }

    if (message.type === "frame" && landmarker && !busy) {
        busy = true;
        const bitmap = message.bitmap;
        try {
            const now = Math.max(performance.now(), lastTimestamp + 1);
            lastTimestamp = now;
            const inferenceStartedAt = performance.now();
            const result = landmarker.detectForVideo(bitmap, now);
            const inferenceMs = performance.now() - inferenceStartedAt;
            const rawPose = result.landmarks && result.landmarks.length
                ? result.landmarks[0].map((point) => [
                    point.x, point.y, point.z || 0,
                    point.visibility === undefined ? 1 : point.visibility
                ])
                : [];
            const pose = smoothPose(rawPose, now);
            self.postMessage({
                type: "pose",
                landmarks: pose,
                timestamp: now,
                inferenceMs: Number(inferenceMs.toFixed(1))
            });
        } catch (error) {
            self.postMessage({
                type: "frame-error",
                message: error && error.message ? error.message : "Pose inference failed."
            });
        } finally {
            if (bitmap && typeof bitmap.close === "function") bitmap.close();
            busy = false;
            self.postMessage({ type: "ready-for-frame" });
        }
    }
};

self.postMessage({ type: "worker-loaded" });
