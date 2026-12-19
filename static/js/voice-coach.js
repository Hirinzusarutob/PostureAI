(function () {
  "use strict";

  const speech = window.speechSynthesis;
  const toggle = document.getElementById("voiceCoachToggle");
  const repeat = document.getElementById("voiceCoachRepeat");
  const status = document.getElementById("voiceCoachStatus");
  const exerciseSelect = document.getElementById("exerciseSelect");
  const exerciseHeading = document.getElementById("exerciseName");
  const supported = !!(speech && window.SpeechSynthesisUtterance);

  let enabled = false;
  let lastMessage = "";
  let lastRep = 0;
  let lastHoldMilestone = 0;
  let lastCueKey = "";
  let lastCueAt = 0;
  let lastRepAt = 0;
  let cueVariant = 0;
  let repVariant = 0;
  let lastExercise = currentExercise();

  // Short, natural coaching messages designed to be easy to hear while moving.
  const REP_LINES = [
    (name, count) => "Excellent. " + count + " " + name + " repetitions completed. Maintain that controlled technique.",
    (name, count) => "That's " + count + " reps of " + name + ". Good consistency. Keep your movement smooth.",
    (name, count) => "Well done. You're at " + count + " " + name + " repetitions. Stay focused on your form.",
    (name, count) => name + ", repetition " + count + " completed. Strong, steady work.",
    (name, count) => "Good progress. " + count + " repetitions completed. Keep a comfortable, consistent pace."
  ];

  const CUE_OPENERS = [
    "Form reminder for {exercise}: ",
    "Let's make a small technique adjustment: ",
    "For a safer, more effective repetition: ",
    "Coaching cue: ",
    "A quick form check: ",
    "Try this adjustment on your next repetition: "
  ];

  const HOLD_LINES = [
    seconds => "Good work. You've held the position for " + seconds + " seconds. Keep breathing steadily.",
    seconds => seconds + " seconds completed. Maintain a stable position and relaxed breathing.",
    seconds => "Well done. " + seconds + " seconds. Keep your core engaged without holding your breath."
  ];

  const START_LINES = [
    name => "Your " + name + " session has started. Begin at a comfortable pace. I'll count completed repetitions and provide technique guidance.",
    name => "Let's begin " + name + ". Focus on controlled movement and good alignment. I'll guide you as you go.",
    name => "Ready for " + name + ". Take your time, maintain good form, and follow the coaching cues."
  ];

  const EXERCISE_TIPS = {
    squat: "Keep your feet stable, chest comfortably lifted, and knees aligned with your toes. Lower only as far as you can maintain control.",
    push_up: "Keep your head, hips, and heels aligned. Lower with control and press back up without letting your hips sag.",
    pushup: "Keep your head, hips, and heels aligned. Lower with control and press back up without letting your hips sag.",
    bicep_curl: "Keep your elbows close to your sides. Lift without swinging your torso, then lower the weight slowly.",
    shoulder_press: "Brace your core and keep your ribs controlled. Press upward smoothly without arching your lower back.",
    plank: "Keep your shoulders, hips, and heels aligned. Gently brace your abdomen and continue breathing normally.",
    lunge: "Keep your front foot stable and your knee aligned with your toes. Lower smoothly and use a comfortable range of motion.",
    jumping_jack: "Use a steady rhythm, land softly, and keep your knees comfortably aligned.",
    mountain_climber: "Keep your shoulders above your wrists and bring each knee forward with control. Avoid bouncing your hips.",
    sit_up: "Engage your abdominal muscles and lift smoothly. Avoid pulling on your neck.",
    crunch: "Lift your shoulders using your abdominal muscles. Keep your neck relaxed and make each repetition controlled.",
    leg_raise: "Keep your lower back supported. Raise and lower your legs slowly, using a range you can control.",
    lateral_raise: "Maintain a slight bend in your elbows. Raise smoothly without shrugging your shoulders or swinging your body.",
    deadlift: "Move from your hips, keep your spine neutral, and keep the weight close to your body. Avoid rounding your back.",
    burpee: "Move through each stage with control. Choose a comfortable pace and land softly."
  };

  function currentExercise() {
    const raw = (exerciseSelect && exerciseSelect.value) ||
      (exerciseHeading && exerciseHeading.textContent) || "workout";
    return String(raw).trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");
  }

  function prettyExercise(value) {
    return String(value || "workout").replace(/_/g, " ").replace(/\b\w/g, c => c.toUpperCase());
  }

  function say(message) {
    if (!enabled || !supported || !message) return;

    const text = String(message)
      .replace(/<[^>]*>/g, "")
      .replace(/\s+/g, " ")
      .trim()
      .slice(0, 240);

    if (!text) return;

    lastMessage = text;
    speech.cancel();

    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "en-IN";
    utterance.rate = 0.96;
    utterance.pitch = 1.02;
    utterance.volume = 0.95;

    const voices = speech.getVoices ? speech.getVoices() : [];
    const voice = voices.find(v => /^en-IN/i.test(v.lang)) ||
      voices.find(v => /^en-GB/i.test(v.lang)) ||
      voices.find(v => /^en-US/i.test(v.lang));

    if (voice) utterance.voice = voice;
    utterance.onstart = () => {
      if (status) status.textContent = "Speaking: " + text;
    };
    utterance.onend = () => {
      if (status) status.textContent = "Voice coach is on";
    };
    utterance.onerror = () => {
      if (status) status.textContent = "Voice coach is on";
    };

    speech.speak(utterance);
  }

  function enable(value) {
    enabled = !!value && supported;

    if (toggle) {
      toggle.textContent = enabled ? "Voice coach: On" : "Voice coach: Off";
      toggle.setAttribute("aria-pressed", String(enabled));
      toggle.classList.toggle("voice-enabled", enabled);
    }

    if (!enabled) {
      if (supported) speech.cancel();
      if (status) status.textContent = "Voice coach is off";
      return;
    }

    say("FITMITRA coach is ready. Choose an exercise and begin whenever you're comfortable. I'll provide clear, supportive guidance throughout your session.");
  }

  function announceRep(name, count) {
    const line = REP_LINES[repVariant % REP_LINES.length];
    repVariant += 1;
    say(line(prettyExercise(name), count));
  }

  function classifyCue(message) {
    const m = String(message).toLowerCase();
    if (/knee|knees|toe|foot|feet/.test(m)) return "knee";
    if (/back|spine|waist|hip/.test(m)) return "back";
    if (/elbow|arm|wrist|hand/.test(m)) return "arm";
    if (/shoulder|neck/.test(m)) return "upper";
    if (/breath|breathing/.test(m)) return "breathing";
    if (/balance|stable|lean|sway/.test(m)) return "balance";
    if (/slow|speed|fast|control|swing/.test(m)) return "tempo";
    if (/range|lower|deeper|extend|straighten|bend/.test(m)) return "range";
    return "general";
  }

  function uniqueCue(name, message) {
    const cleanMessage = String(message).replace(/\s+/g, " ").trim();
    if (!cleanMessage) return;

    const key = name + "|" + classifyCue(cleanMessage) + "|" + cleanMessage.toLowerCase();
    const now = Date.now();

    if (key === lastCueKey && now - lastCueAt < 10000) return;
    if (now - lastCueAt < 5500) return;

    lastCueKey = key;
    lastCueAt = now;

    const opener = CUE_OPENERS[cueVariant % CUE_OPENERS.length]
      .replace("{exercise}", prettyExercise(name));
    cueVariant += 1;

    say(opener + cleanMessage);
  }

  function onAnalysis(data) {
    if (!enabled || !data || data.workout_paused) return;

    const name = currentExercise();

    if (name !== lastExercise) {
      lastExercise = name;
      lastRep = 0;
      lastHoldMilestone = 0;
      lastCueKey = "";
      say("Moving on to " + prettyExercise(name) + ". " +
        (EXERCISE_TIPS[name] || "Use a comfortable pace and focus on smooth, controlled movement."));
    }

    const isHold = data.tracking_mode === "hold" || name === "plank" || data.exercise_type === "plank";

    if (!isHold) {
      const reps = Math.max(0, Number(data.rep_count || 0));
      if (reps > lastRep && Date.now() - lastRepAt > 350) {
        lastRep = reps;
        lastRepAt = Date.now();
        announceRep(name, reps);
      }
    } else {
      const seconds = Math.floor(Number(data.hold_seconds || 0));
      const milestone = [10, 20, 30, 45, 60, 90, 120]
        .find(v => seconds >= v && v > lastHoldMilestone);

      if (milestone) {
        lastHoldMilestone = milestone;
        say(HOLD_LINES[(milestone / 10 + 1) % HOLD_LINES.length](milestone));
      }
    }

    const feedback = Array.isArray(data.feedback) ? data.feedback : [];
    const cue = feedback.find(x =>
      x && (x.type === "incorrect" || x.type === "warning" || x.type === "error") && x.message
    );

    if (cue && cue.message) uniqueCue(name, cue.message);
  }

  function onWorkoutState(active, paused) {
    if (!enabled) return;

    const name = prettyExercise(currentExercise());

    if (active && !paused) {
      lastRep = 0;
      lastHoldMilestone = 0;
      say(START_LINES[repVariant++ % START_LINES.length](name));
    } else if (active && paused) {
      say("Workout paused. Take a moment to relax, breathe comfortably, and resume when you're ready.");
    } else {
      say("Session complete. Well done for putting in the effort. Take time to cool down, hydrate, and recover. Consistency matters more than rushing.");
    }
  }

  if (toggle) toggle.addEventListener("click", () => enable(!enabled));

  if (repeat) {
    repeat.addEventListener("click", () =>
      enabled ? say(lastMessage || "Your FITMITRA coach is ready to help.") : enable(true)
    );
  }

  if (exerciseSelect) {
    exerciseSelect.addEventListener("change", () => {
      lastExercise = currentExercise();
      lastRep = 0;
      lastHoldMilestone = 0;
      lastCueKey = "";

      if (enabled) {
        say("Exercise selected: " + prettyExercise(lastExercise) + ". " +
          (EXERCISE_TIPS[lastExercise] || "Keep your movement smooth, controlled, and comfortable."));
      }
    });
  }

  if (status) {
    status.textContent = supported
      ? "Voice coach is off — tap to enable"
      : "Speech is not supported in this browser";
  }

  if (toggle && !supported) toggle.disabled = true;

  window.fitMitraVoiceCoach = {
    onAnalysis,
    onWorkoutState,
    isEnabled: () => enabled
  };
})();
