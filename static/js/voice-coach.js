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

 const REP_LINES = [
   (name, count) => name + ". Rep " + count + ". Strong work — keep that rhythm.",
   (name, count) => "That is " + count + " for " + name + ". Stay controlled.",
   (name, count) => name + " count " + count + ". Smooth movement, keep going.",
   (name, count) => "Nice one. " + count + " " + name + " repetitions completed.",
   (name, count) => name + ". You have reached " + count + ". Keep your form steady."
 ];
 const CUE_OPENERS = [
   "Quick form check for {exercise}: ",
   "For your {exercise}, try this: ",
   "A small adjustment on the {exercise}: ",
   "Let's refine that {exercise}. ",
   "Form tip — {exercise}: ",
   "Stay focused on your {exercise}: "
 ];
 const HOLD_LINES = [
   seconds => seconds + " seconds held. Keep your breathing calm and steady.",
   seconds => "You have reached " + seconds + " seconds. Stay strong and keep your core engaged.",
   seconds => seconds + " seconds. Hold your position without holding your breath."
 ];
 const START_LINES = [
   name => name + " session started. I'll count each completed rep and call out form adjustments.",
   name => "Let's work on " + name + ". Move smoothly and listen for your coaching cues.",
   name => "Ready for " + name + ". I'll keep track of your reps and technique."
 ];
 const EXERCISE_TIPS = {
   squat: "Keep your chest lifted and knees tracking in line with your toes.",
   push_up: "Keep your body in one straight line and control the lowering phase.",
   pushup: "Keep your body in one straight line and control the lowering phase.",
   bicep_curl: "Keep your elbows close to your sides and avoid swinging your torso.",
   shoulder_press: "Brace your core and press overhead without arching your lower back.",
   plank: "Keep your hips level, brace your abdomen, and breathe steadily.",
   lunge: "Keep your front knee aligned with your foot and lower with control.",
   jumping_jack: "Land softly and keep a steady, comfortable rhythm.",
   mountain_climber: "Keep your shoulders over your wrists and drive each knee with control.",
   sit_up: "Lift with your core rather than pulling your neck.",
   crunch: "Use a short controlled curl and keep your neck relaxed.",
   leg_raise: "Keep your lower back supported and lower your legs slowly.",
   lateral_raise: "Keep a soft bend in your elbows and lift without shrugging.",
   deadlift: "Hinge at your hips, keep your spine neutral, and keep the weight close.",
   burpee: "Move in control through each stage and land softly."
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
   const text = String(message).replace(/<[^>]*>/g, "").replace(/\s+/g, " ").trim().slice(0, 200);
   if (!text) return;
   lastMessage = text;
   speech.cancel();
   const utterance = new SpeechSynthesisUtterance(text);
   utterance.lang = "en-IN";
   utterance.rate = 1.01;
   utterance.pitch = 1.04;
   utterance.volume = 0.92;
   const voices = speech.getVoices ? speech.getVoices() : [];
   const voice = voices.find(v => /^en-IN$/i.test(v.lang)) ||
                 voices.find(v => /^en-GB$/i.test(v.lang)) ||
                 voices.find(v => /^en-US$/i.test(v.lang));
   if (voice) utterance.voice = voice;
   utterance.onstart = () => { if (status) status.textContent = "Speaking: " + text; };
   utterance.onend = () => { if (status) status.textContent = "Voice coach is on"; };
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
   say("FITMITRA coach is ready. Choose your pace and begin when comfortable.");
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
   const key = name + "|" + classifyCue(message) + "|" + String(message).toLowerCase();
   const now = Date.now();
   if (key === lastCueKey && now - lastCueAt < 9000) return;
   if (now - lastCueAt < 5200) return;
   lastCueKey = key;
   lastCueAt = now;
   const opener = CUE_OPENERS[cueVariant % CUE_OPENERS.length].replace("{exercise}", prettyExercise(name));
   cueVariant += 1;
   say(opener + message);
 }
 function onAnalysis(data) {
   if (!enabled || !data || data.workout_paused) return;
   const name = currentExercise();
   if (name !== lastExercise) {
     lastExercise = name;
     lastRep = 0;
     lastHoldMilestone = 0;
     lastCueKey = "";
     say("Switching to " + prettyExercise(name) + ". " +
       (EXERCISE_TIPS[name] || "Focus on a steady pace and controlled movement."));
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
     const milestone = [10, 20, 30, 45, 60, 90, 120].find(v => seconds >= v && v > lastHoldMilestone);
     if (milestone) {
       lastHoldMilestone = milestone;
       say(HOLD_LINES[(milestone / 10 + 1) % HOLD_LINES.length](milestone));
     }
   }
   const feedback = Array.isArray(data.feedback) ? data.feedback : [];
   const cue = feedback.find(x => x && (x.type === "incorrect" || x.type === "warning" || x.type === "error") && x.message);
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
     say("Workout paused. Relax your muscles and take a comfortable breath.");
   } else {
     say("Session complete. Well done on showing up. Recover, hydrate, and return when you're ready.");
   }
 }
 if (toggle) toggle.addEventListener("click", () => enable(!enabled));
 if (repeat) repeat.addEventListener("click", () => enabled ? say(lastMessage || "Your coach is ready.") : enable(true));
 if (exerciseSelect) exerciseSelect.addEventListener("change", () => {
   lastExercise = currentExercise();
   lastRep = 0;
   lastHoldMilestone = 0;
   lastCueKey = "";
   if (enabled) say("New exercise selected: " + prettyExercise(lastExercise) + ". " +
     (EXERCISE_TIPS[lastExercise] || "Keep your movement smooth and controlled."));
 });
 if (status) status.textContent = supported ? "Voice coach is off — tap to enable" : "Speech is not supported in this browser";
 if (toggle && !supported) toggle.disabled = true;
 window.fitMitraVoiceCoach = { onAnalysis, onWorkoutState, isEnabled: () => enabled };
})();