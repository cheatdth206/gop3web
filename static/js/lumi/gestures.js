/* Turns raw pointers into what the customer meant. One gesture at a time:

   | Gesture | Starts on | Fingers | Becomes this when                                          |
   |---------|-----------|---------|------------------------------------------------------------|
   | tap     | anything  | 1       | lifted within 350 ms and 10 px of the start                |
   | stroke  | LUMI      | 1       | moved more than 10 px, or held still for 350 ms            |
   | turn    | beside it | 1       | moved more than 10 px; a stroke that runs off LUMI turns   |
   | pinch   | anything  | 2       | the second finger lands, whatever the first was doing      |

   A cancelled pointer, a lost focus or a hidden page ends the gesture and counts as nothing. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});
  const SLOP = 10, HOLD = 350, OFF = 44;

  /** ``pick(x, y)`` tells what is under the finger. ``on`` has tap, stroke, strokeEnd, turn, turnEnd, pinch, look, start, end. */
  function createGestures(element, pick, on) {
    const fingers = new Map();
    let mode = "";       // "" | wait | stroke | turn | pinch | dead
    let first = null;    // {id, x, y, at, hit}
    let last = { x: 0, y: 0, at: 0 };
    let travel = 0, offAt = null, spread = 0, speed = 0, holdTimer = 0;

    const say = (name, ...args) => { if (on[name]) on[name](...args); };

    function finish() {
      root.clearTimeout(holdTimer);
      if (mode === "stroke") say("strokeEnd");
      if (mode === "turn") say("turnEnd", speed);
      mode = "";
      first = null;
    }

    /** Stop everything without a result. */
    function reset() {
      speed = 0;
      const busy = mode;
      finish();
      fingers.clear();
      if (busy) say("end");
    }

    function gap() {
      const [a, b] = [...fingers.values()];
      return Math.max(24, Math.hypot(a.x - b.x, a.y - b.y));
    }

    function down(event) {
      if (event.pointerType === "mouse" && event.button !== 0) return;
      if (fingers.size >= 2) return;
      try { element.setPointerCapture(event.pointerId); } catch (error) { /* the pointer is already gone */ }
      fingers.set(event.pointerId, { x: event.clientX, y: event.clientY });
      if (fingers.size === 2) {
        speed = 0;
        finish();
        mode = "pinch";
        spread = gap();
        return;
      }
      mode = "wait";
      travel = 0;
      speed = 0;
      offAt = null;
      first = { id: event.pointerId, x: event.clientX, y: event.clientY, at: event.timeStamp, hit: pick(event.clientX, event.clientY) };
      last = { x: event.clientX, y: event.clientY, at: event.timeStamp };
      say("start", first.hit, event.clientX, event.clientY);
      if (first.hit && first.hit.zone) {
        holdTimer = root.setTimeout(() => {
          if (mode !== "wait") return;
          mode = "stroke";
          say("stroke", { hit: first.hit, x: last.x, y: last.y, dx: 0, dy: 0 });
        }, HOLD);
      }
    }

    function move(event) {
      const finger = fingers.get(event.pointerId);
      if (!finger) {
        if (event.pointerType === "mouse") say("look", event.clientX, event.clientY);
        return;
      }
      const dx = event.clientX - finger.x, dy = event.clientY - finger.y;
      finger.x = event.clientX;
      finger.y = event.clientY;
      if (mode === "pinch") {
        const now = gap();
        say("pinch", spread / now);
        spread = now;
        return;
      }
      if (!first || event.pointerId !== first.id) return;
      travel += Math.hypot(dx, dy);
      const ms = Math.max(1, event.timeStamp - last.at);
      speed = speed * 0.6 + dx / ms * 1000 * 0.4;
      last = { x: event.clientX, y: event.clientY, at: event.timeStamp };
      say("look", event.clientX, event.clientY);
      if (mode === "wait" && Math.hypot(event.clientX - first.x, event.clientY - first.y) > SLOP) {
        root.clearTimeout(holdTimer);
        mode = first.hit && first.hit.zone ? "stroke" : "turn";
      }
      if (mode === "stroke") {
        const hit = pick(event.clientX, event.clientY);
        if (hit && hit.zone) {
          offAt = null;
          say("stroke", { hit, x: event.clientX, y: event.clientY, dx, dy });
        } else {  // Past the edge of LUMI by a finger's width: the customer is turning it.
          offAt = offAt || { x: event.clientX, y: event.clientY };
          if (Math.hypot(event.clientX - offAt.x, event.clientY - offAt.y) > OFF) {
            say("strokeEnd");
            mode = "turn";
          }
        }
      } else if (mode === "turn") {
        say("turn", dx, dy);
      }
    }

    function up(event) {
      if (!fingers.delete(event.pointerId)) return;
      if (mode === "pinch") {  // The finger that stays must not jump the camera or count as a tap.
        mode = fingers.size ? "dead" : "";
        if (!fingers.size) say("end");
        return;
      }
      if (event.timeStamp - last.at > 90) speed = 0;  // The finger rested before it was lifted: no fling.
      if (mode === "wait" && travel <= SLOP * 1.5 && event.timeStamp - first.at <= HOLD) {
        const hit = first.hit;
        finish();
        say("tap", hit, event.clientX, event.clientY);
      } else finish();
      say("end");
    }

    const events = new AbortController();
    const listen = (target, name, run, passive = true) => target.addEventListener(name, run, { signal: events.signal, passive });
    listen(element, "pointerdown", down);
    listen(element, "pointermove", move);
    listen(element, "pointerup", up);
    listen(element, "pointercancel", reset);
    listen(element, "lostpointercapture", (event) => { if (fingers.has(event.pointerId)) reset(); });
    listen(root, "blur", reset);
    listen(document, "visibilitychange", () => { if (document.hidden) reset(); });
    listen(element, "wheel", (event) => { event.preventDefault(); say("pinch", Math.exp(event.deltaY * 0.0009)); }, false);
    listen(element, "contextmenu", (event) => event.preventDefault(), false);

    return { reset, dispose() { reset(); events.abort(); }, get mode() { return mode; } };
  }

  Object.assign(LUMI, { createGestures });
})(typeof window === "undefined" ? globalThis : window);
