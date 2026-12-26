/* What LUMI's state looks like. Pure data and blending: no three.js, no DOM, no network.

   | State     | Pose                    | Breath         | Eyes and mouth               | Orbit and light        | When touched            |
   |-----------|-------------------------|----------------|------------------------------|------------------------|-------------------------|
   | calm      | floats as the original  | even           | open, soft smile             | normal, gold           | leans to the finger     |
   | energetic | plump, arms wave        | deeper, faster | wide, open smile             | fast, bright           | big bounce              |
   | hungry    | slightly deflated       | shallow        | worried brows, small mouth   | slow, dim              | perks up for a moment   |
   | sleepy    | nods, headset droops    | long           | heavy lids                   | very slow, violet      | lids open half way      |
   | lonely    | small, looks at you     | quiet          | big eyes, worried brows      | a little slower        | cheeks light up         |
   | dirty     | leans, ill at ease      | even           | wry mouth, grey specks       | a little slower, dull  | hopes for a wash        |
   | asleep    | lies low, tilted        | slow and deep  | closed arcs, sleep bubble    | crawls, night light    | wiggles, stays asleep   |

   Layers, from weakest to strongest: mood < emotion of a spoken line < act (petted < playing < eating < bath
   < level up < poked). While asleep only the mouth and the tilt listen to emotions, so a chat never wakes LUMI. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});

  // Every number of the original idle animation is 1 or 0 here.
  const CALM = {
    bob: 1, bobSpeed: 1, tilt: 1, hop: 0, lift: 0, nod: 0, roll: 0,
    breath: 1, breathSpeed: 1, arms: 0.11, armSpeed: 2.8, sag: 0, puff: 0,
    eyeSize: 1, lid: 0, lidTilt: 0, arc: 0, doze: 0, heart: 0, wink: 0, brow: 0, frown: 0,
    smile: 1, smirk: 0, mouthOpen: 0, mouthRound: 0, mouthWidth: 1, drool: 0, cheek: 1, bubble: 0,
    orbit: 1, spin: 1, light: 0.9, night: 0, flame: 1, droop: 0, crown: 0,
    red: 0xfa, green: 0xc1, blue: 0x0a,
  };

  const color = (hex) => ({ red: hex >> 16, green: (hex >> 8) & 255, blue: hex & 255 });

  const MOODS = {
    calm: {},
    energetic: { bob: 1.3, bobSpeed: 1.35, hop: 0.03, arms: 0.17, armSpeed: 4.2, breath: 1.25, breathSpeed: 1.35, sag: -0.5,
      eyeSize: 1.07, smile: 1.15, mouthOpen: 0.3, cheek: 1.12, orbit: 1.75, spin: 1.5, light: 1.15, flame: 1.4 },
    hungry: { bob: 0.7, bobSpeed: 0.75, arms: 0.055, armSpeed: 1.8, breath: 0.7, breathSpeed: 0.8, sag: 1, nod: 0.07, brow: 0.85,
      lid: 0.12, smile: -0.35, mouthWidth: 0.72, cheek: 0.62, orbit: 0.65, spin: 0.7, light: 0.55, flame: 0.6, droop: 0.5 },
    sleepy: { bob: 0.6, bobSpeed: 0.55, tilt: 1.3, arms: 0.045, armSpeed: 1.3, breath: 1.25, breathSpeed: 0.6, sag: 0.35, nod: 0.11,
      lid: 0.5, smile: 0.35, mouthWidth: 0.7, cheek: 0.95, orbit: 0.38, spin: 0.45, light: 0.6, flame: 0.5, droop: 0.8, ...color(0x8b8cf8) },
    lonely: { bob: 0.75, bobSpeed: 0.8, arms: 0.07, armSpeed: 2, breath: 0.85, breathSpeed: 0.85, sag: 0.3, nod: 0.05, brow: 0.8,
      eyeSize: 1.1, smile: -0.12, mouthWidth: 0.62, cheek: 0.8, orbit: 0.75, spin: 0.8, light: 0.65, droop: 0.25, ...color(0x818cf8) },
    dirty: { bob: 0.85, bobSpeed: 0.9, tilt: 1.3, roll: 0.07, arms: 0.14, armSpeed: 3.6, sag: 0.25, brow: 0.45, lid: 0.18, smile: -0.2,
      mouthWidth: 0.78, cheek: 0.6, orbit: 0.75, spin: 0.8, light: 0.62, ...color(0xa8a29e) },
    asleep: { bob: 0.35, bobSpeed: 0.38, tilt: 0.5, lift: -0.2, nod: 0.1, roll: 0.13, arms: 0.025, armSpeed: 0.9, breath: 1.75,
      breathSpeed: 0.42, sag: 0.25, doze: 1, smile: 0.45, mouthWidth: 0.55, bubble: 1, cheek: 1.1, orbit: 0.2, spin: 0.25,
      light: 0.4, night: 1, flame: 0.2, droop: 1, ...color(0x8b8cf8) },
  };

  // The seven labels the server may send with a line. Each one differs in eyes, mouth and posture, not only in colour.
  const EMOTIONS = {
    joy: { arc: 1, smile: 1.25, mouthOpen: 0.8, mouthWidth: 1.15, roll: 0.05, hop: 0.07, arms: 0.2, armSpeed: 5, cheek: 1.25, light: 1.15,
      ...color(0xfac10a) },
    love: { heart: 1, smile: 1.2, mouthOpen: 0.2, mouthWidth: 0.95, roll: -0.12, cheek: 1.7, arms: 0.13, light: 1.2, ...color(0xfb7185) },
    hungry: { eyeSize: 1.16, brow: 0.8, smile: 0, mouthOpen: 0.42, mouthRound: 1, mouthWidth: 0.72, drool: 1, sag: 0.6, nod: 0.06,
      light: 0.9, ...color(0xfb923c) },
    sleepy: { lid: 0.6, smile: 0.2, mouthOpen: 0.95, mouthRound: 1, mouthWidth: 0.95, nod: -0.1, arms: 0.04, armSpeed: 1.2, droop: 0.7,
      orbit: 0.45, light: 0.6, ...color(0x8b8cf8) },
    battle: { lid: 0.32, lidTilt: 0.42, frown: 1, smile: 1.15, mouthOpen: 0.5, mouthWidth: 1.3, bob: 1.4, hop: 0.12, arms: 0.23, armSpeed: 6.5,
      flame: 2.2, orbit: 2.1, spin: 2, light: 1.4, sag: -0.4, ...color(0xfb5a4a) },
    proud: { arc: 1, smile: 0.95, smirk: 1, mouthWidth: 0.95, nod: -0.2, lift: 0.08, roll: -0.05, sag: -0.6, arms: 0.05, crown: 1, light: 1.35,
      ...color(0xfac10a) },
    wink: { wink: 1, smile: 1.15, smirk: 0.8, mouthOpen: 0.45, roll: 0.17, hop: 0.03, arms: 0.16, armSpeed: 4.4, light: 1.1, ...color(0x34d399) },
  };

  // Strongest last.
  const ACTS = {
    petted: { lid: 0.56, arc: 0, doze: 0, heart: 0, brow: 0, smile: 1.15, mouthOpen: 0, mouthWidth: 0.9, cheek: 1.6, breath: 1.2, light: 1.1, sag: 0 },
    playing: { eyeSize: 1.1, lid: 0, brow: 0, smile: 1.15, mouthOpen: 0.35, bob: 1.15, hop: 0.03, arms: 0.16, armSpeed: 4.5, sag: -0.2, light: 1.1 },
    waiting: { eyeSize: 1.14, lid: 0, arc: 0, brow: 0, smile: 0.9, mouthOpen: 0.95, mouthRound: 0.65, mouthWidth: 1.2, nod: -0.05, sag: 0, drool: 0 },
    chewing: { arc: 1, lid: 0, brow: 0, puff: 1, smile: 0.75, mouthOpen: 0, mouthWidth: 0.6, cheek: 1.35, sag: 0, drool: 0, light: 1.1 },
    bathing: { doze: 1, arc: 0, lid: 0, brow: 0, smile: 1.15, mouthOpen: 0.12, mouthWidth: 0.9, cheek: 1.35, nod: -0.07, tilt: 1.7, light: 1.2,
      ...color(0x34d399) },
    rising: { arc: 1, lid: 0, brow: 0, smile: 1.3, mouthOpen: 0.9, mouthWidth: 1.2, lift: 0.18, arms: 0.27, armSpeed: 6, sag: -0.6, crown: 1,
      orbit: 1.6, spin: 2.2, light: 1.6, night: 0, ...color(0xfac10a) },
    poked: { eyeSize: 1.24, lid: 0, arc: 0, doze: 0, heart: 0, wink: 0, smile: 0.3, mouthOpen: 0.42, mouthRound: 1, mouthWidth: 0.55 },
  };

  const WHILE_ASLEEP = new Set(["smile", "mouthOpen", "mouthRound", "mouthWidth", "roll", "cheek", "drool"]);
  const MOVES = ["bob", "hop", "arms", "tilt", "breath", "roll", "nod", "orbit", "spin"];
  const QUICK = { lid: 13, arc: 16, doze: 9, heart: 13, wink: 18, brow: 9, frown: 11, eyeSize: 15,
    mouthOpen: 20, mouthRound: 16, mouthWidth: 14, smile: 11, puff: 12, red: 4, green: 4, blue: 4, night: 1.6, light: 5, sag: 3, lift: 3.5 };

  function createMoods() {
    const pose = { ...CALM };
    const target = { ...CALM };
    const acts = {};
    let mood = "calm";
    let emotion = "";
    let reduced = false;
    let talkFor = 0;
    let talkAt = 0;

    function lay(layer, asleep) {
      for (const key in layer) if (!asleep || WHILE_ASLEEP.has(key)) target[key] = layer[key];
    }

    function update(dt) {
      const asleep = mood === "asleep" && !(acts.rising > 0);
      Object.assign(target, CALM, MOODS[mood]);
      if (emotion) lay(EMOTIONS[emotion], asleep);
      for (const name in ACTS) if (acts[name] > 0) lay(ACTS[name], asleep);
      for (const name in acts) if (acts[name] !== Infinity) acts[name] = Math.max(0, acts[name] - dt);
      if (asleep) target.mouthOpen *= 0.35;
      if (talkFor > 0) {  // Syllables: two sines never land on the same beat, so the mouth does not look mechanical.
        talkFor -= dt;
        talkAt += dt;
        const beat = Math.max(0, Math.sin(talkAt * 17) * 0.65 + Math.sin(talkAt * 9.3 + 1) * 0.45);
        target.mouthOpen = Math.max(0.05, target.mouthOpen * 0.45) + beat * (asleep ? 0.18 : 0.55);
      }
      if (reduced) for (const key of MOVES) target[key] *= key === "breath" ? 0.6 : 0.3;
      for (const key in pose) pose[key] += (target[key] - pose[key]) * (1 - Math.exp(-(QUICK[key] || 6) * dt));
      return pose;
    }

    return {
      pose,
      update,
      get mood() { return mood; },
      get asleep() { return mood === "asleep"; },
      setMood(name) { mood = MOODS[name] ? name : "calm"; },
      setEmotion(name) { emotion = EMOTIONS[name] ? name : ""; },
      /** Start an act for some seconds, or until ``end``. */
      act(name, seconds) { acts[name] = seconds === undefined ? Infinity : seconds; },
      end(name) { acts[name] = 0; },
      acting: (name) => acts[name] > 0,
      talk(seconds) { talkFor = seconds; },
      get talking() { return talkFor > 0; },
      setReducedMotion(on) { reduced = on; },
      /** Jump to the target without easing, for still images. */
      settle() { update(0); Object.assign(pose, target); },
    };
  }

  Object.assign(LUMI, { createMoods, MOODS: Object.keys(MOODS), EMOTIONS: Object.keys(EMOTIONS) });
})(typeof window === "undefined" ? globalThis : window);
