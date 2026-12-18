/* PostureAI background pose worker.
 * GPL-3.0 project component. MediaPipe Tasks Vision remains third-party software
 * under its own upstream license; see the project notices.
 */
let landmarker = null;
let lastTimestamp = 0;
let processing = false;

async function initialize() {
    const vision = await import("https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/+esm");
    const fileset = await vision.FilesetResolver.forVisionTasks(
        "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/wasm"
    );
    const modelAssetPath =
        "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task";

    try {
        landmarker = await vision.PoseLandmarker.createFromOptions(fileset, {
            baseOptions: { modelAssetPath, delegate: "GPU" },
            runningMode: "VIDEO",
            numPoses: 1,
            minPoseDetectionConfidence: 0.45,
            minPosePresenceConfidence: 0.45,
            minTrackingConfidence: 0.45
        });
        self.postMessage({ type: "ready", delegate: "GPU" });
    } catch (gpuError) {
        console.warn("[PostureAI Worker] GPU delegate unavailable; using CPU.", gpuError);
        landmarker = await vision.PoseLandmarker.createFromOptions(fileset, {
            baseOptions: { modelAssetPath, delegate: "CPU" },
            runningMode: "VIDEO",
            numPoses: 1,
            minPoseDetectionConfidence: 0.45,
            minPosePresenceConfidence: 0.45,
            minTrackingConfidence: 0.45
        });
        self.postMessage({ type: "ready", delegate: "CPU" });
    }
}

self.onmessage = function (event) {
    const message = event.data || {};
    if (message.type !== "frame" || !landmarker || processing || !message.bitmap) {
        if (message.bitmap && typeof message.bitmap.close === "function") message.bitmap.close();
        return;
    }

    processing = true;
    const bitmap = message.bitmap;
    try {
        const timestamp = Math.max(Number(message.timestamp) || 0, lastTimestamp + 1);
        lastTimestamp = timestamp;
        const inferenceStartedAt = performance.now();
        const result = landmarker.detectForVideo(bitmap, timestamp);
        const inferenceMs = performance.now() - inferenceStartedAt;
        const points = result.poseLandmarks && result.poseLandmarks.length
            ? result.poseLandmarks[0].map(function (point) {
                return {
                    x: point.x,
                    y: point.y,
                    z: point.z || 0,
                    visibility: point.visibility == null ? 1 : point.visibility
                };
            })
            : null;
        self.postMessage({ type: "result", landmarks: points, timestamp: timestamp, inferenceMs: inferenceMs });
    } catch (error) {
        self.postMessage({
            type: "error",
            message: error && error.message ? error.message : "Pose inference failed in the background worker."
        });
    } finally {
        if (bitmap && typeof bitmap.close === "function") bitmap.close();
        processing = false;
    }
};

initialize().catch(function (error) {
    self.postMessage({
        type: "error",
        message: error && error.message ? error.message : "Could not initialize the background pose engine."
    });
});
