/* Small building blocks of the screen: elements, icons, sheets, toasts, counting numbers. */
(function (root) {
  "use strict";

  const LUMI = (root.LUMI = root.LUMI || {});

  /** Build an element. Text always goes in as text, never as markup. */
  function h(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(props)) {
      if (value === undefined || value === null || value === false) continue;
      if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
      else if (name === "class") node.className = value;
      else node.setAttribute(name, value === true ? "" : value);
    }
    node.append(...children.flat().filter((child) => child !== null && child !== undefined && child !== false));
    return node;
  }

  function icon(name, extra = "") {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", `icon ${extra}`.trim());
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", `#i-${name}`);
    svg.appendChild(use);
    return svg;
  }

  const number = (value) => Number(value).toLocaleString("vi-VN");

  /** "2 giờ 10 phút", or "2g10" where there is little room. */
  function duration(seconds, short) {
    const total = Math.max(1, Math.ceil(seconds));
    const hours = Math.floor(total / 3600), minutes = Math.floor((total % 3600) / 60), rest = total % 60;
    if (short) return hours ? `${hours}g${String(minutes).padStart(2, "0")}` : `${minutes}:${String(rest).padStart(2, "0")}`;
    if (hours) return minutes ? `${hours} giờ ${minutes} phút` : `${hours} giờ`;
    return minutes ? `${minutes} phút` : `${rest} giây`;
  }

  /** Count a number up or down to its real value. It always ends on ``to``. */
  function countTo(node, to, seconds = 0.8) {
    const from = Number(node.dataset.value || 0);
    node.dataset.value = to;
    root.cancelAnimationFrame(node.countFrame);
    if (from === to || !seconds) { node.textContent = number(to); return; }
    const start = performance.now();
    const step = (now) => {
      const t = Math.min(1, (now - start) / seconds / 1000);
      node.textContent = number(Math.round(from + (to - from) * (1 - Math.pow(1 - t, 3))));
      if (t < 1) node.countFrame = root.requestAnimationFrame(step);
    };
    node.countFrame = root.requestAnimationFrame(step);
  }

  function createToasts(host) {
    return function toast(text, { kind = "info", action, seconds = 4 } = {}) {
      const node = h("div", { class: "toast", "data-kind": kind, role: kind === "error" ? "alert" : "status" },
        icon({ info: "star", good: "check", error: "alert" }[kind]), h("span", {}, text),
        action && h("button", { type: "button", onclick: () => { node.remove(); action.run(); } }, action.label));
      host.replaceChildren(node);  // One message at a time: a pile of them would cover LUMI.
      root.setTimeout(() => node.remove(), seconds * 1000);
      return () => node.remove();
    };
  }

  /** The drawer. One is open at a time, with an optional second page inside; Back leaves the page first. */
  function createSheets({ host, under, layers, onChange, audio, haptic }) {
    let open = null;

    function close(quiet) {
      if (!open) return;
      const { node, layer, page, onClose, back } = open;
      open = null;
      if (page) layers.pop(page);
      layers.pop(layer);
      under.inert = false;
      node.dataset.open = "false";
      const gone = () => node.remove();
      node.addEventListener("transitionend", gone, { once: true });
      root.setTimeout(gone, 400);
      if (onClose) onClose();
      onChange();
      if (!quiet && back && back.isConnected) back.focus({ preventScroll: true });
    }

    /** ``build(sheet)`` returns the content. ``sheet.page(...)`` shows a detail page over the list. */
    function show({ id, title, build, onClose, tools, up }) {  // ``up`` opens the screen this one was reached from
      const back = document.activeElement;
      if (open) close(true);
      const body = h("div", { class: "sheet-body" });
      const heading = h("h2", { class: "sheet-title", id: "sheet-title", tabindex: "-1" }, title);
      const backButton = h("button", { type: "button", class: "icon-button sheet-back", "aria-label": "Quay lại danh sách", hidden: !up, onclick: () => (open && open.page ? leavePage() : up()) }, icon("back"));
      const head = h("div", { class: "sheet-head" }, h("span", { class: "sheet-grip", "aria-hidden": "true" }), backButton, heading, tools,
        h("button", { type: "button", class: "icon-button", "aria-label": `Đóng ${title}`, onclick: () => close() }, icon("close")));
      const node = h("section", { class: `sheet sheet-${id}`, role: "dialog", "aria-labelledby": "sheet-title", "data-open": "false" }, head, body);
      const layer = { close: () => (up ? up() : close()) };
      let onLeave = null;

      function leavePage() {
        if (!open || !open.page) return;
        layers.pop(open.page);
        open.page = null;
        backButton.hidden = !up;
        heading.textContent = title;
        const done = onLeave;
        onLeave = null;
        if (done) done();
        sheet.refresh();
        heading.focus({ preventScroll: true });
      }

      const sheet = {
        id, node, body,
        get isOpen() { return Boolean(open) && open.node === node; },
        get inPage() { return Boolean(open && open.page); },
        refresh() {
          if (!sheet.isOpen) return;
          const top = body.scrollTop;
          const focused = body.contains(document.activeElement) ? document.activeElement.dataset.key : "";
          body.replaceChildren(...[].concat(open.page ? open.page.build() : build(sheet)));
          body.scrollTop = top;
          if (focused) { const again = body.querySelector(`[data-key="${root.CSS.escape(focused)}"]`); if (again) again.focus({ preventScroll: true }); }
          onChange();
        },
        page(name, buildPage, leave) {
          const first = !open.page;
          if (first) { open.page = { close: leavePage, build: buildPage }; layers.push(open.page); } else open.page.build = buildPage;
          onLeave = leave || null;
          heading.textContent = name;
          backButton.hidden = false;
          sheet.refresh();
          body.scrollTop = 0;
          if (first) heading.focus({ preventScroll: true });
        },
        leavePage,
        close: () => close(),
      };
      open = { node, layer, page: null, back, onClose: () => { if (onLeave) onLeave(); if (onClose) onClose(); } };
      layers.push(layer);
      host.appendChild(node);
      under.inert = true;
      sheet.refresh();
      drag(head, node);
      void node.offsetHeight;  // the closed position must be drawn once, so the drawer slides
      node.dataset.open = "true";
      heading.focus({ preventScroll: true });
      audio.play("tick");
      haptic.select();
      onChange();
      return sheet;
    }

    /** Pull the head down to close. */
    function drag(head, node) {
      let from = null;
      head.addEventListener("pointerdown", (event) => {
        if (event.target.closest("button")) return;
        from = event.clientY;
        head.setPointerCapture(event.pointerId);
      });
      head.addEventListener("pointermove", (event) => {
        if (from !== null) node.style.translate = `0 ${Math.max(0, event.clientY - from)}px`;
      });
      const end = (event) => {
        if (from === null) return;
        const far = event.type === "pointerup" && event.clientY - from > 70;
        from = null;
        node.style.translate = "";
        if (far) close();
      };
      head.addEventListener("pointerup", end);
      head.addEventListener("pointercancel", end);
    }

    return { show, close, get current() { return open; } };
  }

  Object.assign(LUMI, { h, icon, number, duration, countTo, createToasts, createSheets });
})(typeof window === "undefined" ? globalThis : window);
