(() => {
  "use strict";

  const MAX_FILES = 5;
  const MAX_BYTES = 5 * 1024 * 1024;
  const MAX_EDGE = 1600;
  const QUALITY = 0.8;
  const ALLOWED_TYPES = new Set(["image/jpeg", "image/png", "image/webp"]);

  function escapeHtml(val) {
    return String(val == null ? "" : val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  // E2. Client-side canvas compression (long edge <= 1600px, quality 0.8)
  function compressImageOnCanvas(file) {
    return new Promise((resolve, reject) => {
      if (!file || !ALLOWED_TYPES.has(file.type)) {
        reject(new Error("Chỉ chấp nhận ảnh định dạng JPG, PNG hoặc WebP."));
        return;
      }
      if (file.size > MAX_BYTES) {
        reject(new Error("Ảnh vượt quá 5MB trước khi nén."));
        return;
      }

      const objUrl = URL.createObjectURL(file);
      const img = new Image();
      img.onload = () => {
        try {
          URL.revokeObjectURL(objUrl);
          let w = img.naturalWidth || img.width;
          let h = img.naturalHeight || img.height;
          if (!w || !h) {
            reject(new Error("Không thể đọc kích thước ảnh."));
            return;
          }
          const longest = Math.max(w, h);
          if (longest > MAX_EDGE) {
            const scale = MAX_EDGE / longest;
            w = Math.max(1, Math.round(w * scale));
            h = Math.max(1, Math.round(h * scale));
          }
          const canvas = document.createElement("canvas");
          canvas.width = w;
          canvas.height = h;
          const ctx = canvas.getContext("2d");
          if (!ctx) {
            reject(new Error("Trình duyệt không hỗ trợ nén ảnh."));
            return;
          }
          ctx.drawImage(img, 0, 0, w, h);
          const outMime = file.type === "image/png" ? "image/png" : "image/webp";
          canvas.toBlob(
            (blob) => {
              if (!blob) {
                reject(new Error("Nén ảnh thất bại, vui lòng thử lại."));
                return;
              }
              if (blob.size > MAX_BYTES) {
                reject(new Error("Ảnh sau nén vẫn lớn hơn 5MB."));
                return;
              }
              resolve({ blob, mime: blob.type || outMime, width: w, height: h });
            },
            outMime,
            QUALITY
          );
        } catch (err) {
          reject(err);
        }
      };
      img.onerror = () => {
        URL.revokeObjectURL(objUrl);
        reject(new Error("Tệp ảnh không hợp lệ hoặc bị hỏng."));
      };
      img.src = objUrl;
    });
  }

  function readMagicPrefixBase64(blob) {
    return new Promise((resolve) => {
      const reader = new FileReader();
      reader.onload = () => {
        const arr = new Uint8Array(reader.result || new ArrayBuffer(0));
        let bin = "";
        for (let i = 0; i < arr.length; i += 1) bin += String.fromCharCode(arr[i]);
        resolve(btoa(bin));
      };
      reader.onerror = () => resolve("");
      reader.readAsArrayBuffer(blob.slice(0, 16));
    });
  }

  // Direct XHR PUT with progress callback (never posts file through serverless API)
  function uploadDirectWithProgress(grantOrUrl, blob, mime, onProgress) {
    return new Promise((resolve, reject) => {
      const isObj = grantOrUrl && typeof grantOrUrl === "object";
      const uploadUrl = isObj ? String(grantOrUrl.upload_url || "") : String(grantOrUrl || "");
      const publicUrl = isObj && grantOrUrl.public_url ? String(grantOrUrl.public_url) : "";
      const method = isObj && grantOrUrl.method ? String(grantOrUrl.method).toUpperCase() : "PUT";
      const extraHeaders = isObj && grantOrUrl.headers && typeof grantOrUrl.headers === "object" ? grantOrUrl.headers : {};
      if (!uploadUrl) {
        reject(new Error("Thiếu URL tải ảnh trực tiếp."));
        return;
      }
      const xhr = new XMLHttpRequest();
      xhr.open(method, uploadUrl, true);
      let hasContentType = false;
      Object.keys(extraHeaders).forEach((k) => {
        if (k.toLowerCase() === "content-type") hasContentType = true;
        xhr.setRequestHeader(k, String(extraHeaders[k]));
      });
      if (!hasContentType) {
        xhr.setRequestHeader("Content-Type", mime);
      }
      xhr.upload.onprogress = (ev) => {
        if (ev.lengthComputable && typeof onProgress === "function") {
          onProgress(Math.round((ev.loaded / ev.total) * 100));
        }
      };
      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          const cleanFallback = publicUrl || uploadUrl.split("?")[0];
          try {
            const parsed = JSON.parse(xhr.responseText || "{}");
            resolve(parsed.url || cleanFallback);
          } catch {
            resolve(cleanFallback);
          }
        } else {
          reject(new Error("Tải ảnh lên kho lưu trữ thất bại."));
        }
      };
      xhr.onerror = () => reject(new Error("Lỗi kết nối khi tải ảnh."));
      xhr.send(blob);
    });
  }

  // Accessible Lightbox (E5)
  let lightboxUrls = [];
  let lightboxIdx = 0;

  function ensureLightbox() {
    let lb = document.getElementById("dthPhotoLightbox");
    if (lb) return lb;
    lb = document.createElement("div");
    lb.id = "dthPhotoLightbox";
    lb.className = "dth-lightbox";
    lb.setAttribute("role", "dialog");
    lb.setAttribute("aria-modal", "true");
    lb.setAttribute("aria-label", "Xem ảnh đánh giá phóng to");
    lb.hidden = true;
    lb.innerHTML =
      '<div class="dth-lightbox-inner">' +
        '<img id="dthLightboxImg" class="dth-lightbox-img" alt="Ảnh đánh giá khách hàng">' +
        '<div class="dth-lightbox-bar">' +
          '<button type="button" id="dthLbPrev" class="dth-lightbox-btn" aria-label="Ảnh trước">← Trước</button>' +
          '<span id="dthLbCounter" style="color:var(--color-primary-contrast);font-weight:700;">1 / 1</span>' +
          '<button type="button" id="dthLbNext" class="dth-lightbox-btn" aria-label="Ảnh sau">Sau →</button>' +
          '<button type="button" id="dthLbClose" class="dth-lightbox-btn" aria-label="Đóng xem ảnh">Đóng ✕</button>' +
        "</div>" +
      "</div>";
    document.body.appendChild(lb);

    function close() {
      lb.hidden = true;
    }
    function renderCurrent() {
      const img = document.getElementById("dthLightboxImg");
      const cnt = document.getElementById("dthLbCounter");
      if (img && lightboxUrls[lightboxIdx]) img.src = lightboxUrls[lightboxIdx];
      if (cnt) cnt.textContent = `${lightboxIdx + 1} / ${lightboxUrls.length}`;
    }

    lb.addEventListener("click", (e) => {
      if (e.target === lb) close();
    });
    lb.querySelector("#dthLbClose").addEventListener("click", close);
    lb.querySelector("#dthLbPrev").addEventListener("click", () => {
      if (!lightboxUrls.length) return;
      lightboxIdx = (lightboxIdx - 1 + lightboxUrls.length) % lightboxUrls.length;
      renderCurrent();
    });
    lb.querySelector("#dthLbNext").addEventListener("click", () => {
      if (!lightboxUrls.length) return;
      lightboxIdx = (lightboxIdx + 1) % lightboxUrls.length;
      renderCurrent();
    });
    document.addEventListener("keydown", (e) => {
      if (lb.hidden) return;
      if (e.key === "Escape") close();
    });
    lb._renderCurrent = renderCurrent;
    return lb;
  }

  function openLightbox(urls, startIdx) {
    if (!Array.isArray(urls) || !urls.length) return;
    lightboxUrls = urls;
    lightboxIdx = Math.max(0, Math.min(urls.length - 1, Number(startIdx) || 0));
    const lb = ensureLightbox();
    lb._renderCurrent();
    lb.hidden = false;
  }

  function initPhotoUploader() {
    const fileInput = document.getElementById("revPhotoInput");
    const grid = document.getElementById("revPhotoPreviewGrid");
    const statusEl = document.getElementById("revPhotoStatus");
    if (!fileInput || !grid) return;

    const items = []; // { id, previewUrl, blob, mime, width, height, uploadedUrl, progress, error }
    const chooseBtn = document.getElementById("revPhotoChoose");
    const countEl = document.getElementById("revPhotoCount");
    chooseBtn?.addEventListener("click", () => fileInput.click());

    function renderPreviews() {
      grid.innerHTML = "";
      if (countEl) countEl.textContent = items.length ? "Đã chọn " + items.length + " ảnh" : "Chưa chọn ảnh";
      if (chooseBtn) chooseBtn.disabled = items.length >= MAX_FILES;
      items.forEach((it, idx) => {
        const card = document.createElement("div");
        card.className = "dth-photo-thumb";
        card.innerHTML =
          `<img src="${it.previewUrl}" alt="Ảnh xem trước ${idx + 1}" loading="lazy" decoding="async">` +
          `<button type="button" class="dth-photo-remove" aria-label="Xóa ảnh ${idx + 1}">×</button>` +
          `<div class="dth-photo-progress"><span style="width:${it.progress || 0}%"></span></div>` +
          (it.error ? '<button type="button" class="dth-photo-retry">Thử lại</button>' : "");
        card.querySelector(".dth-photo-remove").addEventListener("click", () => {
          URL.revokeObjectURL(it.previewUrl);
          items.splice(idx, 1);
          renderPreviews();
        });
        const retryBtn = card.querySelector(".dth-photo-retry");
        if (retryBtn) {
          retryBtn.addEventListener("click", () => uploadSingleItem(it));
        }
        grid.appendChild(card);
      });
    }

    async function uploadSingleItem(it) {
      it.error = "";
      it.progress = 10;
      renderPreviews();
      const orderId = (document.getElementById("revOrderId")?.value || "").trim();
      const phone = (document.getElementById("revZaloLast4")?.value || "").trim();
      try {
        const magicB64 = await readMagicPrefixBase64(it.blob);
        const tokenRes = await fetch("/api/reviews/upload-token", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            order_id: orderId,
            phone,
            filename: it.name || "review.webp",
            content_type: it.mime,
            size_bytes: it.blob.size,
            magic_prefix_b64: magicB64,
          }),
        });
        const tokenData = await tokenRes.json().catch(() => ({}));
        if (!tokenRes.ok || !tokenData.ok || !tokenData.grant) {
          throw new Error(tokenData.error || "Không thể cấp liên kết tải ảnh.");
        }
        it.uploadedUrl = await uploadDirectWithProgress(
          tokenData.grant,
          it.blob,
          it.mime,
          (pct) => {
            it.progress = pct;
            renderPreviews();
          }
        );
        it.progress = 100;
        renderPreviews();
      } catch (err) {
        it.error = err && err.message ? err.message : "Tải ảnh thất bại.";
        it.progress = 0;
        if (statusEl) {
          statusEl.hidden = false;
          statusEl.textContent = it.error;
        }
        renderPreviews();
      }
    }

    fileInput.addEventListener("change", async () => {
      const selected = Array.from(fileInput.files || []);
      fileInput.value = "";
      if (statusEl) {
        statusEl.hidden = true;
        statusEl.textContent = "";
      }
      for (let i = 0; i < selected.length; i += 1) {
        if (items.length >= MAX_FILES) {
          if (statusEl) {
            statusEl.hidden = false;
            statusEl.textContent = `Tối đa ${MAX_FILES} ảnh cho mỗi đánh giá.`;
          }
          break;
        }
        try {
          const compressed = await compressImageOnCanvas(selected[i]);
          const entry = {
            name: selected[i].name,
            previewUrl: URL.createObjectURL(compressed.blob),
            blob: compressed.blob,
            mime: compressed.mime,
            width: compressed.width,
            height: compressed.height,
            uploadedUrl: "",
            progress: 0,
            error: "",
          };
          items.push(entry);
          renderPreviews();
        } catch (err) {
          if (statusEl) {
            statusEl.hidden = false;
            statusEl.textContent = err && err.message ? err.message : "Ảnh không hợp lệ.";
          }
        }
      }
    });

    window.DTHReviewPhotos = {
      getItems: () => items.slice(),
      clear: () => {
        items.forEach((it) => {
          try {
            if (it.previewUrl) URL.revokeObjectURL(it.previewUrl);
          } catch {}
        });
        items.length = 0;
        renderPreviews();
        if (statusEl) {
          statusEl.hidden = true;
          statusEl.textContent = "";
        }
      },
      uploadAll: async () => {
        for (const it of items) {
          if (!it.uploadedUrl) await uploadSingleItem(it);
        }
        const failed = items.find((it) => !it.uploadedUrl);
        if (failed) {
          throw new Error(failed.error || "Có ảnh tải lên thất bại. Vui lòng bấm Thử lại hoặc xóa ảnh lỗi.");
        }
        return items.map((it) => ({
          url: it.uploadedUrl,
          size_bytes: it.blob.size,
          mime: it.mime,
          width: it.width,
          height: it.height,
        }));
      },
      reloadGallery: () => loadPhotoReviewsGallery(),
      compressImageOnCanvas,
      openLightbox,
    };
  }

  // Wire gallery lightbox clicks on published photo reviews
  async function loadPhotoReviewsGallery() {
    const mount = document.getElementById("dthPhotoReviewsMount");
    if (!mount) return;
    if (window.DTHSkeleton) mount.innerHTML = window.DTHSkeleton.renderList(2);
    try {
      const res = await fetch("/api/reviews/v2");
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.ok) {
        if (window.DTHStateUI) {
          mount.innerHTML = window.DTHStateUI.render({
            kind: "error",
            title: "Không thể tải danh sách đánh giá có ảnh",
            hint: "Kết nối máy chủ tạm gián đoạn. Vui lòng bấm thử lại sau giây lát.",
            ctaLabel: "Tải lại",
            ctaHref: "/danh-gia",
          });
        }
        return;
      }
      const list = Array.isArray(data.reviews) ? data.reviews : [];
      if (!list.length) {
        if (window.DTHStateUI) {
          mount.innerHTML = window.DTHStateUI.render({
            kind: "empty",
            title: "Chưa có đánh giá kèm ảnh nào",
            hint: "Hãy là người đầu tiên chia sẻ trải nghiệm và ảnh đơn hàng đã hoàn tất.",
            ctaLabel: "Viết đánh giá ngay",
            ctaHref: "#reviewSubmitForm",
          });
        }
        return;
      }
      mount.innerHTML = "";
      list.forEach((rv) => {
        const card = document.createElement("article");
        card.className = "review-verified-card";
        const photos = Array.isArray(rv.photos) ? rv.photos : [];
        const urls = photos
          .map((p) => (p && typeof p.url === "string" ? p.url.trim() : ""))
          .filter((u) => /^https:\/\//i.test(u));
        const galleryHtml = urls.length
          ? '<div class="dth-review-gallery">' +
            urls
              .map(
                (u, i) =>
                  `<button type="button" class="dth-review-gallery-btn" data-lb-idx="${i}" aria-label="Xem ảnh đánh giá ${i + 1}"><img src="${escapeHtml(u)}" alt="Ảnh đánh giá ${i + 1}" loading="lazy" decoding="async"></button>`
              )
              .join("") +
            "</div>"
          : "";
        card.innerHTML =
          `<div style="display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;"><strong>${escapeHtml(rv.reviewer_label || "Khách DTHub")}</strong><span>${"★".repeat(Math.max(1, Math.min(5, rv.rating || 5)))}</span></div>` +
          (rv.comment ? `<p style="margin:8px 0;">${escapeHtml(rv.comment)}</p>` : "") +
          galleryHtml;
        card.querySelectorAll(".dth-review-gallery-btn").forEach((btn) => {
          btn.addEventListener("click", () => openLightbox(urls, Number(btn.dataset.lbIdx || 0)));
        });
        mount.appendChild(card);
      });
    } catch {
      if (window.DTHStateUI) {
        mount.innerHTML = window.DTHStateUI.render({
          kind: "error",
          title: "Không thể tải đánh giá có ảnh",
          hint: "Vui lòng kiểm tra kết nối mạng và thử lại.",
          ctaLabel: "Tải lại trang",
          ctaHref: "/danh-gia",
        });
      }
    }
  }

  function init() {
    initPhotoUploader();
    loadPhotoReviewsGallery();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init, { once: true });
  } else {
    init();
  }
})();
