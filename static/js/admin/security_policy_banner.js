(function () {
  "use strict";
  const banner = document.getElementById("dashPasswordPolicyWarning");
  if (!banner || !window.AdminCore) return;
  window.AdminCore.adminFetch("/api/admin/2fa/status").then(data => {
    banner.hidden = !["weak", "unconfigured"].includes(data.password_policy);
  }).catch(() => { /* Keep a failed status check separate from a verified warning. */ });
})();
