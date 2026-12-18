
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
    let captureContext = captureCanvas.getContext("2d");

    let captureTimer = null;
    let cameraHealthTimer = null;
    let lastVideoTime = -1;
    let stalledVideoChecks = 0;
    let isCameraRunning = false;
    let isSendingFrame = false;
    let sessionNumber = 0;
    let previousObjectURL = null;
    let lastErrorMessage = "";

    const FRAME_INTERVAL = 500;
    const FRAME_REQUEST_TIMEOUT = 15000;
    const MAX_FRAME_WIDTH = 640;
    const JPEG_QUALITY = 0.72;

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
                console.error(
                    "[PostureAI Camera] Video feed appears frozen."
                );

                stopCamera();

                showCameraError(
                    "Camera feed appears frozen. Check your camera and press Start Camera to reconnect."
                );
            }
        }, 2000);
    }

    function stopCamera() {
        sessionNumber++;
        isCameraRunning = false;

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

            stopCamera();

            showCameraError(
                "Camera frame capture is unavailable in this browser. Try refreshing the page or using another browser."
            );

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

            overlay.src = newURL;
            overlay.hidden = false;

            if (oldURL) {
                URL.revokeObjectURL(oldURL);
            }

            setStatus("Camera active - AI posture analysis running", "live");
            lastErrorMessage = "";

        } catch (error) {
            if (
                isCameraRunning &&
                currentSession === sessionNumber
            ) {
                console.error("Camera frame error:", error);

                if (error.status === 413) {
                    // An oversized frame cannot succeed without changing capture size.
                    stopCamera();
                    showCameraError(error.message);
                } else if (error.status === 403 || error.status === 409) {
                    // Keep the user's physical webcam running while the
                    // server-side workspace reconnects or ownership settles.
                    lastErrorMessage = "";
                    setStatus(
                        "Webcam is on - reconnecting to posture analysis...",
                        "loading"
                    );
                } else {
                    setStatus(
                        "Webcam is on - connection issue, retrying posture analysis...",
                        "loading"
                    );
                }
            }

        } finally {
            if (requestTimeout !== null) {
                clearTimeout(requestTimeout);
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

    function scheduleNextFrame(currentSession) {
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
        }, FRAME_INTERVAL);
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

        const token = getCsrfToken();

        if (!token) {
            showCameraError(
                "Security token is missing. Reload the exercise page and try again."
            );
            return;
        }

        startButton.disabled = true;
        stopButton.disabled = true;

        setStatus("Requesting camera permission...", "loading");

        try {
            const cameraOptions = [
                {
                    audio: false,
                    video: {
                        facingMode: { ideal: "user" },
                        width: { ideal: 1280 },
                        height: { ideal: 720 },
                        frameRate: { ideal: 15, max: 20 }
                    }
                },
                {
                    audio: false,
                    video: { facingMode: "user" }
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
            await video.play();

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

                        stopCamera();

                        showCameraError(
                            "Camera disconnected. Check your camera and press Start Camera to reconnect."
                        );
                    });
                });
            }

            if (placeholder) {
                placeholder.hidden = true;
            }

            clearPreviousOverlay();

            startButton.disabled = true;
            stopButton.disabled = false;

            setStatus(
                "Camera connected - starting AI analysis...",
                "live"
            );

            scheduleNextFrame(currentSession);
            startCameraHealthMonitor(currentSession);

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











