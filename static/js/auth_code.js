/* One-time code step shared by /dang-nhap and /tai-khoan. */
(function () {
  "use strict";
  var EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
  var NETWORK_ERROR = "Không thể kết nối máy chủ, vui lòng thử lại.";

  async function post(url, body) {
    var res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "Accept": "application/json" },
      body: JSON.stringify(body || {})
    });
    var data = await res.json().catch(function () { return {}; });
    return { ok: Boolean(res.ok && data.ok), status: res.status, data: data };
  }

  function setup(root) {
    var choose = root.querySelector("[data-code-choose]");
    var step = root.querySelector("[data-code-step]");
    if (!choose || !step) return;
    var emailForm = root.querySelector("[data-code-email-form]");
    var emailInput = root.querySelector("[data-code-email]");
    var telegramBtn = root.querySelector("[data-code-telegram]");
    var hint = step.querySelector("[data-code-hint]");
    var botLink = step.querySelector("[data-code-bot]");
    var input = step.querySelector("#authCodeInput");
    var submitBtn = step.querySelector("[data-code-submit]");
    var resendBtn = step.querySelector("[data-code-resend]");
    var backBtn = step.querySelector("[data-code-back]");
    var feedback = root.querySelector("[data-code-feedback]");
    var next = root.dataset.next || "/tai-khoan";
    var channel = "";
    var busy = false;
    var timer = 0;

    function say(message, kind) {
      feedback.hidden = !message;
      feedback.className = "dth-auth-feedback" + (message ? " dth-auth-alert" + (kind === "ok" ? " dth-auth-alert--ok" : "") : "");
      feedback.setAttribute("role", kind === "error" ? "alert" : "status");
      feedback.textContent = message || "";
    }

    function setBusy(btn, on, label) {
      busy = on;
      if (!btn) return;
      if (on) {
        btn.dataset.label = btn.textContent;
        btn.textContent = label;
        btn.setAttribute("aria-busy", "true");
      } else if (btn.dataset.label) {
        btn.textContent = btn.dataset.label;
        delete btn.dataset.label;
        btn.removeAttribute("aria-busy");
      }
      btn.disabled = on;
    }

    function invalid(field, on) {
      if (!field) return;
      if (on) {
        field.setAttribute("aria-invalid", "true");
        field.focus();
        if (field === input) input.select();
      } else {
        field.removeAttribute("aria-invalid");
      }
    }

    function countdown(seconds) {
      window.clearInterval(timer);
      var left = seconds;
      function tick() {
        resendBtn.disabled = left > 0;
        resendBtn.textContent = left > 0 ? "Gửi lại mã (" + left + "s)" : "Gửi lại mã";
        if (left <= 0) window.clearInterval(timer);
        left -= 1;
      }
      tick();
      if (seconds > 0) timer = window.setInterval(tick, 1000);
    }

    function showStep(info, resendAfter) {
      channel = info.channel;
      choose.hidden = true;
      step.hidden = false;
      input.value = "";
      invalid(input, false);
      var isTelegram = channel === "telegram";
      botLink.hidden = !isTelegram;
      if (isTelegram) {
        botLink.href = info.url;
        hint.textContent = "1. Mở bot @" + info.bot + " và bấm Bắt đầu. 2. Quay lại đây, nhập mã 6 số bot gửi cho bạn. Mã có hiệu lực trong 10 phút.";
      } else {
        hint.textContent = "Nhập mã 6 số đã gửi tới " + info.email + ". Mã có hiệu lực trong 10 phút, hãy kiểm tra cả mục Spam.";
      }
      // The email address is only in this field, so a reloaded page has to go back to resend.
      resendBtn.hidden = isTelegram || !(emailInput && emailInput.value);
      countdown(isTelegram ? 0 : resendAfter || 0);
    }

    function showChoose() {
      window.clearInterval(timer);
      channel = "";
      step.hidden = true;
      choose.hidden = false;
    }

    async function requestEmail(btn) {
      if (busy) return;
      var email = (emailInput.value || "").trim();
      if (!EMAIL_RE.test(email)) {
        say("Vui lòng nhập địa chỉ email hợp lệ.", "error");
        invalid(emailInput, true);
        return;
      }
      invalid(emailInput, false);
      say("");
      setBusy(btn, true, "Đang gửi mã...");
      var result = null;
      try {
        result = await post(root.dataset.emailUrl, { email: email, next: next });
      } catch (_) {}
      setBusy(btn, false);
      if (!result) return say(NETWORK_ERROR, "error");
      if (!result.ok) {
        say(result.data.error || NETWORK_ERROR, "error");
        if (result.status === 400) invalid(emailInput, true);
        return;
      }
      if (result.data.linked) return window.location.reload();
      showStep(result.data, result.data.resend_after);
      say(result.data.message, "ok");
      input.focus();
    }

    async function startTelegram() {
      if (busy) return;
      say("");
      setBusy(telegramBtn, true, "Đang chuẩn bị...");
      var result = null;
      try {
        result = await post(root.dataset.telegramUrl, { next: next });
      } catch (_) {}
      setBusy(telegramBtn, false);
      if (!result) return say(NETWORK_ERROR, "error");
      if (!result.ok) return say(result.data.error || NETWORK_ERROR, "error");
      if (result.data.linked) return window.location.reload();
      showStep(result.data);
      botLink.focus();
    }

    async function verify() {
      if (busy) return;
      var code = (input.value || "").replace(/[\s-]+/g, "");
      if (!/^[0-9]{6}$/.test(code)) {
        say("Mã gồm đúng 6 chữ số.", "error");
        invalid(input, true);
        return;
      }
      invalid(input, false);
      say("");
      setBusy(submitBtn, true, "Đang kiểm tra...");
      var result = null;
      try {
        result = await post(root.dataset.verifyUrl, { code: code });
      } catch (_) {}
      if (result && result.ok) {
        say(result.data.message || "Đăng nhập thành công, đang chuyển trang...", "ok");
        window.setTimeout(function () {
          window.location.assign(result.data.redirect || "/tai-khoan");
        }, result.data.message ? 1400 : 0);
        return;
      }
      setBusy(submitBtn, false);
      if (!result) return say(NETWORK_ERROR, "error");
      if (result.data.code === "expired" || result.data.code === "conflict") {
        showChoose();
        say(result.data.error, "error");
        return;
      }
      say(result.data.error || NETWORK_ERROR, "error");
      if (result.data.code === "not_sent") botLink.focus();
      else invalid(input, true);
    }

    if (emailForm) {
      emailForm.addEventListener("submit", function (e) {
        e.preventDefault();
        requestEmail(emailForm.querySelector('[type="submit"]'));
      });
      emailInput.addEventListener("input", function () {
        if (emailInput.hasAttribute("aria-invalid") && EMAIL_RE.test(emailInput.value.trim())) {
          invalid(emailInput, false);
          say("");
        }
      });
    }
    if (telegramBtn) telegramBtn.addEventListener("click", startTelegram);
    step.addEventListener("submit", function (e) {
      e.preventDefault();
      verify();
    });
    input.addEventListener("input", function () {
      invalid(input, false);
      if (/^[0-9]{6}$/.test(input.value.replace(/[\s-]+/g, ""))) verify();
    });
    resendBtn.addEventListener("click", function () {
      requestEmail(resendBtn);
    });
    backBtn.addEventListener("click", function () {
      say("");
      showChoose();
    });

    var pending = null;
    try { pending = JSON.parse(root.dataset.pending || "null"); } catch (_) {}
    if (pending) showStep(pending);
  }

  document.querySelectorAll("[data-code-flow]").forEach(setup);
})();
