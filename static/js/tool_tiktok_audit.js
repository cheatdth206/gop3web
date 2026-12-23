/* ==========================================================================
   DTH PORTAL — BÁC SĨ CHẤM ĐIỂM SỨC KHỎE KÊNH TIKTOK 0–100 (Phase 17B)
   XSS-safe rendering, 0 raw emojis, 0 internal partner leaks.
   ========================================================================== */
(function (global) {
  "use strict";

  const GAUGE_CIRCUMFERENCE = 2 * Math.PI * 75; // 471.24

  function escHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function safeHttpUrl(rawUrl, allowRelativeMxh) {
    const u = String(rawUrl || "").trim();
    if (!u) return "#";
    if (allowRelativeMxh && u.startsWith("/?")) {
      return u;
    }
    try {
      const parsed = new URL(u, window.location.origin);
      if (parsed.protocol === "http:" || parsed.protocol === "https:") {
        return parsed.href;
      }
    } catch (_) {
      return "#";
    }
    return "#";
  }

  function fmtNum(val) {
    const n = Number(val || 0);
    if (!Number.isFinite(n)) return "0";
    return Math.round(n).toLocaleString("vi-VN");
  }

  function fmtCompact(val) {
    const n = Number(val || 0);
    if (!Number.isFinite(n)) return "0";
    if (n >= 1000000) return (n / 1000000).toFixed(1).replace(/\.0$/, "") + "M";
    if (n >= 1000) return (n / 1000).toFixed(1).replace(/\.0$/, "") + "K";
    return String(Math.round(n));
  }

  function getGaugeColor(score) {
    if (score >= 80) return "#10b981";
    if (score >= 65) return "#2563eb";
    if (score >= 45) return "#f59e0b";
    return "#dc2626";
  }

  function setStatus(message, isError) {
    const box = document.getElementById("ttAuditStatus");
    if (!box) return;
    if (!message) {
      box.hidden = true;
      box.textContent = "";
      box.classList.remove("is-error");
      return;
    }
    box.hidden = false;
    box.classList.toggle("is-error", Boolean(isError));
    box.innerHTML =
      '<i class="fa-solid ' +
      (isError ? "fa-circle-exclamation" : "fa-spinner fa-spin") +
      '" aria-hidden="true"></i> ' +
      escHtml(message);
  }

  function renderGaugeAndProfile(data) {
    const score = Math.max(0, Math.min(100, Number(data.health_score || 0)));
    const arc = document.getElementById("ttGaugeArc");
    const scoreEl = document.getElementById("ttScoreValue");
    const gradeBadge = document.getElementById("ttGradeBadge");

    if (scoreEl) scoreEl.textContent = String(score);
    if (arc) {
      const offset = GAUGE_CIRCUMFERENCE * (1 - score / 100);
      arc.style.strokeDasharray = String(GAUGE_CIRCUMFERENCE.toFixed(2));
      arc.style.strokeDashoffset = String(offset.toFixed(2));
      arc.style.stroke = getGaugeColor(score);
    }
    if (gradeBadge) {
      const rawCode = String(data.grade_code || "average").toLowerCase();
      const code = ["excellent", "good", "average", "critical"].includes(rawCode) ? rawCode : "average";
      gradeBadge.className = "tta-grade-pill tta-grade-" + code;
      const icon =
        code === "excellent"
          ? "fa-award"
          : code === "good"
          ? "fa-circle-check"
          : code === "average"
          ? "fa-circle-half-stroke"
          : "fa-kit-medical";
      gradeBadge.innerHTML =
        '<i class="fa-solid ' + icon + '" aria-hidden="true"></i> ' + escHtml(data.grade_label || "Trung bình");
    }

    const prof = data.profile || {};
    const avatarBox = document.getElementById("ttProfileAvatar");
    const nickEl = document.getElementById("ttProfileNickname");
    const handleEl = document.getElementById("ttProfileHandle");
    const linkEl = document.getElementById("ttProfileLink");
    const statsEl = document.getElementById("ttProfileStats");

    const uname = String(prof.username || "tiktoker");
    const nick = String(prof.nickname || ("@" + uname));
    if (nickEl) {
      nickEl.innerHTML =
        escHtml(nick) +
        (prof.verified ? ' <i class="fa-solid fa-circle-check" style="color:var(--blue-primary);" title="Tích xanh" aria-hidden="true"></i>' : "");
    }
    if (handleEl) handleEl.textContent = "@" + uname;
    if (linkEl) linkEl.href = safeHttpUrl(prof.profile_url || ("https://www.tiktok.com/@" + uname), false);

    if (avatarBox) {
      const avUrl = safeHttpUrl(prof.avatar_url, false);
      const initial = (nick.replace(/^@/, "").charAt(0) || "T").toUpperCase();
      if (avUrl && avUrl !== "#") {
        avatarBox.innerHTML = '<img src="' + escHtml(avUrl) + '" alt="' + escHtml(nick) + '" loading="lazy">';
        const img = avatarBox.querySelector("img");
        if (img) {
          img.addEventListener("error", function () {
            avatarBox.textContent = initial;
          });
        }
      } else {
        avatarBox.textContent = initial;
      }
    }

    if (statsEl) {
      statsEl.innerHTML =
        '<span><i class="fa-solid fa-users" aria-hidden="true"></i> <strong>' +
        escHtml(fmtCompact(prof.follower_count)) +
        "</strong> Follower</span>" +
        '<span><i class="fa-solid fa-heart" aria-hidden="true"></i> <strong>' +
        escHtml(fmtCompact(prof.heart_count)) +
        "</strong> Tổng Tim</span>" +
        '<span><i class="fa-solid fa-film" aria-hidden="true"></i> <strong>' +
        escHtml(fmtNum(prof.video_count || data.analyzed_videos_count)) +
        "</strong> Video</span>";
    }

    const noteEl = document.getElementById("ttAuditModeNote");
    if (noteEl) {
      const noteText = String(data.audit_note || "").trim();
      if (noteText) {
        noteEl.hidden = false;
        noteEl.innerHTML = '<i class="fa-solid fa-circle-info" aria-hidden="true"></i> ' + escHtml(noteText);
      } else {
        noteEl.hidden = true;
        noteEl.textContent = "";
      }
    }

    const bd = data.breakdown || {};
    const pillarsEl = document.getElementById("ttPillarBars");
    if (pillarsEl) {
      const rows = [
        { label: "Tim / View", val: bd.like_score || 0, max: bd.like_max || 35 },
        { label: "Bình luận / View", val: bd.comment_score || 0, max: bd.comment_max || 20 },
        { label: "Chia sẻ / View", val: bd.share_score || 0, max: bd.share_max || 15 },
        { label: "Tần suất đăng", val: bd.frequency_score || 0, max: bd.frequency_max || 15 },
        { label: "Độ ổn định View", val: bd.consistency_score || 0, max: bd.consistency_max || 15 },
      ];
      pillarsEl.innerHTML = rows
        .map(function (r) {
          const pct = r.max > 0 ? Math.max(0, Math.min(100, Math.round((r.val / r.max) * 100))) : 0;
          return (
            '<div class="tta-pillar-item">' +
            '<div class="tta-pillar-top"><span>' +
            escHtml(r.label) +
            "</span><strong>" +
            escHtml(r.val) +
            "/" +
            escHtml(r.max) +
            "</strong></div>" +
            '<div class="tta-bar-track"><div class="tta-bar-fill" style="width:' +
            pct +
            '%"></div></div>' +
            "</div>"
          );
        })
        .join("");
    }
  }

  function renderKpis(data) {
    const grid = document.getElementById("ttKpiGrid");
    if (!grid) return;
    const m = data.metrics || {};
    const likeRate = Number(m.like_rate_pct || 0);
    const likeTone = likeRate < 3 ? "is-danger" : likeRate < 5 ? "is-warn" : "is-good";
    const commentRate = Number(m.comment_rate_pct || 0);
    const commentTone = commentRate >= 0.4 ? "is-good" : commentRate >= 0.2 ? "is-warn" : "";
    const shareRate = Number(m.share_rate_pct || 0);
    const shareTone = shareRate >= 0.3 ? "is-good" : shareRate >= 0.15 ? "is-warn" : "";
    const freq = Number(m.posts_per_week || 0);
    const freqTone = freq >= 3 ? "is-good" : freq >= 1.5 ? "is-warn" : "is-danger";

    grid.innerHTML =
      '<div class="tta-kpi-card ' + likeTone + '">' +
      '<div class="tta-kpi-head"><span>Tỷ lệ Tim / View</span><i class="fa-solid fa-heart" aria-hidden="true"></i></div>' +
      '<div class="tta-kpi-val">' + escHtml(likeRate) + "%</div>" +
      '<div class="tta-kpi-sub">Ngưỡng khỏe &ge; 5% • Trung bình ' + escHtml(fmtNum(m.avg_likes)) + " tim/clip</div>" +
      "</div>" +
      '<div class="tta-kpi-card ' + commentTone + '">' +
      '<div class="tta-kpi-head"><span>Bình luận / View</span><i class="fa-solid fa-comment-dots" aria-hidden="true"></i></div>' +
      '<div class="tta-kpi-val">' + escHtml(commentRate) + "%</div>" +
      '<div class="tta-kpi-sub">Tổng ' + escHtml(fmtNum(m.total_comments)) + " bình luận trên " + escHtml(fmtCompact(m.total_views)) + " view</div>" +
      "</div>" +
      '<div class="tta-kpi-card ' + shareTone + '">' +
      '<div class="tta-kpi-head"><span>Chia sẻ / View</span><i class="fa-solid fa-share-nodes" aria-hidden="true"></i></div>' +
      '<div class="tta-kpi-val">' + escHtml(shareRate) + "%</div>" +
      '<div class="tta-kpi-sub">Tổng ' + escHtml(fmtNum(m.total_shares)) + " lượt chia sẻ tự nhiên</div>" +
      "</div>" +
      '<div class="tta-kpi-card ' + freqTone + '">' +
      '<div class="tta-kpi-head"><span>Tần suất &amp; Ổn định</span><i class="fa-solid fa-calendar-week" aria-hidden="true"></i></div>' +
      '<div class="tta-kpi-val">' + escHtml(freq) + "/tuần</div>" +
      '<div class="tta-kpi-sub">Độ ổn định View: ' + escHtml(m.view_consistency_pct || 0) + "% • TB " + escHtml(fmtCompact(m.avg_views)) + " view</div>" +
      "</div>";
  }

  function renderDiagnosticsAndRx(data) {
    const bnList = document.getElementById("ttBottlenecksList");
    const bottlenecks = Array.isArray(data.bottlenecks) ? data.bottlenecks : [];
    if (bnList) {
      if (bottlenecks.length === 0) {
        bnList.innerHTML =
          '<div class="tta-bottleneck-item">' +
          '<div class="tta-bn-top"><span class="tta-bn-title"><i class="fa-solid fa-circle-check" aria-hidden="true"></i> Kênh chưa phát hiện điểm nghẽn nghiêm trọng</span></div>' +
          '<p class="tta-bn-detail">Các chỉ số Tim/View, Bình luận, Chia sẻ và tần suất đăng đang đạt mức rất tốt. Hãy tiếp tục duy trì lịch đăng hiện tại.</p>' +
          "</div>";
      } else {
        bnList.innerHTML = bottlenecks
          .map(function (b) {
            const sev = String(b.severity || "medium").toLowerCase();
            const sevLabel = sev === "high" ? "Ưu tiên cao" : sev === "medium" ? "Cần cải thiện" : "Lưu ý";
            return (
              '<div class="tta-bottleneck-item sev-' + escHtml(sev) + '">' +
              '<div class="tta-bn-top">' +
              '<span class="tta-bn-title">' + escHtml(b.title || "") + "</span>" +
              '<span class="tta-sev-badge">' + escHtml(sevLabel) + "</span>" +
              "</div>" +
              '<p class="tta-bn-detail">' + escHtml(b.detail || "") + "</p>" +
              "</div>"
            );
          })
          .join("");
      }
    }

    const boost = data.recommended_boost || {};
    const summaryEl = document.getElementById("ttRxSummary");
    const metricsEl = document.getElementById("ttRxMetrics");
    const ctaLike = document.getElementById("ttCtaLikeBtn");
    const ctaView = document.getElementById("ttCtaViewBtn");
    const isStarter = Boolean(boost.is_starter_or_empty || data.scoring_mode === "starter_empty");

    if (summaryEl) summaryEl.textContent = String(boost.summary || "");
    if (metricsEl) {
      if (isStarter) {
        const recFl = Number(boost.recommended_follows || 1000);
        const curFl = Number((data.profile && data.profile.follower_count) || 0);
        metricsEl.innerHTML =
          '<div class="tta-rx-box"><span>Follow hiện tại</span><strong>' +
          escHtml(fmtNum(curFl)) +
          "</strong></div>" +
          '<div class="tta-rx-box"><span>Đề xuất mở Live</span><strong>+' +
          escHtml(fmtNum(recFl)) +
          " Follow</strong></div>";
      } else {
        metricsEl.innerHTML =
          '<div class="tta-rx-box"><span>Tim cần bù (&ge; 5%)</span><strong>' +
          (Number(boost.recommended_likes || 0) > 0 ? ("+" + escHtml(fmtNum(boost.recommended_likes))) : "Đạt chuẩn") +
          "</strong></div>" +
          '<div class="tta-rx-box"><span>View đề xuất đẩy</span><strong>' +
          (Number(boost.recommended_views || 0) > 0 ? ("+" + escHtml(fmtNum(boost.recommended_views))) : "Tùy chọn") +
          "</strong></div>";
      }
    }
    if (ctaLike) {
      const primaryHref = isStarter
        ? (boost.cta_follow_url || boost.cta_url || "/?tab=mxh&platform=tiktok&action=follow")
        : (boost.cta_url || "/?tab=mxh&platform=tiktok&action=like");
      const primaryLabel = String(
        boost.primary_cta_label || (isStarter ? "Tăng 1.000 Follow Mở Live" : "Bơm Tim Đưa Kênh Về Ngưỡng Khỏe Ngay")
      );
      ctaLike.href = safeHttpUrl(primaryHref, true);
      ctaLike.innerHTML =
        '<i class="fa-solid ' +
        (isStarter ? "fa-user-plus" : "fa-heart") +
        '" aria-hidden="true"></i> <span>' +
        escHtml(primaryLabel) +
        "</span>";
    }
    if (ctaView) {
      ctaView.href = safeHttpUrl(boost.cta_views_url || "/?tab=mxh&platform=tiktok&action=view", true);
    }
  }

  function renderVideosTable(data) {
    const videos = Array.isArray(data.videos) ? data.videos : [];
    const countEl = document.getElementById("ttVideosCount");
    const tbody = document.getElementById("ttVideosTableBody");
    if (countEl) countEl.textContent = String(videos.length);
    if (!tbody) return;

    if (videos.length === 0) {
      const emptyMsg =
        data.scoring_mode === "starter_empty"
          ? "Kênh mới chưa có video công khai hoặc đang ở chế độ riêng tư. Hãy đăng video công khai đầu tiên và nâng nền tảng Follow để mở Live."
          : data.scoring_mode === "profile_overview"
          ? "Đang chấm điểm theo chỉ số tổng quan hồ sơ kênh. Bạn có thể dán trực tiếp link 1 video cụ thể để xem bảng phân tích từng clip."
          : "Chưa lấy được danh sách video công khai gần đây của kênh này.";
      tbody.innerHTML =
        '<tr><td colspan="7" class="tta-empty-cell" data-label="Thông báo" style="padding:22px;color:var(--text-muted);">' +
        escHtml(emptyMsg) +
        "</td></tr>";
      return;
    }

    tbody.innerHTML = videos
      .map(function (v) {
        const rate = Number(v.like_rate_pct || 0);
        const status = String(v.status || "warn");
        const pillCls =
          status === "healthy" ? "tta-rate-healthy" : status === "critical" ? "tta-rate-critical" : "tta-rate-warn";
        const vUrl = safeHttpUrl(v.url, false);
        const boostUrl = safeHttpUrl(v.cta_like_url || "/?tab=mxh&platform=tiktok&action=like", true);
        return (
          "<tr>" +
          '<td data-label="Video"><a class="tta-vid-title" href="' +
          escHtml(vUrl) +
          '" target="_blank" rel="noopener noreferrer">' +
          escHtml(v.title || "Video TikTok") +
          "</a></td>" +
          '<td data-label="Lượt xem" style="font-family:var(--font-mono);font-variant-numeric:tabular-nums;font-feature-settings:\'tnum\' 1,\'zero\' 0;">' +
          escHtml(fmtNum(v.play_count)) +
          "</td>" +
          '<td data-label="Tim" style="font-family:var(--font-mono);font-variant-numeric:tabular-nums;font-feature-settings:\'tnum\' 1,\'zero\' 0;">' +
          escHtml(fmtNum(v.digg_count)) +
          "</td>" +
          '<td data-label="Bình luận" style="font-family:var(--font-mono);font-variant-numeric:tabular-nums;font-feature-settings:\'tnum\' 1,\'zero\' 0;">' +
          escHtml(fmtNum(v.comment_count)) +
          "</td>" +
          '<td data-label="Chia sẻ" style="font-family:var(--font-mono);font-variant-numeric:tabular-nums;font-feature-settings:\'tnum\' 1,\'zero\' 0;">' +
          escHtml(fmtNum(v.share_count)) +
          "</td>" +
          '<td data-label="Tim / View"><span class="tta-rate-pill ' +
          pillCls +
          '">' +
          escHtml(rate) +
          "%</span></td>" +
          '<td data-label="Hành động"><a class="tta-mini-boost" href="' +
          escHtml(boostUrl) +
          '"><i class="fa-solid fa-heart" aria-hidden="true"></i> Bơm Tim</a></td>' +
          "</tr>"
        );
      })
      .join("");
  }

  function renderAuditResult(data) {
    const resultSection = document.getElementById("ttAuditResult");
    if (!resultSection) return;
    renderGaugeAndProfile(data);
    renderKpis(data);
    renderDiagnosticsAndRx(data);
    renderVideosTable(data);
    resultSection.hidden = false;
  }

  function initTikTokAuditTool() {
    const form = document.getElementById("ttAuditForm");
    const input = document.getElementById("ttAuditInput");
    const submitBtn = document.getElementById("btnTtAuditSubmit");
    if (!form || !input) return;
    const resultSection = document.getElementById("ttAuditResult");
    let generation = 0;
    let controller = null;
    function resetAudit() {
      generation++;
      if (controller) controller.abort();
      controller = null;
      if (resultSection) resultSection.hidden = true;
      if (submitBtn) submitBtn.disabled = false;
    }
    input.addEventListener("input", function () {
      resetAudit();
      input.removeAttribute("aria-invalid");
      setStatus("", false);
    });

    async function runAudit(rawVal) {
      resetAudit();
      const run = generation;
      const val = String(rawVal || "").trim();
      if (!val) {
        setStatus("Vui lòng nhập @username hoặc dán link kênh TikTok.", true);
        input.setAttribute("aria-invalid", "true");
        input.focus();
        return null;
      }

      input.removeAttribute("aria-invalid");
      controller = new AbortController();
      if (submitBtn) submitBtn.disabled = true;
      setStatus("Đang thu thập dữ liệu video và chấm điểm sức khỏe kênh...", false);

      try {
        const res = await fetch("/api/tools/tiktok-channel-audit", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-Requested-With": "XMLHttpRequest",
          },
          body: JSON.stringify({ username: val }),
          signal: controller.signal,
        });
        const data = await res.json().catch(function () {
          return {};
        });
        if (run !== generation) return null;
        if (!res.ok || data.ok !== true || !data.profile || typeof data.health_score !== "number" || !Number.isFinite(data.health_score)) {
          const exactErr =
            (data && (data.error || data.msg || data.message)) ||
            (res.status === 404
              ? "Không tìm thấy kênh TikTok công khai này. Vui lòng kiểm tra lại @ID kênh hoặc dán link video."
              : "Không thể chấm điểm kênh TikTok lúc này.");
          setStatus(exactErr, true);
          return null;
        }
        setStatus("", false);
        renderAuditResult(data);
        return data;
      } catch (err) {
        if (run === generation && err.name !== "AbortError") setStatus("Lỗi kết nối mạng. Vui lòng kiểm tra kết nối và thử lại.", true);
        return null;
      } finally {
        if (run === generation) {
          controller = null;
          if (submitBtn) submitBtn.disabled = false;
        }
      }
    }

    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      runAudit(input.value);
    });

    const quickBtns = document.querySelectorAll("[data-quick-channel]");
    quickBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        const handle = String(btn.getAttribute("data-quick-channel") || "").trim();
        if (!handle) return;
        input.value = handle;
        runAudit(handle);
      });
    });

    // Support direct ?u=@username query parameter for quick deep-links
    try {
      const qUser = new URLSearchParams(window.location.search).get("u");
      if (qUser && qUser.trim()) {
        input.value = qUser.trim();
        runAudit(qUser.trim());
      }
    } catch (_) {}

    global.DthTikTokAudit = {
      runAudit: runAudit,
      renderAuditResult: renderAuditResult,
    };
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initTikTokAuditTool);
  } else {
    initTikTokAuditTool();
  }
})(window);
