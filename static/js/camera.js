
/* ============================================================
   POSTUREAI - BROWSER CAMERA ENGINE
   The browser owns the webcam.
   Flask receives JPEG frames for MediaPipe analysis.
   ============================================================ */

(function () {
    "use strict";

    const video = document.getElementById("cameraVideo");
    const overlay = document.getElementById("cameraOverlay");
    const startButton = document.getElementById("startCameraBtn");
    const stopButton = document.getElementById("stopCameraBtn");
    const placeholder = document.getElementById("cameraPlaceholder");
    const statusText = document.getElementById("cameraStatusText");
    const statusPanel = document.getElementById("cameraStatus");
    const footerInfo = document.getElementById("cameraFooterInfo");

    if (!video || !overlay || !startButton || !stopButton) {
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
    let activeRequestController = null;
    let sessionNumber = 0;
    window.postureAIMediaPipeReady = false;
    let previousObjectURL = null;
    let lastErrorMessage = "";
    let lastFrameRoundTripMs = 0;
    let successfulFrameCount = 0;
    let totalRoundTripMs = 0;
    let performanceWindowStartedAt = performance.now();
    window.postureAIPerformance = {
        analysisFps: 0,
        averageRoundTripMs: 0,
        lastRoundTripMs: 0,
        successfulFrames: 0
    };

    // Faster server-analysis cadence. Requests remain single-flight to protect Render CPU.
    const FRAME_INTERVAL = 200;
    const FRAME_REQUEST_TIMEOUT = 90000;
    let MAX_FRAME_WIDTH = 1280;
    const MIN_FRAME_WIDTH = 320;
    const MAX_RETRY_DELAY = 8000;
    let retryDelay = FRAME_INTERVAL;
    const JPEG_QUALITY = 0.88;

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

    function getAdaptiveFrameDelay(roundTripMs) {
        // Keep only one request in flight. Wait briefly after fast responses,
        // and back off when Render/network latency rises instead of queuing stale frames.
        if (roundTripMs <= 250) return 25;
        if (roundTripMs <= 500) return 50;
        if (roundTripMs <= 900) return 90;
        if (roundTripMs <= 1500) return 150;
        return 250;
    }

    async function processFrame(currentSession) {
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
        const frameStartedAt = performance.now();
        let nextFrameDelay = FRAME_INTERVAL;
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
            video.hidden = true;
            video.style.display = "none";

            if (oldURL) {
                URL.revokeObjectURL(oldURL);
            }

            lastFrameRoundTripMs = performance.now() - frameStartedAt;
            successfulFrameCount++;
            totalRoundTripMs += lastFrameRoundTripMs;
            const elapsedWindow = Math.max(1, (performance.now() - performanceWindowStartedAt) / 1000);
            window.postureAIPerformance = {
                analysisFps: Number((successfulFrameCount / elapsedWindow).toFixed(2)),
                averageRoundTripMs: Number((totalRoundTripMs / successfulFrameCount).toFixed(1)),
                lastRoundTripMs: Number((lastFrameRoundTripMs).toFixed(1)),
                successfulFrames: successfulFrameCount
            };
            nextFrameDelay = getAdaptiveFrameDelay(lastFrameRoundTripMs);
            retryDelay = nextFrameDelay;
            if (analysisState === "temporarily-unavailable") {
                setStatus("Webcam active - AI processing failed on this frame; retrying...", "loading");
                retryDelay = Math.min(MAX_RETRY_DELAY, Math.max(FRAME_INTERVAL, retryDelay * 2));
                nextFrameDelay = retryDelay;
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
                scheduleNextFrame(currentSession, nextFrameDelay);
            }
        }
    }

    function scheduleNextFrame(currentSession, delay) {
        if (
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
                    frameRate: { ideal: 15, max: 20 }
                }
            });

            if (!isCameraRunning || currentSession !== sessionNumber) {
                replacementStream.getTracks().forEach(track => track.stop());
                return;
            }

            mediaStream = replacementStream;
            video.srcObject = replacementStream;
            await video.play();
            await waitForVideoReady(10000);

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
            // Prefer a wide, high-resolution webcam feed at a smooth native
            // frame rate. Fall back gracefully for cameras that cannot provide it.
            const cameraOptions = [
                {
                    audio: false,
                    video: {
                        facingMode: { ideal: "user" },
                        width: { ideal: 1280 },
                        height: { ideal: 720 },
                        frameRate: { ideal: 30, max: 60 }
                    }
                },
                {
                    audio: false,
                    video: {
                        facingMode: { ideal: "user" },
                        width: { ideal: 960 },
                        height: { ideal: 540 },
                        frameRate: { ideal: 30, max: 60 }
                    }
                },
                {
                    audio: false,
                    video: {
                        width: { ideal: 640 },
                        height: { ideal: 480 },
                        frameRate: { ideal: 30, max: 60 }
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

            // A successful getUserMedia call is not enough: wait until the
            // browser has decoded actual frames before marking the camera live.
            await video.play();
            await waitForVideoReady(10000);

            isCameraRunning = true;
            lastErrorMessage = "";

            const currentSession = ++sessionNumber;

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

            // Keep the raw webcam visible while the server loads MediaPipe.
            // The AI overlay replaces it only after the first processed JPEG arrives.
            setStatus("Webcam connected - loading MediaPipe Pose on Render...", "loading");
            startCameraHealthMonitor(currentSession);

            try {
                const mediaPipeReady = await initializeMediaPipe(currentSession);

                if (!mediaPipeReady || !isCameraRunning ||
                    currentSession !== sessionNumber) {
                    return;
                }

                setStatus("MediaPipe ready - AI posture tracking started.", "live");
                scheduleNextFrame(currentSession);
            } catch (mediaPipeError) {
                window.postureAIMediaPipeReady = false;
                console.error("[PostureAI Camera] MediaPipe initialization failed:", mediaPipeError);
                if (isCameraRunning && currentSession === sessionNumber) {
                    setStatus(
                        "Webcam preview is live, but MediaPipe could not load: " +
                        (mediaPipeError.message || "server initialization failed"),
                        "error"
                    );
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

        if (!isSendingFrame) {
            setStatus("Resuming posture analysis...", "loading");
            scheduleNextFrame(sessionNumber);
        }
    });

    setStatus("Camera is stopped", "stopped");

    console.log("PostureAI browser camera engine initialized.");

})();











