
/* ============================================================
   POSTUREAI - BROWSER CAMERA ENGINE
   The browser owns the webcam and runs MediaPipe locally.
   Flask receives lightweight landmarks for exercise scoring; JPEG processing remains a fallback.
   ============================================================ */

(function () {
    "use strict";

    const video = document.getElementById("cameraVideo");
    const previewVideo = document.getElementById("cameraPreviewVideo");
    const overlay = document.getElementById("cameraOverlay");
    const poseCanvas = document.getElementById("cameraPoseCanvas");
    const poseContext = poseCanvas ? poseCanvas.getContext("2d", { alpha: true, desynchronized: true }) : null;
    const startButton = document.getElementById("startCameraBtn");
    const stopButton = document.getElementById("stopCameraBtn");
    const placeholder = document.getElementById("cameraPlaceholder");
    const statusText = document.getElementById("cameraStatusText");
    const statusPanel = document.getElementById("cameraStatus");
    const footerInfo = document.getElementById("cameraFooterInfo");

    if (!video || !previewVideo || !overlay || !startButton || !stopButton) {
        console.error("PostureAI camera elements are missing.");
        return;
    }

    let mediaStream = null;
    let captureCanvas = document.createElement("canvas");
    let captureContext = captureCanvas.getContext("2d", { willReadFrequently: true });

    let captureTimer = null;
    let cameraHealthTimer = null;
    let lastVideoTime = -1;
    let stalledVideoChecks = 0;
    let isCameraRunning = false;
    let isSendingFrame = false;
    let isSendingLandmarks = false;
    let localPoseLandmarker = null;
    let localPoseWorker = null;
    let localPoseWorkerReady = false;
    let localPoseWorkerBusy = false;
    let localPoseWorkerFailed = false;
    let localFrameTransferFailures = 0;
    let localPoseEnabled = false;
    let localPoseAnimationFrame = null;
    // Render the skeleton on every display frame, independently of slower AI detections.
    let poseRenderAnimationFrame = null;
    let targetPoseLandmarks = null;
    let renderedPoseLandmarks = null;
    let lastPoseTargetAt = 0;
    let lastPoseRenderAt = 0;
    const POSE_SMOOTHING_TIME_MS = 38;
    const POSE_LOSS_GRACE_MS = 220;
    let lastLocalVideoTime = -1;
    let lastLocalInferenceAt = 0;
    // Keep the webcam preview independent; adapt pose inference from 20 to 60 FPS based on measured device speed.
    let LOCAL_INFERENCE_INTERVAL_MS = 33;
    let LOCAL_FRAME_WIDTH = 480;
    let LOCAL_FRAME_HEIGHT = 360;
    let performanceFastSamples = 0;
    let performanceSlowSamples = 0;
    let lastInferenceCompletedAt = 0;
    let measuredAiFps = 0;
    let lastPerformanceLogAt = 0;
    let lastLandmarkUploadAt = 0;
    let lastNoPoseUploadAt = 0;
    let lastTaskTimestamp = 0;
    let lastLocalStatusAt = 0;
    let lastLocalPoseSeen = null;
    let activeRequestController = null;
    let sessionNumber = 0;
    window.postureAIMediaPipeReady = false;
    let previousObjectURL = null;
    let lastErrorMessage = "";

    const FRAME_INTERVAL = 700;
    const FRAME_REQUEST_TIMEOUT = 90000;
    let MAX_FRAME_WIDTH = 960;
    const MIN_FRAME_WIDTH = 320;
    const MAX_RETRY_DELAY = 8000;
    let retryDelay = FRAME_INTERVAL;
    const JPEG_QUALITY = 0.82;

    // Estimate webcam lighting from a sparse sample. This is advisory only:
    // never block frame upload because a room is dim or a camera is overexposed.
    function getLightingAdvice() {
        try {
            if (!captureCanvas.width || !captureCanvas.height || !captureContext) {
                return "";
            }
            const pixels = captureContext.getImageData(
                0, 0, captureCanvas.width, captureCanvas.height
            ).data;
            let total = 0;
            let samples = 0;
            for (let i = 0; i < pixels.length; i += 4 * 16) {
                total += 0.2126 * pixels[i] +
                         0.7152 * pixels[i + 1] +
                         0.0722 * pixels[i + 2];
                samples++;
            }
            if (!samples) return "";
            const brightness = total / samples;
            if (brightness < 48) {
                return " Lighting is very low - turn on a room light and face it.";
            }
            if (brightness > 225) {
                return " Image is overexposed - reduce direct light behind you.";
            }
        } catch (ignored) {
            // Lighting diagnostics must never interrupt camera analysis.
        }
        return "";
    }

    function getCsrfToken() {
        const element = document.querySelector(
            'meta[name="csrf-token"]'
        );

        return element ? element.getAttribute("content") : "";
    }

    function setStatus(message, state) {
        if (statusText) {
            statusText.textContent = message;
        }

        if (statusPanel) {
            statusPanel.dataset.state = state || "idle";
        }

        if (footerInfo) {
            const icons = {
                idle: "fa-camera",
                loading: "fa-spinner fa-spin",
                live: "fa-circle",
                error: "fa-triangle-exclamation",
                stopped: "fa-camera"
            };

            const icon = icons[state] || icons.idle;

            footerInfo.innerHTML =
                '<i class="fas ' + icon + '"></i> ' +
                message.replace(/[<>&"]/g, "");
        }

        console.log("[PostureAI Camera]", message);
    }

    function showCameraError(message) {
        lastErrorMessage = message;
        setStatus(message, "error");

        if (placeholder) {
            placeholder.hidden = false;
            placeholder.innerHTML =
                '<div class="camera-placeholder-icon">' +
                    '<i class="fas fa-triangle-exclamation"></i>' +
                '</div>' +
                '<h3>Camera Unavailable</h3>' +
                '<p></p>';

            const paragraph = placeholder.querySelector("p");
            if (paragraph) {
                paragraph.textContent = message;
            }
        }
    }

    function clearPreviousOverlay() {
        overlay.removeAttribute("src");
        overlay.hidden = true;
        overlay.style.display = "none";
        if (poseCanvas && poseContext) {
            poseContext.clearRect(0, 0, poseCanvas.width, poseCanvas.height);
            poseCanvas.hidden = true;
        }
        previewVideo.hidden = false;
        previewVideo.style.display = "block";
        video.hidden = false;
        video.style.display = "block";

        if (previousObjectURL) {
            URL.revokeObjectURL(previousObjectURL);
            previousObjectURL = null;
        }
    }

    function stopCaptureLoop() {
        if (captureTimer !== null) {
            clearTimeout(captureTimer);
            captureTimer = null;
        }

        isSendingFrame = false;
    }

    function startCameraHealthMonitor(currentSession) {
        if (cameraHealthTimer !== null) {
            clearInterval(cameraHealthTimer);
        }

        lastVideoTime = -1;
        stalledVideoChecks = 0;

        cameraHealthTimer = setInterval(function () {
            if (
                !isCameraRunning ||
                currentSession !== sessionNumber
            ) {
                clearInterval(cameraHealthTimer);
                cameraHealthTimer = null;
                return;
            }

            // Avoid false warnings when the page is in the background.
            if (document.hidden) {
                lastVideoTime = -1;
                stalledVideoChecks = 0;
                return;
            }

            const videoReady =
                video.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA &&
                video.videoWidth > 0 &&
                video.videoHeight > 0;

            if (!videoReady) {
                stalledVideoChecks++;
            } else if (
                lastVideoTime >= 0 &&
                video.currentTime <= lastVideoTime + 0.001
            ) {
                stalledVideoChecks++;
            } else {
                stalledVideoChecks = 0;
            }

            lastVideoTime = video.currentTime;

            if (stalledVideoChecks >= 4) {
                console.warn("[PostureAI Camera] Video feed stalled; attempting recovery.");
                stalledVideoChecks = 0;

                // A temporary browser/device pause must not end the session.
                setStatus("Webcam is connected - recovering video feed...", "loading");
                const activeTrack = mediaStream && mediaStream.getVideoTracks()[0];
                if (activeTrack && activeTrack.readyState === "live") {
                    try {
                        const playResult = video.play();
                        if (playResult && typeof playResult.catch === "function") {
                            playResult.catch(function () {});
                        }
                    } catch (ignored) {}
                }
            }
        }, 2000);
    }

    function stopCamera() {
        sessionNumber++;
        stopLocalPoseLoop();
        isCameraRunning = false;
        window.postureAIMediaPipeReady = false;

        // Cancel any in-flight server request when the user explicitly stops.
        if (activeRequestController) {
            activeRequestController.abort();
            activeRequestController = null;
        }

        stopCaptureLoop();

        if (cameraHealthTimer !== null) {
            clearInterval(cameraHealthTimer);
            cameraHealthTimer = null;
        }

        lastVideoTime = -1;
        stalledVideoChecks = 0;

        if (mediaStream) {
            mediaStream.getTracks().forEach(function (track) {
                track.stop();
            });

            mediaStream = null;
        }

        video.pause();
        video.srcObject = null;
        previewVideo.pause();
        previewVideo.srcObject = null;

        clearPreviousOverlay();

        if (placeholder) {
            placeholder.hidden = false;
            placeholder.innerHTML =
                '<div class="camera-placeholder-icon">' +
                    '<i class="fas fa-camera"></i>' +
                '</div>' +
                '<h3>Camera Not Started</h3>' +
                '<p>Click Start Camera and allow browser camera permission.</p>';
        }

        startButton.disabled = false;
        stopButton.disabled = true;

        setStatus("Camera is stopped", "stopped");
    }

    function getCameraErrorMessage(error) {
        if (!error) {
            return "An unknown camera error occurred.";
        }

        switch (error.name) {
            case "NotAllowedError":
            case "PermissionDeniedError":
                return "Camera permission was denied. Allow camera access in your browser site settings and try again.";

            case "NotFoundError":
            case "DevicesNotFoundError":
                return "No webcam was found. Connect a camera and try again.";

            case "NotReadableError":
            case "TrackStartError":
                return "The webcam may be in use by another application. Close other camera apps and retry.";

            case "OverconstrainedError":
                return "The webcam cannot provide the requested video settings. Try another camera.";

            case "SecurityError":
                return "Camera access is blocked by browser security settings. Use HTTPS or localhost.";

            default:
                return error.message || "Unable to start the webcam.";
        }
    }

    async function processFrame(currentSession) {
        // Browser-side MediaPipe owns inference when enabled. Never start the
        // legacy JPEG -> Flask -> JPEG pipeline in that mode.
        if (localPoseEnabled || localPoseLandmarker) {
            return;
        }

        if (
            document.hidden ||
            !isCameraRunning ||
            currentSession !== sessionNumber ||
            !mediaStream ||
            isSendingFrame
        ) {
            return;
        }

        if (
            video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA ||
            !video.videoWidth ||
            !video.videoHeight
        ) {
            scheduleNextFrame(currentSession);
            return;
        }

        if (!captureContext) {
            console.error("[PostureAI Camera] Canvas context is unavailable.");
            setStatus("Webcam is on - browser frame capture is temporarily unavailable.", "loading");
            scheduleNextFrame(currentSession, MAX_RETRY_DELAY);
            return;
        }

        // The physical webcam is browser-owned. A missing/expired CSRF token
        // must pause only server analysis, never prevent the webcam preview.
        if (!getCsrfToken()) {
            setStatus("Webcam is on - reconnecting securely to posture analysis...", "loading");
            scheduleNextFrame(currentSession, MAX_RETRY_DELAY);
            return;
        }

        isSendingFrame = true;
        let requestController = null;
        let requestTimeout = null;

        try {
            const originalWidth = video.videoWidth;
            const originalHeight = video.videoHeight;

            const scale = Math.min(
                1,
                MAX_FRAME_WIDTH / originalWidth
            );

            const width = Math.max(
                1,
                Math.round(originalWidth * scale)
            );

            const height = Math.max(
                1,
                Math.round(originalHeight * scale)
            );

            captureCanvas.width = width;
            captureCanvas.height = height;

            captureContext.drawImage(
                video,
                0,
                0,
                width,
                height
            );
            const lightingAdvice = getLightingAdvice();

            const blob = await new Promise(function (resolve) {
                captureCanvas.toBlob(
                    resolve,
                    "image/jpeg",
                    JPEG_QUALITY
                );
            });

            if (!blob) {
                throw new Error("Could not capture a webcam frame.");
            }

            if (
                !isCameraRunning ||
                currentSession !== sessionNumber
            ) {
                return;
            }

            requestController = new AbortController();
            activeRequestController = requestController;

            requestTimeout = setTimeout(function () {
                requestController.abort();
            }, FRAME_REQUEST_TIMEOUT);

            const response = await fetch("/camera_frame", {
                method: "POST",
                credentials: "same-origin",
                cache: "no-store",
                signal: requestController.signal,
                headers: {
                    "Content-Type": "image/jpeg",
                    "X-CSRFToken": getCsrfToken()
                },
                body: blob
            });

            if (!response.ok) {
                let message = "Server could not process the camera frame.";

                try {
                    const data = await response.json();
                    if (data && data.message) {
                        message = data.message;
                    }
                } catch (ignored) {}

                const frameError = new Error(message);
                frameError.status = response.status;

                if (response.status === 403) {
                    frameError.message =
                        "Camera workspace access expired. Reload the exercise page.";
                } else if (response.status === 409) {
                    frameError.message =
                        "Camera workspace conflict. Reload the exercise page.";
                } else if (response.status === 413) {
                    frameError.message =
                        "Camera frame is too large. Reduce camera resolution.";
                }

                throw frameError;
            }

            const contentType =
                response.headers.get("content-type") || "";

            if (!contentType.includes("image/jpeg")) {
                throw new Error(
                    "The analysis server returned an unexpected response."
                );
            }

            const analysisState = response.headers.get("X-PostureAI-Analysis");
            const poseState = response.headers.get("X-PostureAI-Pose");
            const jointCount = response.headers.get("X-PostureAI-Joints");
            const framingState = response.headers.get("X-PostureAI-Framing") || "unknown";
            const resultBlob = await response.blob();

            if (
                !isCameraRunning ||
                currentSession !== sessionNumber
            ) {
                return;
            }

            const newURL = URL.createObjectURL(resultBlob);

            const oldURL = previousObjectURL;
            previousObjectURL = newURL;

            // The server response is the complete annotated camera frame.
            // Show it as the primary feed rather than relying on two stacked
            // video/image layers, which can be hidden by browser layout CSS.
            overlay.src = newURL;
            overlay.hidden = false;
            overlay.style.display = "block";
            previewVideo.hidden = true;
            previewVideo.style.display = "none";

            if (oldURL) {
                URL.revokeObjectURL(oldURL);
            }

            retryDelay = FRAME_INTERVAL;
            if (analysisState === "temporarily-unavailable") {
                setStatus("Webcam active - AI processing failed on this frame; retrying...", "loading");
                retryDelay = Math.min(MAX_RETRY_DELAY, Math.max(FRAME_INTERVAL, retryDelay * 2));
            } else if (poseState === "not-detected") {
                retryDelay = FRAME_INTERVAL;
                setStatus(
                    "AI is running - stand 2-3 metres away and keep your full body, including feet, inside the frame." + lightingAdvice,
                    "loading"
                );
            } else if (poseState === "detected") {
                retryDelay = FRAME_INTERVAL;
                const detectedCount = Number.parseInt(jointCount || "0", 10);
                const framingMessages = {
                    "side-cut": " Move slightly back or reposition so both sides of your body fit.",
                    "top-cut": " Move the camera farther back or lower it to include your head.",
                    "feet-cut": " Move farther back so both feet are visible.",
                    "too-close": " Move farther from the camera for full-body tracking."
                };
                const framingAdvice = framingMessages[framingState] || "";
                setStatus(
                    (Number.isFinite(detectedCount) && detectedCount > 0
                        ? "AI tracking active - " + detectedCount + "/33 body joints drawn."
                        : "AI tracking active - body detected; rendering joints...") +
                    framingAdvice + lightingAdvice,
                    framingState === "good" ? "live" : "loading"
                );
            } else {
                retryDelay = FRAME_INTERVAL;
                setStatus("Camera active - waiting for AI tracking response...", "loading");
            }
            lastErrorMessage = "";

        } catch (error) {
            if (
                isCameraRunning &&
                currentSession === sessionNumber
            ) {
                console.error("Camera frame error:", error);

                if (error.status === 413) {
                    // Adaptively reduce frame size instead of shutting down the webcam.
                    MAX_FRAME_WIDTH = Math.max(
                        MIN_FRAME_WIDTH,
                        Math.floor(MAX_FRAME_WIDTH * 0.75)
                    );
                    setStatus("Webcam is on - optimizing frame size and retrying...", "loading");
                } else if (error.status === 401) {
                    // Authentication needs a fresh login; keep the local stream alive.
                    setStatus("Webcam is on - sign-in required to resume AI analysis.", "loading");
                } else if (error.status === 403 || error.status === 409) {
                    setStatus("Webcam is on - reconnecting to the analysis workspace...", "loading");
                } else if (error.name === "AbortError") {
                    setStatus("Webcam is on - analysis timed out; retrying automatically...", "loading");
                } else {
                    setStatus("Webcam is on - temporary analysis/network issue; retrying automatically...", "loading");
                }

                retryDelay = Math.min(
                    MAX_RETRY_DELAY,
                    Math.max(FRAME_INTERVAL, retryDelay * 2)
                );
            }

        } finally {
            if (requestTimeout !== null) {
                clearTimeout(requestTimeout);
            }
            if (activeRequestController === requestController) {
                activeRequestController = null;
            }
            // An older request must not modify a newer camera session.
            if (currentSession === sessionNumber) {
                isSendingFrame = false;
            }

            if (
                isCameraRunning &&
                currentSession === sessionNumber &&
                !lastErrorMessage
            ) {
                scheduleNextFrame(currentSession);
            }
        }
    }

    function scheduleNextFrame(currentSession, delay) {
        // The timer is exclusively for the server-side fallback pipeline.
        if (
            localPoseEnabled ||
            localPoseLandmarker ||
            document.hidden ||
            !isCameraRunning ||
            currentSession !== sessionNumber ||
            captureTimer !== null
        ) {
            return;
        }

        captureTimer = setTimeout(function () {
            captureTimer = null;
            processFrame(currentSession);
        }, Number.isFinite(delay) ? Math.max(0, delay) : retryDelay);
    }

    async function reconnectCameraTrack(currentSession) {
        if (!isCameraRunning || currentSession !== sessionNumber) return;

        const previousStream = mediaStream;
        try {
            // Use the same conservative settings as initial startup so
            // recovery does not reintroduce the high-resolution driver issue.
            const replacementStream = await navigator.mediaDevices.getUserMedia({
                audio: false,
                video: {
                    facingMode: { ideal: "user" },
                    width: { ideal: 640 },
                    height: { ideal: 480 },
                    frameRate: { ideal: 60, max: 60 }
                }
            });

            if (!isCameraRunning || currentSession !== sessionNumber) {
                replacementStream.getTracks().forEach(track => track.stop());
                return;
            }

            mediaStream = replacementStream;
            video.srcObject = replacementStream;
            previewVideo.srcObject = new MediaStream(replacementStream.getVideoTracks());
            await Promise.all([video.play(), previewVideo.play()]);
            await Promise.all([waitForVideoReady(10000), waitForPreviewReady(10000)]);

            if (previousStream && previousStream !== replacementStream) {
                previousStream.getTracks().forEach(track => track.stop());
            }

            retryDelay = FRAME_INTERVAL;
            stalledVideoChecks = 0;
            setStatus("Webcam reconnected - restarting AI analysis...", "loading");
            scheduleNextFrame(currentSession);
        } catch (error) {
            console.warn("[PostureAI Camera] Automatic camera reconnection failed:", error.name);
            setStatus("Webcam reconnect is waiting - check browser camera permission/device.", "loading");

            if (isCameraRunning && currentSession === sessionNumber) {
                setTimeout(function () {
                    reconnectCameraTrack(currentSession);
                }, Math.min(MAX_RETRY_DELAY, Math.max(2000, retryDelay)));
            }
        }
    }

    function waitForPreviewReady(timeoutMs) {
        return new Promise(function (resolve, reject) {
            if (previewVideo.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA &&
                previewVideo.videoWidth > 0 && previewVideo.videoHeight > 0) return resolve();
            let settled = false;
            const finish = function (error) {
                if (settled) return;
                settled = true;
                clearTimeout(timer);
                previewVideo.removeEventListener("loadedmetadata", onReady);
                previewVideo.removeEventListener("loadeddata", onReady);
                previewVideo.removeEventListener("canplay", onReady);
                if (error) reject(error); else resolve();
            };
            const onReady = function () {
                if (previewVideo.videoWidth > 0 && previewVideo.videoHeight > 0 &&
                    previewVideo.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA) finish();
            };
            const timer = setTimeout(function () {
                finish(new Error("The webcam preview did not receive video frames."));
            }, timeoutMs);
            previewVideo.addEventListener("loadedmetadata", onReady);
            previewVideo.addEventListener("loadeddata", onReady);
            previewVideo.addEventListener("canplay", onReady);
        });
    }

    function waitForVideoReady(timeoutMs) {
        return new Promise(function (resolve, reject) {
            if (video.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA &&
                video.videoWidth > 0 && video.videoHeight > 0) {
                resolve();
                return;
            }

            let settled = false;
            const finish = function (error) {
                if (settled) return;
                settled = true;
                clearTimeout(timer);
                video.removeEventListener("loadedmetadata", onReady);
                video.removeEventListener("loadeddata", onReady);
                video.removeEventListener("canplay", onReady);
                if (error) reject(error);
                else resolve();
            };
            const onReady = function () {
                if (video.videoWidth > 0 && video.videoHeight > 0 &&
                    video.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA) {
                    finish();
                }
            };
            const timer = setTimeout(function () {
                finish(new Error("The webcam connected but did not deliver video frames. Check the camera shutter, privacy key, or Windows camera app."));
            }, timeoutMs);

            video.addEventListener("loadedmetadata", onReady);
            video.addEventListener("loadeddata", onReady);
            video.addEventListener("canplay", onReady);
        });
    }

    const POSE_CONNECTIONS = [
        [0,1],[1,2],[2,3],[3,7],[0,4],[4,5],[5,6],[6,8],
        [9,10],[11,12],[11,13],[13,15],[15,17],[15,19],[15,21],
        [17,19],[12,14],[14,16],[16,18],[16,20],[16,22],[18,20],
        [11,23],[12,24],[23,24],[23,25],[25,27],[27,29],[29,31],
        [27,31],[24,26],[26,28],[28,30],[30,32],[28,32]
    ];

    function updateAdaptivePosePerformance(inferenceMs) {
        if (!Number.isFinite(inferenceMs) || inferenceMs <= 0) return;

        const completedAt = performance.now();
        if (lastInferenceCompletedAt > 0) {
            const gap = completedAt - lastInferenceCompletedAt;
            if (gap > 0 && gap < 2000) measuredAiFps = 1000 / gap;
        }
        lastInferenceCompletedAt = completedAt;

        if (inferenceMs <= 17) {
            performanceFastSamples++;
            performanceSlowSamples = 0;
        } else if (inferenceMs >= 34) {
            performanceSlowSamples++;
            performanceFastSamples = 0;
        } else {
            performanceFastSamples = 0;
            performanceSlowSamples = 0;
        }

        // Promote only after sustained fast inference; reduce load quickly when frames become expensive.
        if (performanceFastSamples >= 12) {
            LOCAL_INFERENCE_INTERVAL_MS = 16;
            LOCAL_FRAME_WIDTH = 640;
            LOCAL_FRAME_HEIGHT = 480;
            performanceFastSamples = 0;
        } else if (performanceSlowSamples >= 5) {
            LOCAL_INFERENCE_INTERVAL_MS = inferenceMs >= 48 ? 66 : 42;
            LOCAL_FRAME_WIDTH = inferenceMs >= 48 ? 320 : 384;
            LOCAL_FRAME_HEIGHT = inferenceMs >= 48 ? 240 : 288;
            performanceSlowSamples = 0;
        } else if (LOCAL_INFERENCE_INTERVAL_MS !== 33 && inferenceMs < 29) {
            LOCAL_INFERENCE_INTERVAL_MS = 33;
            LOCAL_FRAME_WIDTH = 480;
            LOCAL_FRAME_HEIGHT = 360;
        }

        window.postureAIPerformance = {
            inferenceMs: Math.round(inferenceMs * 10) / 10,
            aiFps: Math.round(measuredAiFps * 10) / 10,
            targetAiFps: Math.round(1000 / LOCAL_INFERENCE_INTERVAL_MS),
            inferenceWidth: LOCAL_FRAME_WIDTH,
            inferenceHeight: LOCAL_FRAME_HEIGHT,
            camera: mediaStream && mediaStream.getVideoTracks()[0]
                ? mediaStream.getVideoTracks()[0].getSettings()
                : null
        };

        if (completedAt - lastPerformanceLogAt > 5000) {
            lastPerformanceLogAt = completedAt;
            console.info("[PostureAI Performance]", window.postureAIPerformance);
        }
    }

    function stopLocalPoseLoop() {
        if (localPoseAnimationFrame !== null) {
            cancelAnimationFrame(localPoseAnimationFrame);
            localPoseAnimationFrame = null;
        }
        if (poseRenderAnimationFrame !== null) {
            cancelAnimationFrame(poseRenderAnimationFrame);
            poseRenderAnimationFrame = null;
        }
        targetPoseLandmarks = null;
        renderedPoseLandmarks = null;
        lastPoseTargetAt = 0;
        lastPoseRenderAt = 0;
        if (localPoseWorker) {
            try { localPoseWorker.terminate(); } catch (ignored) {}
            localPoseWorker = null;
        }
        localPoseWorkerReady = false;
        localPoseWorkerBusy = false;
        localPoseWorkerFailed = false;
        localFrameTransferFailures = 0;
        if (localPoseLandmarker) {
            try { localPoseLandmarker.close(); } catch (ignored) {}
            localPoseLandmarker = null;
        }
        localPoseEnabled = false;
        isSendingLandmarks = false;
        lastLocalVideoTime = -1;
        lastLocalInferenceAt = 0;
        if (poseCanvas && poseContext) {
            poseContext.clearRect(0, 0, poseCanvas.width, poseCanvas.height);
            poseCanvas.hidden = true;
        }
    }

    async function initializeLocalPoseWorker(currentSession) {
        if (typeof Worker === "undefined" || typeof createImageBitmap !== "function") {
            throw new Error("This browser does not support off-main-thread camera processing.");
        }

        setStatus("Starting background AI pose engine...", "loading");
        const workerURL = new URL("/static/js/pose-worker.js?v=adaptive-max-3", window.location.origin);
        const worker = new Worker(workerURL, { type: "classic", name: "PostureAI-PoseWorker" });
        localPoseWorker = worker;

        await new Promise(function (resolve, reject) {
            let settled = false;
            const timeout = setTimeout(function () {
                if (settled) return;
                settled = true;
                reject(new Error("Background AI engine initialization timed out."));
            }, 45000);

            worker.onmessage = function (event) {
                const message = event.data || {};
                if (message.type === "ready") {
                    if (settled) return;
                    settled = true;
                    clearTimeout(timeout);
                    localPoseWorkerReady = true;
                    localPoseWorkerFailed = false;
                    resolve();
                    return;
                }
                if (message.type === "result") {
                    localPoseWorkerBusy = false;
                    if (!isCameraRunning || currentSession !== sessionNumber) return;
                    updateAdaptivePosePerformance(message.inferenceMs);
                    const landmarks = message.landmarks || null;
                    drawLocalPose(landmarks);
                    sendLocalLandmarks(landmarks, currentSession);
                    const poseSeen = Boolean(landmarks);
                    const statusNow = performance.now();
                    if (poseSeen !== lastLocalPoseSeen || statusNow - lastLocalStatusAt > 1800) {
                        setStatus(
                            poseSeen
                                ? "Smooth background AI tracking active - exercise scoring connected."
                                : "AI is running - keep your full body inside the camera frame.",
                            poseSeen ? "live" : "loading"
                        );
                        lastLocalPoseSeen = poseSeen;
                        lastLocalStatusAt = statusNow;
                    }
                    return;
                }
                if (message.type === "error") {
                    const error = new Error(message.message || "Background pose inference failed.");
                    console.error("[PostureAI] Pose worker error:", error);
                    if (!settled) {
                        settled = true;
                        clearTimeout(timeout);
                        reject(error);
                    } else if (!localPoseWorkerFailed) {
                        localPoseWorkerFailed = true;
                        localPoseWorkerBusy = false;
                        setStatus("Background AI stopped - switching to compatibility mode...", "loading");
                        stopLocalPoseLoop();
                        initializeMediaPipe(currentSession).then(function (ready) {
                            if (ready && isCameraRunning && currentSession === sessionNumber) {
                                scheduleNextFrame(currentSession);
                            }
                        }).catch(function (fallbackError) {
                            console.error("[PostureAI] Camera fallback failed:", fallbackError);
                            setStatus("Webcam is live, but AI processing needs a page refresh.", "error");
                        });
                    }
                }
            };

            worker.onerror = function (event) {
                const error = new Error(event.message || "Background AI worker could not start.");
                if (!settled) {
                    settled = true;
                    clearTimeout(timeout);
                    reject(error);
                } else if (!localPoseWorkerFailed) {
                    localPoseWorkerFailed = true;
                    localPoseWorkerBusy = false;
                    console.error("[PostureAI] Pose worker crashed:", error);
                    setStatus("Background AI stopped - switching to compatibility mode...", "loading");
                    stopLocalPoseLoop();
                    initializeMediaPipe(currentSession).then(function (ready) {
                        if (ready && isCameraRunning && currentSession === sessionNumber) scheduleNextFrame(currentSession);
                    }).catch(function (fallbackError) {
                        console.error("[PostureAI] Camera compatibility fallback failed:", fallbackError);
                        setStatus("Webcam is live, but AI processing needs a page refresh.", "error");
                    });
                }
            };
        });

        if (!isCameraRunning || currentSession !== sessionNumber) {
            worker.terminate();
            if (localPoseWorker === worker) localPoseWorker = null;
            localPoseWorkerReady = false;
            return false;
        }

        localPoseEnabled = true;
        restoreLocalCameraPreview();
        window.postureAIMediaPipeReady = true;
        return true;
    }

    async function initializeLocalPose(currentSession) {
        setStatus("Loading fast browser-side MediaPipe model...", "loading");

        const vision = await import(
            "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/+esm"
        );
        const fileset = await vision.FilesetResolver.forVisionTasks(
            "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/wasm"
        );
        const modelAssetPath =
            "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task";

        let detector = null;
        let gpuError = null;

        try {
            detector = await vision.PoseLandmarker.createFromOptions(fileset, {
                baseOptions: { modelAssetPath: modelAssetPath, delegate: "GPU" },
                runningMode: "VIDEO",
                numPoses: 1,
                minPoseDetectionConfidence: 0.45,
                minPosePresenceConfidence: 0.45,
                minTrackingConfidence: 0.45
            });
        } catch (error) {
            gpuError = error;
            console.warn("[PostureAI] GPU delegate unavailable; trying CPU.", error);
        }

        if (!detector) {
            detector = await vision.PoseLandmarker.createFromOptions(fileset, {
                baseOptions: { modelAssetPath: modelAssetPath, delegate: "CPU" },
                runningMode: "VIDEO",
                numPoses: 1,
                minPoseDetectionConfidence: 0.45,
                minPosePresenceConfidence: 0.45,
                minTrackingConfidence: 0.45
            });
        }

        if (!isCameraRunning || currentSession !== sessionNumber) {
            detector.close();
            return false;
        }

        localPoseLandmarker = detector;
        localPoseEnabled = true;
        restoreLocalCameraPreview();
        window.postureAIMediaPipeReady = true;
        return true;
    }

    function restoreLocalCameraPreview() {
        // The local pipeline must always display the live webcam underneath
        // the transparent skeleton canvas. The JPEG fallback may hide it.
        previewVideo.hidden = false;
        previewVideo.style.display = "block";
        previewVideo.style.visibility = "visible";
        previewVideo.style.opacity = "1";
        previewVideo.style.zIndex = "1";

        // Keep a separate, non-composited source element for MediaPipe inference.
        video.hidden = false;
        video.style.display = "block";
        video.style.visibility = "hidden";
        video.style.opacity = "0";
        video.style.width = "1px";
        video.style.height = "1px";
        video.style.position = "absolute";
        video.style.left = "-10000px";

        overlay.hidden = true;
        overlay.style.display = "none";
        if (poseCanvas) {
            poseCanvas.hidden = false;
            poseCanvas.style.display = "block";
            poseCanvas.style.visibility = "visible";
            poseCanvas.style.zIndex = "2";
        }
    }

    // AI detections arrive around 15 times per second. Keep those raw points for
    // exercise scoring, but animate the visual skeleton at the screen refresh rate.
    function drawLocalPose(landmarks) {
        targetPoseLandmarks = Array.isArray(landmarks)
            ? landmarks.map(function (point) {
                return point ? {
                    x: point.x,
                    y: point.y,
                    z: point.z || 0,
                    visibility: point.visibility == null ? 1 : point.visibility
                } : null;
            })
            : null;
        lastPoseTargetAt = performance.now();

        if (poseRenderAnimationFrame === null) {
            lastPoseRenderAt = lastPoseTargetAt;
            poseRenderAnimationFrame = requestAnimationFrame(renderSmoothedPose);
        }
    }

    function renderSmoothedPose(frameTime) {
        poseRenderAnimationFrame = null;
        if (!poseCanvas || !poseContext || !isCameraRunning || !localPoseEnabled) {
            return;
        }

        const sourceWidth = video.videoWidth || 640;
        const sourceHeight = video.videoHeight || 480;
        const renderScale = Math.min(1, 480 / sourceWidth);
        const width = Math.max(1, Math.round(sourceWidth * renderScale));
        const height = Math.max(1, Math.round(sourceHeight * renderScale));
        if (poseCanvas.width !== width || poseCanvas.height !== height) {
            poseCanvas.width = width;
            poseCanvas.height = height;
        }

        const elapsed = Math.min(50, Math.max(0, frameTime - lastPoseRenderAt));
        lastPoseRenderAt = frameTime;
        const blend = 1 - Math.exp(-elapsed / POSE_SMOOTHING_TIME_MS);

        if (targetPoseLandmarks) {
            if (!renderedPoseLandmarks ||
                renderedPoseLandmarks.length !== targetPoseLandmarks.length) {
                renderedPoseLandmarks = targetPoseLandmarks.map(function (point) {
                    return point ? { ...point } : null;
                });
            } else {
                renderedPoseLandmarks = targetPoseLandmarks.map(function (target, index) {
                    const current = renderedPoseLandmarks[index];
                    if (!target) return current;
                    if (!current) return { ...target };
                    return {
                        x: current.x + (target.x - current.x) * blend,
                        y: current.y + (target.y - current.y) * blend,
                        z: current.z + (target.z - current.z) * blend,
                        visibility: current.visibility +
                            (target.visibility - current.visibility) * blend
                    };
                });
            }
        } else if (frameTime - lastPoseTargetAt > POSE_LOSS_GRACE_MS) {
            renderedPoseLandmarks = null;
        }

        const ctx = poseContext;
        ctx.clearRect(0, 0, width, height);
        const landmarks = renderedPoseLandmarks;
        if (landmarks) {
            ctx.lineCap = "round";
            ctx.lineJoin = "round";
            ctx.lineWidth = Math.max(3, width / 220);
            ctx.strokeStyle = "rgba(255,255,255,0.96)";

            POSE_CONNECTIONS.forEach(function (pair) {
                const a = landmarks[pair[0]];
                const b = landmarks[pair[1]];
                if (!a || !b) return;
                if ((a.visibility ?? 1) < 0.20 || (b.visibility ?? 1) < 0.20) return;
                ctx.beginPath();
                ctx.moveTo(a.x * width, a.y * height);
                ctx.lineTo(b.x * width, b.y * height);
                ctx.stroke();
            });

            landmarks.forEach(function (point) {
                if (!point || (point.visibility ?? 1) < 0.20) return;
                ctx.beginPath();
                ctx.arc(
                    point.x * width,
                    point.y * height,
                    Math.max(4, width / 150),
                    0,
                    Math.PI * 2
                );
                ctx.fillStyle = "#18e68a";
                ctx.fill();
                ctx.lineWidth = 2;
                ctx.strokeStyle = "#ffffff";
                ctx.stroke();
            });
        }

        poseRenderAnimationFrame = requestAnimationFrame(renderSmoothedPose);
    }

    async function sendLocalLandmarks(landmarks, currentSession) {
        const now = performance.now();
        if (isSendingLandmarks || !getCsrfToken()) return;

        if (!landmarks) {
            if (now - lastNoPoseUploadAt < 600) return;
            lastNoPoseUploadAt = now;
        } else {
            // Exercise scoring is much lighter than pose inference; 7-8 updates
            // per second keep reps responsive without flooding the free server.
            if (now - lastLandmarkUploadAt < 140) return;
            lastLandmarkUploadAt = now;
        }

        isSendingLandmarks = true;
        try {
            const response = await fetch("/camera_landmarks", {
                method: "POST",
                credentials: "same-origin",
                cache: "no-store",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": getCsrfToken()
                },
                body: JSON.stringify(landmarks ? {
                    landmarks: landmarks.map(function (point) {
                        return [
                            point.x,
                            point.y,
                            point.z || 0,
                            point.visibility == null ? 1 : point.visibility
                        ];
                    })
                } : { pose_detected: false })
            });

            if (!response.ok) {
                if (response.status === 401 || response.status === 403 || response.status === 409) {
                    setStatus("Camera workspace needs reconnecting. Reload the exercise page.", "error");
                }
            }
        } catch (error) {
            console.warn("[PostureAI] Landmark upload temporarily failed:", error);
        } finally {
            isSendingLandmarks = false;
        }
    }

    function runLocalPoseLoop(currentSession) {
        if (!isCameraRunning || currentSession !== sessionNumber ||
            (!localPoseLandmarker && !localPoseWorkerReady)) {
            return;
        }

        const now = performance.now();
        if (!document.hidden &&
            video.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA &&
            video.currentTime !== lastLocalVideoTime &&
            now - lastLocalInferenceAt >= LOCAL_INFERENCE_INTERVAL_MS) {
            lastLocalVideoTime = video.currentTime;
            lastLocalInferenceAt = now;

            if (localPoseWorkerReady && localPoseWorker && !localPoseWorkerBusy) {
                // Transfer a small camera snapshot; MediaPipe inference runs away from the UI thread.
                localPoseWorkerBusy = true;
                createImageBitmap(video, {
                    resizeWidth: LOCAL_FRAME_WIDTH,
                    resizeHeight: LOCAL_FRAME_HEIGHT,
                    resizeQuality: "low"
                }).then(function (bitmap) {
                    if (!isCameraRunning || currentSession !== sessionNumber ||
                        !localPoseWorker || !localPoseWorkerReady) {
                        bitmap.close();
                        localPoseWorkerBusy = false;
                        return;
                    }
                    const timestamp = Math.max(performance.now(), lastTaskTimestamp + 1);
                    lastTaskTimestamp = timestamp;
                    localFrameTransferFailures = 0;
                    localPoseWorker.postMessage({ type: "frame", bitmap: bitmap, timestamp: timestamp }, [bitmap]);
                }).catch(function (error) {
                    localPoseWorkerBusy = false;
                    localFrameTransferFailures++;
                    console.warn("[PostureAI] Could not transfer camera frame to AI worker:", error);
                    if (localFrameTransferFailures >= 3 && isCameraRunning && currentSession === sessionNumber) {
                        setStatus("Switching camera analysis to compatibility mode...", "loading");
                        stopLocalPoseLoop();
                        initializeMediaPipe(currentSession).then(function (ready) {
                            if (ready && isCameraRunning && currentSession === sessionNumber) scheduleNextFrame(currentSession);
                        }).catch(function (fallbackError) {
                            console.error("[PostureAI] Camera compatibility fallback failed:", fallbackError);
                            setStatus("Webcam is live, but AI processing needs a page refresh.", "error");
                        });
                    }
                });
            } else if (localPoseLandmarker) {
                // Compatibility path for browsers without a working module worker.
                try {
                    const timestamp = Math.max(performance.now(), lastTaskTimestamp + 1);
                    lastTaskTimestamp = timestamp;
                    const inferenceStartedAt = performance.now();
                    const results = localPoseLandmarker.detectForVideo(video, timestamp);
                    updateAdaptivePosePerformance(performance.now() - inferenceStartedAt);
                    const landmarks = results.poseLandmarks && results.poseLandmarks.length
                        ? results.poseLandmarks[0]
                        : null;
                    drawLocalPose(landmarks);
                    sendLocalLandmarks(landmarks, currentSession);
                } catch (error) {
                    console.error("[PostureAI] Local pose inference failed:", error);
                    setStatus("Local AI tracking encountered an issue. Please restart the camera.", "error");
                }
            }
        }

        localPoseAnimationFrame = requestAnimationFrame(function () {
            runLocalPoseLoop(currentSession);
        });
    }

    async function initializeMediaPipe(currentSession) {
        const controller = new AbortController();
        const timeout = setTimeout(function () {
            controller.abort();
        }, 100000);

        try {
            const response = await fetch("/initialize_pose", {
                method: "POST",
                credentials: "same-origin",
                cache: "no-store",
                headers: {
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                    "X-CSRFToken": getCsrfToken()
                },
                body: JSON.stringify({}),
                signal: controller.signal
            });

            let data = {};
            try {
                data = await response.json();
            } catch (ignored) {}

            if (!response.ok || data.status !== "success") {
                throw new Error(
                    data.message || "The Render server could not load MediaPipe Pose."
                );
            }

            if (!isCameraRunning || currentSession !== sessionNumber) {
                return false;
            }

            window.postureAIMediaPipeReady = true;
            return true;
        } finally {
            clearTimeout(timeout);
        }
    }

    async function startCamera() {
        if (isCameraRunning) {
            return;
        }

        if (
            !navigator.mediaDevices ||
            !navigator.mediaDevices.getUserMedia
        ) {
            showCameraError(
                "Your browser does not support webcam access. Use an updated browser over HTTPS or localhost."
            );
            return;
        }

        if (!window.isSecureContext) {
            showCameraError(
                "Camera access requires HTTPS or localhost. Open the secure PostureAI website."
            );
            return;
        }

        startButton.disabled = true;
        stopButton.disabled = true;

        setStatus("Requesting camera permission...", "loading");

        try {
            // Start with conservative settings. Some integrated laptop
            // webcams/Windows drivers report 720p support but fail to deliver
            // frames at that mode. Fall back to VGA before using device defaults.
            const cameraOptions = [
                {
                    audio: false,
                    video: {
                        facingMode: { ideal: "user" },
                        width: { ideal: 640 },
                        height: { ideal: 480 },
                        frameRate: { ideal: 60, max: 60 }
                    }
                },
                {
                    audio: false,
                    video: {
                        width: { ideal: 480 },
                        height: { ideal: 360 },
                        frameRate: { ideal: 60, max: 60 }
                    }
                },
                {
                    audio: false,
                    video: true
                }
            ];

            let stream = null;
            let cameraError = null;

            for (const constraints of cameraOptions) {
                try {
                    stream = await navigator.mediaDevices.getUserMedia(constraints);
                    break;
                } catch (error) {
                    cameraError = error;
                    console.warn("Camera fallback attempt failed:", error.name);

                    if (["NotAllowedError", "SecurityError", "PermissionDeniedError"].includes(error.name)) {
                        throw error;
                    }
                }
            }

            if (!stream) {
                throw cameraError || new Error("No compatible camera found.");
            }

            mediaStream = stream;

            video.muted = true;
            video.playsInline = true;
            video.autoplay = true;

            video.srcObject = stream;
            previewVideo.muted = true;
            previewVideo.playsInline = true;
            previewVideo.autoplay = true;
            previewVideo.srcObject = new MediaStream(stream.getVideoTracks());

            // A successful getUserMedia call is not enough: wait until the
            // browser has decoded actual frames before marking the camera live.
            await Promise.all([video.play(), previewVideo.play()]);
            await Promise.all([waitForVideoReady(10000), waitForPreviewReady(10000)]);

            isCameraRunning = true;
            lastErrorMessage = "";

            const currentSession = ++sessionNumber;

            const activeTrack = mediaStream && mediaStream.getVideoTracks()[0];
            if (activeTrack) {
                const settings = activeTrack.getSettings();
                console.info("[PostureAI Camera] Active webcam settings:", settings);
                window.postureAIPerformance = {
                    camera: settings,
                    requestedCameraFps: 60,
                    targetAiFps: Math.round(1000 / LOCAL_INFERENCE_INTERVAL_MS)
                };
            }

            // Detect when the browser or device disconnects the camera.
            if (mediaStream) {
                mediaStream.getVideoTracks().forEach(function (track) {
                    // Detect temporary camera pauses on mobile devices.
                    track.addEventListener("mute", function () {
                        if (
                            isCameraRunning &&
                            currentSession === sessionNumber
                        ) {
                            console.warn("[PostureAI Camera] Camera feed paused.");
                            setStatus(
                                "Camera feed temporarily paused. Waiting for it to resume...",
                                "loading"
                            );
                        }
                    });

                    track.addEventListener("unmute", function () {
                        if (
                            isCameraRunning &&
                            currentSession === sessionNumber
                        ) {
                            console.log("[PostureAI Camera] Camera feed resumed.");
                            setStatus(
                                "Camera feed resumed - checking posture analysis...",
                                "loading"
                            );
                        }
                    });

                    track.addEventListener("ended", function () {
                        if (
                            !isCameraRunning ||
                            currentSession !== sessionNumber
                        ) {
                            return;
                        }

                        console.warn(
                            "[PostureAI Camera] Camera track ended."
                        );

                        // The physical device ended the track. Attempt to reacquire
                        // it without requiring the user to restart the whole page.
                        setStatus("Webcam disconnected - attempting automatic reconnection...", "loading");
                        reconnectCameraTrack(currentSession);
                    });
                });
            }

            if (placeholder) {
                placeholder.hidden = true;
            }

            clearPreviousOverlay();

            startButton.disabled = true;
            stopButton.disabled = false;

            // Keep the physical webcam visible and run pose inference locally.
            // This removes the slow JPEG upload -> Render inference -> JPEG return loop.
            setStatus("Webcam connected - loading on-device MediaPipe...", "loading");
            startCameraHealthMonitor(currentSession);

            try {
                let localReady = false;
                try {
                    localReady = await initializeLocalPoseWorker(currentSession);
                    console.log("[PostureAI] Background pose worker ready - webcam preview remains independent.");
                } catch (workerError) {
                    console.warn("[PostureAI] Background worker unavailable; using local compatibility engine.", workerError);
                    stopLocalPoseLoop();
                    localReady = await initializeLocalPose(currentSession);
                }
                if (!localReady || !isCameraRunning || currentSession !== sessionNumber) {
                    return;
                }

                setStatus("On-device MediaPipe ready - starting smooth skeleton tracking.", "live");
                runLocalPoseLoop(currentSession);
            } catch (localError) {
                console.error("[PostureAI Camera] Browser MediaPipe failed; using server fallback.", localError);
                stopLocalPoseLoop();

                try {
                    const serverReady = await initializeMediaPipe(currentSession);
                    if (!serverReady || !isCameraRunning || currentSession !== sessionNumber) {
                        return;
                    }
                    setStatus("Using Render fallback pose tracking.", "loading");
                    scheduleNextFrame(currentSession);
                } catch (serverError) {
                    window.postureAIMediaPipeReady = false;
                    console.error("[PostureAI Camera] Server MediaPipe fallback failed:", serverError);
                    if (isCameraRunning && currentSession === sessionNumber) {
                        setStatus(
                            "Webcam preview is live, but AI could not load: " +
                            (serverError.message || localError.message || "initialization failed"),
                            "error"
                        );
                    }
                }
            }

        } catch (error) {
            console.error("Unable to start PostureAI camera:", error);

            if (mediaStream) {
                mediaStream.getTracks().forEach(function (track) {
                    track.stop();
                });

                mediaStream = null;
            }

            video.srcObject = null;
            isCameraRunning = false;

            startButton.disabled = false;
            stopButton.disabled = true;

            showCameraError(getCameraErrorMessage(error));
        }
    }

    startButton.addEventListener("click", startCamera);
    stopButton.addEventListener("click", stopCamera);

    // Start only from the user's button click. This avoids browsers opening
    // the webcam during page initialization before the user can see/accept the
    // permission prompt, and gives a reliable user-gesture for video playback.

    // Stop the physical webcam when the page is closed or navigated away.
    window.addEventListener("pagehide", stopCamera);

    // Pause frame uploads while the page is hidden.
    document.addEventListener("visibilitychange", function () {
        if (!isCameraRunning) {
            return;
        }

        if (document.hidden) {
            if (captureTimer !== null) {
                clearTimeout(captureTimer);
                captureTimer = null;
            }

            console.log("PostureAI camera paused in background.");
            setStatus("Camera paused - return to this tab to resume", "loading");
            return;
        }

        console.log("PostureAI camera resumed in foreground.");

        if (!isSendingFrame && !localPoseEnabled && !localPoseLandmarker) {
            setStatus("Resuming posture analysis...", "loading");
            scheduleNextFrame(sessionNumber);
        }
    });

    setStatus("Camera is stopped", "stopped");

    console.log("PostureAI browser camera engine initialized.");

})();











