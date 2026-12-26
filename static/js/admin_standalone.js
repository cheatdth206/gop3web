/* Shared action handler for the server-rendered admin CRUD pages. */
(function () {
  'use strict';
  // On a phone every row is a card, and each cell needs its column's name beside it.
  document.querySelectorAll('.admin-standalone table').forEach((table) => {
    const names = [...table.querySelectorAll('thead th')].map((th) => th.textContent.trim());
    table.querySelectorAll('tbody tr').forEach((row) => [...row.cells].forEach((cell, index) => {
      if (!cell.hasAttribute('colspan') && names[index]) cell.dataset.label = names[index];
    }));
  });
  let pending = false;
  window.adminStandaloneMutation = async function (url, options, ui = {}) {
    if (pending) return;
    pending = true;
    const control = ui.control;
    const state = document.getElementById('adminStandaloneStatus');
    const localStatus = ui.statusId && document.getElementById(ui.statusId);
    const wasDisabled = control && control.disabled;
    let succeeded = false;
    function report(message, kind) {
      if (state) {
        state.textContent = message;
        state.dataset.kind = kind;
        state.hidden = false;
        state.setAttribute('role', kind === 'error' ? 'alert' : 'status');
      }
      if (localStatus) localStatus.textContent = message;
    }
    if (control) control.disabled = true;
    report(ui.pending || 'Đang lưu thay đổi...', 'pending');
    try {
      // adminFetch supplies the existing CSRF and auth headers and rejects
      // failed HTTP status, malformed JSON, and {ok:false}/{success:false}.
      const data = await window.adminFetch(url, options);
      if (data.ok !== true && data.success !== true) {
        throw new Error('Máy chủ chưa xác nhận thao tác thành công.');
      }
      report(ui.success || 'Thao tác thành công!', 'success');
      succeeded = true;
      window.location.reload();
    } catch (err) {
      const message = err?.message || 'Không thể lưu thay đổi. Vui lòng thử lại.';
      report(message, 'error');
      if (!err?.isAuthRedirect && typeof window.showToast === 'function') {
        window.showToast(message, 'error');
      }
    } finally {
      if (!succeeded) {
        pending = false;
        if (control) control.disabled = Boolean(wasDisabled);
      }
    }
  };
})();
