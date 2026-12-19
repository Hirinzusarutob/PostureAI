(function () {
 "use strict";
 const speech = window.speechSynthesis;
 const toggle = document.getElementById("voiceCoachToggle");
 const repeat = document.getElementById("voiceCoachRepeat");
 const status = document.getElementById("voiceCoachStatus");
 const supported = !!(speech && window.SpeechSynthesisUtterance);
 let enabled = false, lastMessage = "", lastRep = 0, lastCue = "", lastCueAt = 0;
 function say(message, priority) {
   if (!enabled || !supported || !message) return;
   const text = String(message).replace(/<[^>]*>/g, "").trim().slice(0, 180);
   if (!text) return;
   lastMessage = text;
   speech.cancel();
   const utterance = new SpeechSynthesisUtterance(text);
   utterance.lang = "en-IN"; utterance.rate = 1.02; utterance.pitch = 1.02; utterance.volume = 0.9;
   const voices = speech.getVoices ? speech.getVoices() : [];
   const indianVoice = voices.find(v => /^en-IN$/i.test(v.lang));
   if (indianVoice) utterance.voice = indianVoice;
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
   if (!enabled) { if (supported) speech.cancel(); if (status) status.textContent = "Voice coach is off"; return; }
   say("Your FITMITRA voice coach is ready. Start your workout when you are ready.", true);
 }
 function onAnalysis(data) {
   if (!enabled || !data || data.workout_paused) return;
   const isHold = data.tracking_mode === "hold" || data.exercise_type === "plank";
   if (!isHold) {
     const reps = Math.max(0, Number(data.rep_count || 0));
     if (reps > lastRep) { lastRep = reps; say(reps + (reps === 1 ? " repetition. Good start!" : " repetitions. Great work!"), true); }
   } else {
     const seconds = Math.floor(Number(data.hold_seconds || 0));
     if ([10,30,60].includes(seconds) && seconds !== lastRep) { lastRep = seconds; say(seconds + " seconds. Keep breathing steadily.", true); }
   }
   const feedback = Array.isArray(data.feedback) ? data.feedback : [];
   const cue = feedback.find(x => x && (x.type === "incorrect" || x.type === "warning") && x.message);
   if (cue && cue.message && cue.message !== lastCue && Date.now() - lastCueAt > 3200) {
     lastCue = cue.message; lastCueAt = Date.now(); say(cue.message, true);
   }
 }
 function onWorkoutState(active, paused) {
   if (!enabled) return;
   if (active && !paused) { lastRep = 0; say("Workout started. I will count your repetitions and give form tips.", true); }
   else if (active && paused) say("Workout paused. Take a breath.", true);
   else say("Workout finished. Great effort. Take a moment to recover.", true);
 }
 if (toggle) toggle.addEventListener("click", () => enable(!enabled));
 if (repeat) repeat.addEventListener("click", () => enabled ? say(lastMessage || "Your voice coach is ready.", true) : enable(true));
 if (status) status.textContent = supported ? "Voice coach is off — tap to enable" : "Speech is not supported in this browser";
 if (toggle && !supported) toggle.disabled = true;
 window.fitMitraVoiceCoach = { onAnalysis, onWorkoutState, isEnabled: () => enabled };
})();