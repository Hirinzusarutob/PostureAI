/*
 * PostureAI browser pose worker.
 * MediaPipe runs off the UI thread; camera frames never travel to Flask.
 * SPDX-License-Identifier: GPL-3.0-or-later
 * Copyright (C) 2026 PostureAI contributors
 */
const TASKS_VERSION = "0.10.14";
const TASKS_MODULE = `https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@${TASKS_VERSION}/vision_bundle.mjs`;
const WASM_ROOT = `https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@${TASKS_VERSION}/wasm`;
const MODEL_URL = "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task";

let landmarker = null;
let busy = false;
let lastTimestamp = 0;

async function initialize() {
    const vision = await import(TASKS_MODULE);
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
            const result = landmarker.detectForVideo(bitmap, now);
            const pose = result.landmarks && result.landmarks.length
                ? result.landmarks[0].map((point) => [
                    point.x, point.y, point.z || 0,
                    point.visibility === undefined ? 1 : point.visibility
                ])
                : [];
            self.postMessage({ type: "pose", landmarks: pose, timestamp: now });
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
