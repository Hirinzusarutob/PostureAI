/**
 * Read the server-generated CSRF token for protected requests.
 */
function getCsrfToken() {
    const tokenElement = document.querySelector('meta[name="csrf-token"]');
    return tokenElement ? tokenElement.getAttribute('content') : '';
}

/**
 * main.js - Frontend JavaScript for Exercise Posture Analysis
 * Handles real-time dashboard updates and exercise switching
 */

let currentExercise = 'squat';
let lastRepCount = 0;
let updateInterval = null;

/**
 * Set the current exercise via API
 */
function setExercise(exercise) {
    currentExercise = exercise;

    fetch('/set_exercise', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() },
        body: JSON.stringify({ exercise: exercise })
    })
    .then(response => response.json())
    .then(data => {
        const nameEl = document.getElementById('exerciseName');
        if (nameEl) {
            nameEl.textContent = exercise.replace(/_/g, ' ')
                .replace(/\b\w/g, c => c.toUpperCase());
        }
        console.log('Exercise switched to:', data.exercise);
    })
    .catch(err => console.error('Set exercise error:', err));
}

/**
 * Change exercise from dropdown
 */
function changeExercise() {
    const select = document.getElementById('exerciseSelect');
    if (select) {
        setExercise(select.value);
        // Reset dashboard
        document.getElementById('repCount').textContent = '0';
        document.getElementById('stageBadge').textContent = 'READY';
        updateFormScore(100);
    }
}

/**
 * Reset rep counter
 */
function resetCounter() {
    fetch('/reset_counter', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() }
    })
    .then(response => response.json())
    .then(() => {
        const repCountEl = document.getElementById('repCount');
        if (repCountEl) {
            // Animate reset
            repCountEl.style.transform = 'scale(0.8)';
            repCountEl.style.opacity = '0.5';
            setTimeout(() => {
                repCountEl.textContent = '0';
                repCountEl.style.transform = 'scale(1)';
                repCountEl.style.opacity = '1';
            }, 200);
        }
        lastRepCount = 0;
        console.log('Counter reset');
    })
    .catch(err => console.error('Reset error:', err));
}

/**
 * Update the form score display with animation
 */
function updateFormScore(score) {
    const formScoreEl = document.getElementById('formScore');
    const scoreFillEl = document.getElementById('scoreFill');
    const gaugeEl = document.getElementById('gaugeFill');
    const gaugeValueEl = document.getElementById('formScore');

    if (formScoreEl) formScoreEl.textContent = score;

    // Update progress bar
    if (scoreFillEl) {
        scoreFillEl.style.width = score + '%';
    }

    // Update SVG gauge
    if (gaugeEl) {
        const circumference = 2 * Math.PI * 50; // r=50
        const offset = circumference * (1 - score / 100);
        gaugeEl.style.strokeDashoffset = offset;
    }

    // Update colors based on score
    let color;
    if (score > 70) {
        color = '#00ff88';
    } else if (score > 40) {
        color = '#ff6b35';
    } else {
        color = '#ff2d78';
    }

    if (gaugeValueEl) gaugeValueEl.style.color = color;
    if (gaugeEl) gaugeEl.style.stroke = color;
}

/**
 * Render feedback list
 */
function renderFeedback(feedbackData) {
    const feedbackListEl = document.getElementById('feedbackList');
    if (!feedbackListEl) return;

    if (!feedbackData || feedbackData.length === 0) {
        feedbackListEl.innerHTML = `
            <div class="feedback-item fi-info">
                <i class="fas fa-circle-notch fa-spin"></i>
                <span>Waiting for pose detection...</span>
            </div>`;
        return;
    }

    feedbackListEl.innerHTML = '';

    feedbackData.forEach(item => {
        const div = document.createElement('div');
        let cssClass = 'fi-info';
        let icon = 'info-circle';

        if (item.type === 'correct') {
            cssClass = 'fi-correct';
            icon = 'check-circle';
        } else if (item.type === 'incorrect') {
            cssClass = 'fi-incorrect';
            icon = 'exclamation-circle';
        } else if (item.type === 'warning') {
            cssClass = 'fi-warning';
            icon = 'exclamation-triangle';
        }

        div.className = `feedback-item ${cssClass}`;
        div.innerHTML = `<i class="fas fa-${icon}"></i><span>${item.message}</span>`;
        feedbackListEl.appendChild(div);
    });
}

/**
 * Render joint angles as tiles
 */
function renderAngles(angles) {
    const anglesListEl = document.getElementById('anglesList');
    if (!anglesListEl) return;

    const angleKeys = Object.keys(angles || {});

    if (angleKeys.length === 0) {
        anglesListEl.innerHTML = `
            <div class="no-data-msg">
                <i class="fas fa-circle-notch fa-spin"></i>
                Waiting for detection...
            </div>`;
        return;
    }

    anglesListEl.innerHTML = '';
    angleKeys.forEach(key => {
        const div = document.createElement('div');
        div.className = 'angle-item';
        div.innerHTML = `
            <div class="angle-name">${key.replace(/_/g, ' ')}</div>
            <div class="angle-value">${angles[key]}°</div>
        `;
        anglesListEl.appendChild(div);
    });
}

/**
 * Update dashboard with latest analysis data
 */

function updateSafetyMonitor(data) {
    const reminder = document.getElementById('safetyReminder');
    const message = document.getElementById('safetyReminderText');

    if (!reminder) return;

    const paused = Boolean(workoutPaused || data.workout_paused);
    const poseVisible = Boolean(data.pose_detected);

    // Only monitor an active, unpaused workout.
    // Static exercises such as Plank are not judged by repetition activity.
    if (!workoutActive || paused || poseVisible) {
        safetyPoseLostSince = null;
        safetyDismissedUntil = 0;
        reminder.hidden = true;
        return;
    }

    const now = Date.now();

    if (safetyPoseLostSince === null) {
        safetyPoseLostSince = now;
    }

    const lostDuration = now - safetyPoseLostSince;

    if (lostDuration < SAFETY_POSE_LOSS_DELAY_MS) {
        return;
    }

    if (now < safetyDismissedUntil) {
        reminder.hidden = true;
        return;
    }

    reminder.hidden = false;

    if (message) {
        message.textContent =
            'Camera cannot see your body clearly. Check your position and step back into frame. Your workout is still running.';
    }

    if (
        safetyVoiceEnabled &&
        ('speechSynthesis' in window) &&
        now - safetyLastAnnouncement >= SAFETY_ANNOUNCEMENT_COOLDOWN_MS
    ) {
        window.speechSynthesis.cancel();

        const announcement = new SpeechSynthesisUtterance(
            'Please check your camera position. Your body is not visible clearly.'
        );

        announcement.rate = 0.95;
        announcement.pitch = 1;
        announcement.volume = 0.85;

        window.speechSynthesis.speak(announcement);
        safetyLastAnnouncement = now;
    }
}

function toggleSafetyVoice() {
    safetyVoiceEnabled = !safetyVoiceEnabled;

    const button = document.getElementById('safetyVoiceToggle');

    if (button) {
        button.textContent = safetyVoiceEnabled ? 'Voice: On' : 'Voice: Off';
    }

    if (!safetyVoiceEnabled && 'speechSynthesis' in window) {
        window.speechSynthesis.cancel();
    }
}

function dismissSafetyReminder() {
    safetyDismissedUntil = Date.now() + 60000;

    const reminder = document.getElementById('safetyReminder');

    if (reminder) {
        reminder.hidden = true;
    }

    if ('speechSynthesis' in window) {
        window.speechSynthesis.cancel();
    }
}


function applyPostureAIAnalysis(data) {
    if (!data || typeof data !== 'object') return;
    updateSafetyMonitor(data);

    const exerciseType = String(data.exercise_type || currentExercise || '');
    const isHoldExercise = data.tracking_mode === 'hold' || exerciseType === 'plank';
    const counterCard = document.getElementById('counterCard');
    const holdCard = document.getElementById('holdMetricCard');
    if (counterCard) counterCard.hidden = isHoldExercise;
    if (holdCard) holdCard.hidden = !isHoldExercise;

    const repLabel = document.querySelector('#counterCard .rep-label');
    if (repLabel) repLabel.textContent = data.rep_unit || 'reps';

    const repCountEl = document.getElementById('repCount');
    if (repCountEl && !isHoldExercise) {
        const newCount = Math.max(0, Number(data.rep_count || 0));
        if (newCount !== lastRepCount && newCount > lastRepCount) {
            repCountEl.style.transform = 'scale(1.3)';
            setTimeout(() => { repCountEl.style.transform = 'scale(1)'; }, 300);
        }
        repCountEl.textContent = newCount;
        lastRepCount = newCount;
    }

    const stageBadgeEl = document.getElementById('stageBadge');
    if (stageBadgeEl) stageBadgeEl.textContent = (data.stage || 'READY').toUpperCase();
    const holdSecondsEl = document.getElementById('holdSeconds');
    if (holdSecondsEl) holdSecondsEl.textContent = Math.floor(Number(data.hold_seconds || 0));
    const holdStatusEl = document.getElementById('holdStatus');
    if (holdStatusEl) holdStatusEl.textContent = Number(data.hold_seconds || 0) > 0 ? 'HOLD TRACKING' : 'WAITING';
    if (data.form_score !== undefined) updateFormScore(data.form_score);
    renderFeedback(data.feedback);
    renderAngles(data.angles);
    if (window.fitMitraVoiceCoach) window.fitMitraVoiceCoach.onAnalysis(data);
}
window.applyPostureAIAnalysis = applyPostureAIAnalysis;


function updateDashboard() {
    // Never stack dashboard requests: camera frames and analysis share the
    // same small Render instance, so overlapping polls can starve the webcam.
    if (updateDashboard._inFlight) return;
    updateDashboard._inFlight = true;

    fetch('/get_analysis', {
        credentials: 'same-origin',
        cache: 'no-store',
        headers: { 'Accept': 'application/json' },
        signal: AbortSignal.timeout(12000)
    })
        .then(response => {
            if (!response.ok) throw new Error('Analysis request failed: ' + response.status);
            return response.json();
        })
.then(data => {
            applyPostureAIAnalysis(data);
        })
        .catch(() => {
            // Silent fail to avoid console spam during polling.
            // Camera preview remains browser-owned if the server is unavailable.
        })
        .finally(() => {
            updateDashboard._inFlight = false;
        });
}

// Initialize transition on rep number
document.addEventListener('DOMContentLoaded', () => {
    const repNumberEl = document.getElementById('repCount');
    if (repNumberEl) {
        repNumberEl.style.transition = 'transform 0.3s ease, opacity 0.3s ease, color 0.3s ease';
    }

    // Add SVG gradient definition for gauge
    const svg = document.getElementById('gaugeSvg');
    if (svg) {
        const defs = document.createElementNS('http://www.w3.org/2000/svg', 'defs');
        defs.innerHTML = `
            <linearGradient id="gaugeGradient" x1="0%" y1="0%" x2="100%" y2="0%">
                <stop offset="0%" style="stop-color:#ff2d78"/>
                <stop offset="50%" style="stop-color:#ff6b35"/>
                <stop offset="100%" style="stop-color:#00ff88"/>
            </linearGradient>
        `;
        svg.prepend(defs);
    }
});


// POSTUREAI WORKOUT SESSION CONTROLS

let workoutActive = false;
let workoutPaused = false;
let workoutElapsedSeconds = 0;
let workoutTimerInterval = null;
let workoutCountdownInterval = null;
let workoutCountdownCancel = null;
let workoutStarting = false;
let safetyPoseLostSince = null;
let safetyLastAnnouncement = 0;
let safetyDismissedUntil = 0;
let safetyVoiceEnabled = true;

const SAFETY_POSE_LOSS_DELAY_MS = 12000;
const SAFETY_ANNOUNCEMENT_COOLDOWN_MS = 60000;

function formatWorkoutTime(totalSeconds) {
    const safeSeconds = Math.max(0, Math.floor(Number(totalSeconds) || 0));
    const minutes = Math.floor(safeSeconds / 60);
    const seconds = safeSeconds % 60;

    return String(minutes).padStart(2, '0') + ':' +
           String(seconds).padStart(2, '0');
}

function updateWorkoutTimer() {
    const timer = document.getElementById('workoutTimer');

    if (timer) {
        timer.textContent = formatWorkoutTime(workoutElapsedSeconds);
    }
}

function stopWorkoutTimer() {
    if (workoutTimerInterval) {
        clearInterval(workoutTimerInterval);
        workoutTimerInterval = null;
    }
}

function startWorkoutTimer() {
    if (workoutTimerInterval || !workoutActive || workoutPaused) {
        return;
    }

    workoutTimerInterval = setInterval(() => {
        if (!workoutActive || workoutPaused) {
            stopWorkoutTimer();
            return;
        }

        workoutElapsedSeconds += 1;
        updateWorkoutTimer();
    }, 1000);
}

function setWorkoutControls(active, paused = false) {
    workoutActive = Boolean(active);
    workoutPaused = workoutActive && Boolean(paused);
    if (window.fitMitraVoiceCoach) window.fitMitraVoiceCoach.onWorkoutState(workoutActive, workoutPaused);

    const startButton = document.getElementById('startWorkoutBtn');
    const pauseButton = document.getElementById('pauseWorkoutBtn');
    const resumeButton = document.getElementById('resumeWorkoutBtn');
    const finishButton = document.getElementById('finishWorkoutBtn');
    const exerciseSelect = document.getElementById('exerciseSelect');
    const resetButton = document.getElementById('resetBtn');
    const status = document.getElementById('workoutStatus');

    if (startButton) {
        startButton.disabled = workoutActive;
    }

    if (pauseButton) {
        pauseButton.hidden = !workoutActive || workoutPaused;
        pauseButton.disabled = !workoutActive || workoutPaused;
    }

    if (resumeButton) {
        resumeButton.hidden = !workoutActive || !workoutPaused;
        resumeButton.disabled = !workoutActive || !workoutPaused;
    }

    if (finishButton) {
        finishButton.disabled = !workoutActive;
    }

    if (exerciseSelect) {
        exerciseSelect.disabled = workoutActive;
    }

    if (resetButton) {
        resetButton.disabled = false;
    }

    if (status) {
        if (!workoutActive) {
            status.textContent = 'No active workout';
        } else if (workoutPaused) {
            status.textContent = 'Workout paused — resume when ready';
        } else {
            status.textContent = 'Workout in progress';
        }
    }

    if (workoutActive && !workoutPaused) {
        startWorkoutTimer();
    } else {
        stopWorkoutTimer();
    }
}

async function postWorkoutAction(endpoint, failureMessage) {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 15000);

    try {
        const response = await fetch(endpoint, {
            method: 'POST',
            credentials: 'same-origin',
            cache: 'no-store',
            headers: {
                'Accept': 'application/json',
                'Content-Type': 'application/json',
                'X-CSRFToken': getCsrfToken()
            },
            body: JSON.stringify({}),
            signal: controller.signal
        });

        const responseText = await response.text();
        let data = {};

        try {
            data = responseText ? JSON.parse(responseText) : {};
        } catch (parseError) {
            throw new Error(
                response.status === 401
                    ? 'Your session has expired. Please log in again.'
                    : 'The server returned an unexpected response. Please refresh and try again.'
            );
        }

        if (!response.ok || data.status !== 'success') {
            if (response.status === 401) {
                throw new Error('Your session has expired. Please log in again.');
            }
            if (response.status === 403) {
                throw new Error(data.message || 'Your exercise workspace is not active. Refresh the exercise page and try again.');
            }
            if (response.status === 409) {
                throw new Error(data.message || 'The workout workspace is busy. Refresh the exercise page and try again.');
            }
            throw new Error(data.message || failureMessage);
        }

        return data;
    } catch (error) {
        if (error && error.name === 'AbortError') {
            throw new Error('The server took too long to respond. Your button has been re-enabled; please try once more.');
        }
        if (error instanceof TypeError) {
            throw new Error('Could not reach the PostureAI server. Check your connection and try again.');
        }
        throw error;
    } finally {
        clearTimeout(timeoutId);
    }
}

function runWorkoutCountdown(seconds) {
    return new Promise(resolve => {
        let remaining = seconds;
        const status = document.getElementById('workoutStatus');
        const timer = document.getElementById('workoutTimer');

        const cancel = () => {
            if (workoutCountdownInterval) {
                clearInterval(workoutCountdownInterval);
                workoutCountdownInterval = null;
            }
            workoutCountdownCancel = null;
            if (timer) timer.textContent = formatWorkoutTime(workoutElapsedSeconds);
            resolve(false);
        };

        workoutCountdownCancel = cancel;

        const tick = () => {
            if (remaining <= 0) {
                if (workoutCountdownInterval) {
                    clearInterval(workoutCountdownInterval);
                    workoutCountdownInterval = null;
                }
                workoutCountdownCancel = null;
                if (timer) timer.textContent = '00:00';
                resolve(true);
                return;
            }

            if (status) status.textContent = 'Get ready — workout starts in ' + remaining + '...';
            if (timer) timer.textContent = '00:0' + remaining;
            remaining -= 1;
        };

        tick();
        workoutCountdownInterval = setInterval(tick, 1000);
    });
}

async function startWorkout() {
    if (workoutActive || workoutStarting) return;

    if (window.postureAIMediaPipeReady !== true) {
        const status = document.getElementById('workoutStatus');
        const message = 'Start the camera and wait until MediaPipe is ready before starting your workout.';
        if (status) status.textContent = message;
        alert(message);
        return;
    }

    safetyVoiceEnabled = true;
    safetyLastAnnouncement = 0;

    const voiceButton = document.getElementById('safetyVoiceToggle');
    if (voiceButton) voiceButton.textContent = 'Voice: On';

    const button = document.getElementById('startWorkoutBtn');
    workoutStarting = true;
    if (button) button.disabled = true;

    try {
        const countdownFinished = await runWorkoutCountdown(3);
        if (!countdownFinished) return;

        const data = await postWorkoutAction(
            '/start_workout',
            'Could not start workout.'
        );

        workoutElapsedSeconds = 0;
        safetyPoseLostSince = null;
        safetyDismissedUntil = 0;
        updateWorkoutTimer();
        setWorkoutControls(true, false);

        const status = document.getElementById('workoutStatus');
        if (status) {
            const exerciseName = String(
                data.exercise || currentExercise || 'workout'
            ).replace(/_/g, ' ');
            status.textContent = 'Workout started — ' + exerciseName;
        }
    } catch (error) {
        const status = document.getElementById('workoutStatus');
        if (status) status.textContent = error.message;
        if (button) button.disabled = false;
        alert(error.message);
        updateWorkoutTimer();
    } finally {
        workoutStarting = false;
        if (button && !workoutActive) button.disabled = false;
    }
}

async function resetWorkout() {
    if (workoutCountdownCancel) {
        workoutCountdownCancel();
    }
    workoutStarting = false;

    if (workoutActive && !confirm('Reset this workout? The current session will be discarded and not saved.')) {
        return;
    }

    const button = document.getElementById('resetBtn');
    if (button) button.disabled = true;

    try {
        await postWorkoutAction(
            '/reset_workout',
            'Could not reset workout.'
        );

        stopWorkoutTimer();
        workoutElapsedSeconds = 0;
        lastRepCount = 0;
        safetyPoseLostSince = null;
        safetyDismissedUntil = 0;

        setWorkoutControls(false, false);
        updateWorkoutTimer();

        const repCountEl = document.getElementById('repCount');
        const stageBadgeEl = document.getElementById('stageBadge');
        const holdSecondsEl = document.getElementById('holdSeconds');
        const holdStatusEl = document.getElementById('holdStatus');
        const status = document.getElementById('workoutStatus');
        const safetyReminder = document.getElementById('safetyReminder');

        if (repCountEl) repCountEl.textContent = '0';
        if (stageBadgeEl) stageBadgeEl.textContent = 'READY';
        if (holdSecondsEl) holdSecondsEl.textContent = '0';
        if (holdStatusEl) holdStatusEl.textContent = 'WAITING';
        if (safetyReminder) safetyReminder.hidden = true;
        if (status) status.textContent = 'Workout reset. Ready when you are.';
        updateFormScore(100);
        renderFeedback([]);
        renderAngles({});
    } catch (error) {
        const status = document.getElementById('workoutStatus');
        if (status) status.textContent = error.message;
        alert(error.message);
    } finally {
        if (button) button.disabled = false;
    }
}

async function pauseWorkout() {
    if (!workoutActive || workoutPaused) return;

    const button = document.getElementById('pauseWorkoutBtn');
    if (button) button.disabled = true;

    try {
        await postWorkoutAction(
            '/pause_workout',
            'Could not pause workout.'
        );

        setWorkoutControls(true, true);

    } catch (error) {
        if (button) button.disabled = false;
        alert(error.message);
    }
}

async function resumeWorkout() {
    if (!workoutActive || !workoutPaused) return;

    const button = document.getElementById('resumeWorkoutBtn');
    if (button) button.disabled = true;

    try {
        await postWorkoutAction(
            '/resume_workout',
            'Could not resume workout.'
        );

        setWorkoutControls(true, false);

    } catch (error) {
        if (button) button.disabled = false;
        alert(error.message);
    }
}

async function finishWorkout() {
    if (!workoutActive) return;

    if (!confirm('Finish this workout and save the session?')) {
        return;
    }

    const button = document.getElementById('finishWorkoutBtn');
    if (button) button.disabled = true;

    try {
        const data = await postWorkoutAction(
            '/finish_workout',
            'Could not save workout.'
        );

        const savedWorkout = data.workout || data;

        setWorkoutControls(false, false);

        safetyPoseLostSince = null;
        safetyDismissedUntil = 0;
        const safetyReminder = document.getElementById('safetyReminder');
        if (safetyReminder) safetyReminder.hidden = true;
        if ('speechSynthesis' in window) window.speechSynthesis.cancel();

        workoutElapsedSeconds = 0;
        updateWorkoutTimer();

        const status = document.getElementById('workoutStatus');

        if (status) {
            status.textContent = 'Workout saved successfully!';
        }

        alert(
            'Workout saved successfully!\n\n' +
            'Exercise: ' + (
                savedWorkout.exercise || currentExercise || 'Workout'
            ) + '\n' +
            'Repetitions: ' + (savedWorkout.reps ?? 0) + '\n' +
            'Duration: ' + (savedWorkout.duration_seconds ?? 0) +
            ' seconds\n' +
            'Hold time: ' + (savedWorkout.hold_seconds ?? 0) +
            ' seconds'
        );

    } catch (error) {
        if (button) button.disabled = false;
        alert(error.message);
    }
}

async function restoreWorkoutStatus() {
    try {
        const response = await fetch('/workout_status');

        if (!response.ok) return;

        const data = await response.json();

        if (data.active) {
            workoutElapsedSeconds = Math.max(
                0,
                Number(data.duration_seconds || 0)
            );

            updateWorkoutTimer();

            setWorkoutControls(true, Boolean(data.paused));

        } else {
            setWorkoutControls(false, false);
        }

    } catch (error) {
        console.warn('Could not restore workout status:', error);
    }
}

document.addEventListener('DOMContentLoaded', restoreWorkoutStatus);
