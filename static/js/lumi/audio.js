/* Every sound of LUMI, synthesised with Web Audio: no files. Nothing plays before the customer has touched the
   page, and the choice to mute is remembered on this device. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});
  const KEY = "lumi.sound";

  function remember(key, value) {
    try { root.localStorage.setItem(key, value); } catch (error) { /* private mode: the choice lasts for this visit */ }
  }
  function recall(key) {
    try { return root.localStorage.getItem(key); } catch (error) { return null; }
  }

  function createAudio() {
    let context = null, out = null, hiss = null, purr = null;
    let muted = recall(KEY) === "off";

    /** Call from a real touch or key press. Browsers refuse sound before that. */
    function unlock() {
      if (muted) return;
      if (!context) {
        const Context = root.AudioContext || root.webkitAudioContext;
        if (!Context) return;
        context = new Context();
        out = context.createGain();
        out.gain.value = 0.42;
        const limit = context.createDynamicsCompressor();
        out.connect(limit).connect(context.destination);
        const length = context.sampleRate;
        hiss = context.createBuffer(1, length, length);
        const data = hiss.getChannelData(0);
        for (let i = 0; i < length; i++) data[i] = Math.random() * 2 - 1;
      }
      if (context.state === "suspended") context.resume();
    }

    const ready = () => Boolean(context) && !muted && context.state !== "closed";

    /** One soft tone that may glide from one pitch to another. */
    function tone(from, to, length, o = {}) {
      if (!ready()) return;
      const start = context.currentTime + (o.after || 0);
      const osc = context.createOscillator(), gain = context.createGain();
      osc.type = o.type || "sine";
      osc.frequency.setValueAtTime(from, start);
      osc.frequency.exponentialRampToValueAtTime(Math.max(20, to), start + length);
      gain.gain.setValueAtTime(0.0001, start);
      gain.gain.exponentialRampToValueAtTime(o.volume || 0.3, start + Math.min(0.02, length / 4));
      gain.gain.exponentialRampToValueAtTime(0.0001, start + length);
      osc.connect(gain).connect(out);
      osc.start(start);
      osc.stop(start + length + 0.02);
    }

    function noise(length, frequency, o = {}) {
      if (!ready()) return;
      const start = context.currentTime + (o.after || 0);
      const source = context.createBufferSource(), filter = context.createBiquadFilter(), gain = context.createGain();
      source.buffer = hiss;
      filter.type = o.filter || "bandpass";
      filter.frequency.setValueAtTime(frequency, start);
      if (o.to) filter.frequency.exponentialRampToValueAtTime(o.to, start + length);
      filter.Q.value = o.q || 1.2;
      gain.gain.setValueAtTime(0.0001, start);
      gain.gain.exponentialRampToValueAtTime(o.volume || 0.2, start + length * 0.25);
      gain.gain.exponentialRampToValueAtTime(0.0001, start + length);
      source.connect(filter).connect(gain).connect(out);
      source.start(start, Math.random() * 0.4, length + 0.05);
    }

    const chord = (notes, gap, length, o) => notes.forEach((n, i) => tone(n, n, length, { ...o, after: ((o && o.after) || 0) + i * gap }));
    const VOICE = { joy: 620, love: 540, hungry: 430, sleepy: 300, battle: 700, proud: 500, wink: 660 };

    const sounds = {
      tick: () => tone(880, 1180, 0.06, { volume: 0.12 }),
      poke: (zone) => {
        const base = { head: 520, belly: 330, badge: 660, engine: 210 }[zone] || 420;
        tone(base, base * 1.9, 0.09, { type: "triangle", volume: 0.3 });
        tone(base * 1.7, base * 0.85, 0.16, { after: 0.08, volume: 0.2 });
        if (zone === "engine") noise(0.3, 300, { to: 1400, volume: 0.16 });
        if (zone === "badge") chord([1320, 1760], 0.06, 0.22, { volume: 0.12, after: 0.05 });
      },
      sparkle: () => tone(1200 + Math.random() * 900, 2000, 0.12, { volume: 0.05 }),
      whoosh: () => noise(0.5, 500, { to: 2600, volume: 0.1 }),
      chew: () => { noise(0.09, 900, { volume: 0.24, q: 2.4 }); tone(230, 150, 0.08, { type: "triangle", volume: 0.16 }); },
      gulp: () => { tone(320, 130, 0.14, { volume: 0.32 }); tone(190, 420, 0.12, { after: 0.13, volume: 0.2 }); },
      yum: () => chord([523, 659, 784], 0.08, 0.26, { type: "triangle", volume: 0.18 }),
      fire: () => { noise(0.7, 250, { to: 1900, volume: 0.24, filter: "lowpass" }); chord([392, 523, 698], 0.07, 0.24, { type: "sawtooth", volume: 0.06 }); },
      charge: () => { tone(180, 1100, 0.55, { type: "triangle", volume: 0.16 }); chord([1047, 1568], 0.09, 0.2, { after: 0.5, volume: 0.14 }); },
      bubbles: () => { for (let i = 0; i < 6; i++) tone(500 + Math.random() * 700, 1100 + Math.random() * 700, 0.09, { after: i * 0.16 + Math.random() * 0.07, volume: 0.1 }); },
      scan: () => { tone(320, 1280, 1.2, { volume: 0.07 }); noise(1.6, 3000, { to: 900, volume: 0.05 }); },
      lullaby: () => chord([659, 523, 440, 392], 0.24, 0.6, { volume: 0.14 }),
      wake: () => { tone(300, 720, 0.2, { type: "triangle", volume: 0.2 }); chord([784, 988, 1175], 0.09, 0.24, { after: 0.16, volume: 0.14 }); },
      arrive: (index) => { const n = [523, 659, 784][index]; tone(n, n, 0.45, { type: "triangle", volume: 0.18 }); tone(n * 2, n * 2, 0.3, { after: 0.06, volume: 0.07 }); },
      star: (step) => tone(660 * Math.pow(1.0595, step * 2), 990, 0.13, { volume: 0.1 }),
      coin: () => chord([988, 1319], 0.08, 0.3, { type: "triangle", volume: 0.17 }),
      hit: (streak) => chord([660 + streak * 45, 990 + streak * 60], 0.05, 0.14, { type: "triangle", volume: 0.2 }),
      miss: () => tone(240, 150, 0.18, { type: "triangle", volume: 0.2 }),
      level: () => { chord([523, 659, 784, 1047, 1319], 0.11, 0.42, { type: "triangle", volume: 0.18 }); chord([523, 784, 1047], 0, 1.1, { after: 0.6, volume: 0.1 }); },
      // --- The arena: every weapon system has its own voice ---
      slash: (heavy) => { noise(0.16, 2600, { to: 700, volume: heavy ? 0.3 : 0.2, q: 0.8 }); tone(1500, 420, 0.12, { type: "sawtooth", volume: 0.05 }); },
      laser: () => { tone(1700, 240, 0.24, { type: "sawtooth", volume: 0.09 }); tone(3200, 500, 0.16, { type: "square", volume: 0.03 }); noise(0.12, 4200, { volume: 0.08 }); },
      sweep: () => { noise(0.34, 500, { to: 2100, volume: 0.26, q: 0.7 }); tone(260, 90, 0.3, { type: "sawtooth", volume: 0.06, after: 0.05 }); },
      orb: () => { chord([740, 988, 1245], 0.07, 0.2, { volume: 0.1 }); noise(0.3, 1100, { to: 300, volume: 0.1, after: 0.16 }); },
      arrow: () => { tone(420, 1500, 0.07, { type: "triangle", volume: 0.18 }); noise(0.15, 3400, { to: 1500, volume: 0.13, after: 0.03 }); },
      bash: () => { tone(170, 60, 0.26, { type: "triangle", volume: 0.42 }); noise(0.14, 420, { volume: 0.24, q: 0.7 }); chord([1180, 1760], 0.02, 0.3, { volume: 0.06, after: 0.03 }); },
      impact: (critical) => { tone(critical ? 210 : 160, 55, critical ? 0.28 : 0.16, { type: "triangle", volume: critical ? 0.4 : 0.24 }); noise(critical ? 0.2 : 0.1, critical ? 900 : 600, { volume: critical ? 0.24 : 0.14, q: 0.7 }); },
      magic: () => { chord([523, 784, 1047, 1568], 0.05, 0.28, { type: "triangle", volume: 0.11 }); noise(0.4, 1800, { to: 5200, volume: 0.05 }); },
      heal: () => chord([659, 880, 1175], 0.08, 0.3, { volume: 0.12 }),
      ring: () => { tone(220, 880, 0.5, { type: "triangle", volume: 0.12 }); tone(110, 440, 0.6, { volume: 0.12 }); },
      perfect: () => { chord([1047, 1319, 1568, 2093], 0.045, 0.34, { type: "triangle", volume: 0.16 }); noise(0.3, 5200, { volume: 0.06 }); },
      ultimate: () => { tone(80, 640, 0.75, { type: "sawtooth", volume: 0.1 }); noise(0.9, 300, { to: 5200, volume: 0.2, q: 0.6 }); chord([392, 523, 659, 784], 0.03, 1.1, { after: 0.55, type: "triangle", volume: 0.1 }); },
      blast: () => { noise(0.9, 900, { to: 90, volume: 0.42, filter: "lowpass" }); tone(130, 34, 0.8, { type: "triangle", volume: 0.42 }); },
      victory: () => { chord([523, 659, 784, 1047], 0.13, 0.36, { type: "triangle", volume: 0.18 }); chord([1047, 1319, 1568], 0, 0.9, { after: 0.52, type: "triangle", volume: 0.11 }); },
      defeat: () => chord([392, 349, 311, 262], 0.19, 0.46, { type: "triangle", volume: 0.15 }),
      // --- Forge and star egg ---
      hammer: () => { tone(2100, 1600, 0.12, { type: "square", volume: 0.07 }); tone(190, 70, 0.12, { type: "triangle", volume: 0.36 }); noise(0.08, 3200, { volume: 0.18 }); },
      tempered: () => { chord([784, 1047, 1319, 1568], 0.07, 0.4, { type: "triangle", volume: 0.16 }); noise(0.5, 2400, { to: 6400, volume: 0.06 }); },
      fizzle: () => { noise(0.5, 1400, { to: 260, volume: 0.16 }); tone(330, 140, 0.34, { type: "triangle", volume: 0.16 }); },
      crack: (step = 0) => { noise(0.07, 2200 + step * 500, { volume: 0.3, q: 2 }); tone(620 + step * 90, 240, 0.08, { type: "triangle", volume: 0.2 }); },
      reveal: (rank = 0) => chord([523, 659, 784, 988, 1175, 1568].slice(0, 3 + rank), 0.09, 0.5, { type: "triangle", volume: 0.15 }),
      shutter: () => { noise(0.05, 3200, { volume: 0.22, q: 2 }); noise(0.06, 2200, { volume: 0.18, q: 2, after: 0.09 }); },
      error: () => chord([330, 262], 0.12, 0.2, { type: "triangle", volume: 0.16 }),
      /** One syllable of LUMI's voice. */
      talk: (emotion, asleep) => {
        const base = (VOICE[emotion] || 560) * (asleep ? 0.62 : 1) * (0.9 + Math.random() * 0.24);
        tone(base, base * (Math.random() < 0.5 ? 1.18 : 0.88), 0.07, { type: "triangle", volume: asleep ? 0.06 : 0.12 });
      },
    };

    /** A low purr while LUMI is stroked. */
    function setPurr(on) {
      if (on && ready() && !purr) {
        const osc = context.createOscillator(), beat = context.createOscillator(), depth = context.createGain(), gain = context.createGain();
        osc.type = "triangle";
        osc.frequency.value = 74;
        beat.frequency.value = 21;
        depth.gain.value = 0.05;
        gain.gain.value = 0;
        gain.gain.linearRampToValueAtTime(0.09, context.currentTime + 0.12);
        beat.connect(depth).connect(gain.gain);
        osc.connect(gain).connect(out);
        osc.start();
        beat.start();
        purr = { osc, beat, gain };
      } else if (!on && purr) {
        const { osc, beat, gain } = purr, end = context.currentTime + 0.2;
        gain.gain.cancelScheduledValues(context.currentTime);
        gain.gain.setTargetAtTime(0, context.currentTime, 0.05);
        osc.stop(end);
        beat.stop(end);
        purr = null;
      }
    }

    const events = new AbortController();
    document.addEventListener("visibilitychange", () => {
      if (!context) return;
      if (document.hidden) { setPurr(false); context.suspend(); } else if (!muted) context.resume();
    }, { signal: events.signal });

    return {
      unlock,
      play(name, ...args) { if (ready()) sounds[name](...args); },
      purr: setPurr,
      get muted() { return muted; },
      get started() { return Boolean(context); },
      setMuted(value) {
        muted = value;
        remember(KEY, muted ? "off" : "on");
        if (muted) { setPurr(false); if (context) context.suspend(); } else unlock();
      },
      dispose() {
        events.abort();
        if (context) context.close();
        context = null;
      },
    };
  }

  Object.assign(LUMI, { createAudio, remember, recall });
})(typeof window === "undefined" ? globalThis : window);
