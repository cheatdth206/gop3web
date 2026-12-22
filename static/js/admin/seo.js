/* ==========================================================================
   DTH ADMIN - SEO & Search Growth Studio (/admin/seo)
   ========================================================================== */
(function () {
  "use strict";

  const C = window.AdminCore;
  if (!C) return;

  const CATEGORY_LABELS = {
    lienquan: "Liên Quân",
    mxh: "Mạng Xã Hội",
    gift_tips: "Mẹo & GiftCode",
    tool: "Công Cụ",
  };

  let gOverview = null;
  let gOverviewPromise = null;
  let gOverviewLastTs = 0;
  let gDynamicById = new Map();
  let gAllUrlRows = [];
  let gSourceFilter = "all";
  let gSlugManuallyEdited = false;
  let gMetaTitleManuallyEdited = false;
  let gSiteBaseUrl = "https://dth206.vercel.app";

  function $(id) {
    return document.getElementById(id);
  }

  function slugifyVi(raw) {
    return String(raw || "")
      .replace(/[đĐ]/g, "d")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .replace(/-{2,}/g, "-")
      .slice(0, 120);
  }

  function stripHtmlText(html) {
    return String(html || "")
      .replace(/<script[\s\S]*?<\/script>/gi, " ")
      .replace(/<style[\s\S]*?<\/style>/gi, " ")
      .replace(/<[^>]+>/g, " ")
      .replace(/\s+/g, " ")
      .trim();
  }

  function countWords(text) {
    const clean = String(text || "").trim();
    if (!clean) return 0;
    return clean.split(/\s+/).filter(Boolean).length;
  }

  function collectFaqsFromDom() {
    const list = $("seoFaqEditorList");
    if (!list) return [];
    const rows = Array.from(list.querySelectorAll(".seo-faq-row"));
    const out = [];
    rows.forEach((row) => {
      const q = String(row.querySelector(".js-faq-q")?.value || "").trim();
      const a = String(row.querySelector(".js-faq-a")?.value || "").trim();
      if (q && a) out.push({ q, a });
    });
    return out;
  }

  function addFaqRow(q = "", a = "") {
    const list = $("seoFaqEditorList");
    if (!list) return;
    const row = document.createElement("div");
    row.className = "seo-faq-row seo-faq-editor-row";
    row.innerHTML = `
      <div>
        <input type="text" class="admin-input js-faq-q" placeholder="Câu hỏi thường gặp (VD: Tăng tim TikTok có cần mật khẩu không?)" maxlength="240" value="${C.escapeHtml(q)}">
        <textarea class="admin-input js-faq-a" rows="2" placeholder="Câu trả lời ngắn gọn, rõ ràng..." maxlength="800">${C.escapeHtml(a)}</textarea>
      </div>
      <button type="button" class="btn-admin-danger btn-sm js-remove-faq" aria-label="Xóa câu hỏi FAQ" title="Xóa câu hỏi này">
        <i class="fa-solid fa-trash-can"></i>
      </button>
    `;
    list.appendChild(row);
    recomputeLiveScore();
  }

  function renderFaqRows(faqs) {
    const list = $("seoFaqEditorList");
    if (!list) return;
    list.innerHTML = "";
    const items = Array.isArray(faqs) && faqs.length ? faqs : [{ q: "", a: "" }, { q: "", a: "" }];
    items.forEach((f) => addFaqRow(f.q || "", f.a || ""));
  }

  function computeSeoScoreClient() {
    const h1 = String($("seoH1Title")?.value || "").trim();
    const slug = String($("seoSlug")?.value || "").trim();
    const kw = String($("seoPrimaryKeyword")?.value || "").trim().toLowerCase();
    const metaTitle = String($("seoMetaTitle")?.value || "").trim();
    const metaDesc = String($("seoMetaDesc")?.value || "").trim();
    const contentHtml = String($("seoContentHtml")?.value || "");
    const ctaLabel = String($("seoCtaLabel")?.value || "").trim();
    const ctaUrl = String($("seoCtaUrl")?.value || "").trim();
    const faqs = collectFaqsFromDom();

    const plainText = stripHtmlText(contentHtml);
    const words = countWords(plainText);
    const h2Matches = contentHtml.match(/<h2\b/gi) || [];

    let score = 0;
    const checks = [];

    // 1. Primary Keyword in H1 (15 pts)
    const kwInH1 = Boolean(h1 && (!kw || h1.toLowerCase().includes(kw)));
    if (h1 && kw && h1.toLowerCase().includes(kw)) {
      score += 15;
      checks.push({ state: "is-pass", text: "Từ khóa chính xuất hiện tự nhiên trong H1 (+15)" });
    } else if (h1 && !kw) {
      score += 8;
      checks.push({ state: "is-warn", text: "Đã có H1 — nên điền thêm Từ khóa chính để tối ưu điểm (+8/15)" });
    } else {
      checks.push({ state: "is-fail", text: "H1 cần có mặt và chứa từ khóa chính (0/15)" });
    }

    // 2. Meta Title length 30-65 & contains keyword (15 pts)
    const titleLen = metaTitle.length;
    const kwInTitle = Boolean(kw && metaTitle.toLowerCase().includes(kw));
    if (titleLen >= 30 && titleLen <= 68 && (!kw || kwInTitle)) {
      score += 15;
      checks.push({ state: "is-pass", text: `Meta Title chuẩn (${titleLen} ký tự)${kw ? " & chứa từ khóa" : ""} (+15)` });
    } else if (titleLen >= 15) {
      score += 7;
      checks.push({ state: "is-warn", text: `Meta Title (${titleLen} ký tự) — chuẩn nhất 30–65 ký tự & có từ khóa (+7/15)` });
    } else {
      checks.push({ state: "is-fail", text: "Cần nhập Meta Title 30–65 ký tự chứa từ khóa chính (0/15)" });
    }

    // 3. Meta Description 120-160 chars & contains keyword (15 pts)
    const descLen = metaDesc.length;
    const kwInDesc = Boolean(kw && metaDesc.toLowerCase().includes(kw));
    if (descLen >= 120 && descLen <= 165 && (!kw || kwInDesc)) {
      score += 15;
      checks.push({ state: "is-pass", text: `Meta Description đạt chuẩn vàng (${descLen} ký tự) (+15)` });
    } else if (descLen >= 70 && descLen <= 220) {
      score += 8;
      checks.push({ state: "is-warn", text: `Meta Description ${descLen} ký tự — nên viết 120–160 ký tự & có từ khóa (+8/15)` });
    } else {
      checks.push({ state: "is-fail", text: `Meta Description hiện ${descLen} ký tự — mục tiêu 120–160 ký tự (0/15)` });
    }

    // 4. Content length >= 350 words (20 pts)
    if (words >= 350) {
      score += 20;
      checks.push({ state: "is-pass", text: `Độ dài bài viết đạt chuẩn (${words} từ >= 350 từ) (+20)` });
    } else if (words >= 150) {
      score += 10;
      checks.push({ state: "is-warn", text: `Bài viết hiện có ${words} từ — nên viết >= 350 từ để phủ ý (+10/20)` });
    } else {
      checks.push({ state: "is-fail", text: `Nội dung quá ngắn (${words} từ) — cần ít nhất 350 từ (0/20)` });
    }

    // 5. Structured H2 headings (10 pts)
    if (h2Matches.length >= 2) {
      score += 10;
      checks.push({ state: "is-pass", text: `Có ${h2Matches.length} thẻ tiêu đề phụ <h2> rõ ràng (+10)` });
    } else if (h2Matches.length === 1) {
      score += 6;
      checks.push({ state: "is-warn", text: "Có 1 thẻ <h2> — nên thêm >= 2 thẻ <h2> để tự sinh mục lục (+6/10)" });
    } else {
      checks.push({ state: "is-fail", text: "Chưa có thẻ <h2> chia bố cục bài viết (0/10)" });
    }

    // 6. FAQ items >= 2 (15 pts)
    if (faqs.length >= 2) {
      score += 15;
      checks.push({ state: "is-pass", text: `Đã có ${faqs.length} câu hỏi FAQ cho Schema FAQPage (+15)` });
    } else if (faqs.length === 1) {
      score += 7;
      checks.push({ state: "is-warn", text: "Mới có 1 câu FAQ — nên có tối thiểu 2 cặp câu hỏi (+7/15)" });
    } else {
      checks.push({ state: "is-fail", text: "Chưa có câu hỏi FAQ hợp lệ (cần >= 2 cặp) (0/15)" });
    }

    // 7. Slug & CTA valid (10 pts)
    const slugValid = /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(slug);
    const ctaValid = Boolean(ctaLabel && ctaUrl && (ctaUrl.startsWith("/") || /^https?:\/\//i.test(ctaUrl)));
    if (slugValid && ctaValid) {
      score += 10;
      checks.push({ state: "is-pass", text: "Slug sạch không dấu & nút CTA đầy đủ (+10)" });
    } else if (slugValid || ctaValid) {
      score += 5;
      checks.push({ state: "is-warn", text: "Kiểm tra lại định dạng Slug hoặc liên kết CTA (+5/10)" });
    } else {
      checks.push({ state: "is-fail", text: "Thiếu Slug hợp lệ hoặc nút CTA chuyển đổi (0/10)" });
    }

    return {
      score: Math.min(100, Math.max(0, score)),
      words,
      titleLen,
      descLen,
      kwInH1,
      checks,
    };
  }

  function recomputeLiveScore() {
    const res = computeSeoScoreClient();
    const meter = $("seoScoreMeter");
    const card = $("seoScoreCard");
    const ring = $("seoScoreRing");
    const fill = $("seoScoreBarFill");
    const progress = $("seoScoreProgress");
    const label = $("seoScoreLabel");
    const sub = $("seoScoreSub");
    const list = $("seoScoreChecklist");

    const tier = res.score >= 80 ? "high" : res.score >= 50 ? "mid" : "low";
    const tierClasses = ["is-low", "is-mid", "is-high", "seo-score-low", "seo-score-mid", "seo-score-high"];

    [meter, card, fill].forEach((el) => {
      if (!el) return;
      tierClasses.forEach((cls) => el.classList.remove(cls));
      el.classList.add(`is-${tier}`, `seo-score-${tier}`);
    });

    if (ring) ring.textContent = String(res.score);
    if (fill) fill.style.width = `${res.score}%`;
    if (progress) progress.setAttribute("aria-valuenow", String(res.score));

    if (label) {
      label.textContent =
        tier === "high"
          ? "Chuẩn SEO Xuất Sắc"
          : tier === "mid"
            ? "Khá tốt — có thể tối ưu thêm"
            : "Cần tối ưu trước khi xuất bản";
    }
    if (sub) {
      sub.textContent =
        tier === "high"
          ? "Bài viết đã sẵn sàng lên Top Google & AI Search"
          : "Hoàn thành các mục màu đỏ/vàng bên dưới để đạt >= 80 điểm";
    }

    if (list) {
      list.innerHTML = res.checks
        .map((c) => {
          const icon =
            c.state === "is-pass"
              ? "fa-solid fa-circle-check"
              : c.state === "is-warn"
                ? "fa-solid fa-triangle-exclamation"
                : "fa-solid fa-circle-xmark";
          return `<li class="seo-score-item ${c.state}"><i class="${icon}" aria-hidden="true"></i><span>${C.escapeHtml(c.text)}</span></li>`;
        })
        .join("");
    }

    const titleLenEl = $("seoMetaTitleLen");
    if (titleLenEl) titleLenEl.textContent = `${res.titleLen} / 60 ký tự`;
    const descLenEl = $("seoMetaDescLen");
    if (descLenEl) descLenEl.textContent = `${res.descLen} / 160 ký tự`;
    const wordEl = $("seoWordCount");
    if (wordEl) wordEl.textContent = `${res.words} từ`;

    const slugVal = slugifyVi($("seoSlug")?.value || "");
    const slugPrev = $("seoSlugPreview");
    if (slugPrev) slugPrev.textContent = `/${slugVal || "bai-viet-moi"}`;

    const serpUrl = $("serpPreviewUrl");
    const serpTitle = $("serpPreviewTitle");
    const serpDesc = $("serpPreviewDesc");
    if (serpUrl) serpUrl.textContent = `${gSiteBaseUrl}/${slugVal || "bai-viet-moi"}`;
    if (serpTitle) {
      serpTitle.textContent =
        String($("seoMetaTitle")?.value || $("seoH1Title")?.value || "").trim() ||
        "Tiêu đề bài viết SEO của bạn sẽ hiển thị tại đây";
    }
    if (serpDesc) {
      serpDesc.textContent =
        String($("seoMetaDesc")?.value || "").trim() ||
        "Đoạn mô tả ngắn Meta Description (120–160 ký tự) giúp tăng tỷ lệ nhấp CTR từ kết quả tìm kiếm.";
    }
  }

  function resetEditor() {
    if ($("seoArticleId")) $("seoArticleId").value = "";
    if ($("seoH1Title")) $("seoH1Title").value = "";
    if ($("seoSlug")) $("seoSlug").value = "";
    if ($("seoPrimaryKeyword")) $("seoPrimaryKeyword").value = "";
    if ($("seoCategory")) $("seoCategory").value = "mxh";
    if ($("seoMetaTitle")) $("seoMetaTitle").value = "";
    if ($("seoMetaDesc")) $("seoMetaDesc").value = "";
    if ($("seoContentHtml")) $("seoContentHtml").value = "";
    if ($("seoCtaLabel")) $("seoCtaLabel").value = "Đặt Đơn Tự Động Ngay";
    if ($("seoCtaUrl")) $("seoCtaUrl").value = "/?tab=mxh";
    if ($("seoIsPublished")) $("seoIsPublished").checked = true;

    gSlugManuallyEdited = false;
    gMetaTitleManuallyEdited = false;

    const head = $("seoEditorHeading");
    if (head) head.innerHTML = '<i class="fa-solid fa-pen-to-square text-emerald"></i> Trình Soạn Bài SEO Trực Quan';
    const saveLbl = $("btnSaveSeoLabel");
    if (saveLbl) saveLbl.textContent = "Xuất Bản Bài SEO";
    const resetBtn = $("btnSeoResetEditor");
    if (resetBtn) resetBtn.hidden = true;

    renderFaqRows([]);
    recomputeLiveScore();
  }

  function populateEditorFromArticle(art) {
    if (!art) return;
    if ($("seoArticleId")) $("seoArticleId").value = String(art.id || "");
    if ($("seoH1Title")) $("seoH1Title").value = art.h1_title || "";
    if ($("seoSlug")) $("seoSlug").value = art.slug || "";
    if ($("seoPrimaryKeyword")) $("seoPrimaryKeyword").value = art.primary_keyword || "";
    if ($("seoCategory")) $("seoCategory").value = art.category || "mxh";
    if ($("seoMetaTitle")) $("seoMetaTitle").value = art.meta_title || "";
    if ($("seoMetaDesc")) $("seoMetaDesc").value = art.meta_description || "";
    if ($("seoContentHtml")) $("seoContentHtml").value = art.content_html || "";
    if ($("seoCtaLabel")) $("seoCtaLabel").value = art.cta_label || "Đặt Đơn Tự Động Ngay";
    if ($("seoCtaUrl")) $("seoCtaUrl").value = art.cta_url || "/?tab=mxh";
    if ($("seoIsPublished")) $("seoIsPublished").checked = art.is_published !== false;

    gSlugManuallyEdited = true;
    gMetaTitleManuallyEdited = true;

    const head = $("seoEditorHeading");
    if (head) {
      head.innerHTML = `<i class="fa-solid fa-pen-to-square text-gold"></i> Đang Chỉnh Sửa Bài #${C.escapeHtml(art.id)} (<code>/${C.escapeHtml(art.slug)}</code>)`;
    }
    const saveLbl = $("btnSaveSeoLabel");
    if (saveLbl) saveLbl.textContent = "Cập Nhật Bài SEO";
    const resetBtn = $("btnSeoResetEditor");
    if (resetBtn) resetBtn.hidden = false;

    let faqs = art.faqs;
    if (!Array.isArray(faqs) && typeof art.faqs_json === "string") {
      try {
        faqs = JSON.parse(art.faqs_json);
      } catch (_) {
        faqs = [];
      }
    }
    renderFaqRows(faqs);
    recomputeLiveScore();
    $("seoArticleForm")?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function renderUrlsTable() {
    const tbody = $("seoUrlsTableBody");
    if (!tbody) return;
    const q = String($("seoUrlSearch")?.value || "").trim().toLowerCase();

    const filtered = gAllUrlRows.filter((row) => {
      if (gSourceFilter !== "all" && row.source !== gSourceFilter) return false;
      if (!q) return true;
      const hay = `${row.slug} ${row.title} ${row.primary_keyword || ""} ${row.category || ""}`.toLowerCase();
      return hay.includes(q);
    });

    if (!filtered.length) {
      tbody.innerHTML = `
        <tr>
          <td colspan="6" style="text-align:center;padding:24px;color:var(--admin-muted);">
            Không tìm thấy trang SEO nào phù hợp với bộ lọc hiện tại.
          </td>
        </tr>
      `;
      return;
    }

    tbody.innerHTML = filtered
      .map((row) => {
        const badgeClass =
          row.source === "tool" ? "is-tool" : row.source === "dynamic" ? "is-dynamic" : "is-static";
        const badgeText =
          row.source === "tool" ? "Công cụ" : row.source === "dynamic" ? "Bài động DB" : "Bài tĩnh";
        const catText = CATEGORY_LABELS[row.category] || row.category || "Chung";
        const statusHtml = row.is_published === false
          ? '<span class="seo-badge-source">Bản nháp</span>'
          : '<span class="seo-badge-source is-tool">Công khai</span>';
        const metricParts = [];
        if (typeof row.seo_score === "number") {
          metricParts.push(`<strong>${row.seo_score}/100</strong>`);
        }
        if (typeof row.views_count === "number") {
          metricParts.push(`${row.views_count.toLocaleString("vi-VN")} lượt xem`);
        }
        if (!metricParts.length && row.updated_at) {
          metricParts.push(C.escapeHtml(row.updated_at));
        }
        const safePath = `/${encodeURIComponent(row.slug).replace(/%2F/g, "/")}`;
        const dynamicActions =
          row.source === "dynamic" && row.id
            ? `
              <button type="button" class="btn-admin-action btn-sm js-edit-seo-article" data-article-id="${C.escapeHtml(row.id)}" title="Chỉnh sửa bài SEO">
                <i class="fa-solid fa-pen"></i> Sửa
              </button>
              <button type="button" class="btn-admin-danger btn-sm js-delete-seo-article" data-article-id="${C.escapeHtml(row.id)}" data-article-slug="${C.escapeHtml(row.slug)}" title="Xóa bài SEO">
                <i class="fa-solid fa-trash"></i>
              </button>
            `
            : "";

        return `
          <tr>
            <td data-label="Nguồn"><span class="seo-badge-source ${badgeClass}">${badgeText}</span></td>
            <td data-label="Tiêu đề &amp; Đường dẫn">
              <div style="font-weight:700;margin-bottom:3px;">${C.escapeHtml(row.title)}</div>
              <code>/${C.escapeHtml(row.slug)}</code>
            </td>
            <td data-label="Danh mục">${C.escapeHtml(catText)}</td>
            <td data-label="Trạng thái">${statusHtml}</td>
            <td data-label="Điểm / Lượt xem" class="tabular-nums">${metricParts.join(" · ") || "—"}</td>
            <td data-label="Thao tác">
              <div style="display:flex;gap:6px;flex-wrap:wrap;">
                <a href="${safePath}" target="_blank" rel="noopener" class="btn-admin-secondary btn-sm" title="Mở xem trang công khai">
                  <i class="fa-solid fa-arrow-up-right-from-square"></i> Xem
                </a>
                ${dynamicActions}
              </div>
            </td>
          </tr>
        `;
      })
      .join("");
  }

  async function loadOverview(force = false) {
    if (gOverviewPromise) return gOverviewPromise;
    if (!force && gOverview && gOverviewLastTs > 0 && (Date.now() - gOverviewLastTs) < 2000) {
      return gOverview;
    }
    gOverviewPromise = (async () => {
    try {
      const data = await C.adminFetch("/api/admin/seo/overview", { method: "GET" });
      gOverview = data;
      gOverviewLastTs = Date.now();

      const settings = data.settings || data;
      const gsc = settings.google_site_verification || "";
      const bing = settings.bing_site_verification || "";
      if ($("seoGscCode")) $("seoGscCode").value = gsc;
      if ($("seoBingCode")) $("seoBingCode").value = bing;

      const idx = data.indexnow || data;
      const sitemapUrl = idx.sitemap_url || `${gSiteBaseUrl}/sitemap.xml`;
      const llmsUrl = idx.llms_url || `${gSiteBaseUrl}/llms.txt`;
      const indexNowUrl = idx.key_url || idx.indexnow_key_url || (idx.key ? `${gSiteBaseUrl}/${idx.key}.txt` : "");

      try {
        gSiteBaseUrl = new URL(sitemapUrl).origin;
      } catch (_) {}

      if ($("seoLinkSitemap")) $("seoLinkSitemap").textContent = sitemapUrl;
      if ($("seoOpenSitemap")) $("seoOpenSitemap").href = sitemapUrl;
      if ($("seoLinkLlms")) $("seoLinkLlms").textContent = llmsUrl;
      if ($("seoOpenLlms")) $("seoOpenLlms").href = llmsUrl;
      if ($("seoLinkIndexNow")) $("seoLinkIndexNow").textContent = indexNowUrl || "Chưa cấu hình";
      if ($("seoOpenIndexNow") && indexNowUrl) $("seoOpenIndexNow").href = indexNowUrl;

      const toolPages = Array.isArray(data.tool_pages) ? data.tool_pages : [];
      const staticPages = Array.isArray(data.static_pages) ? data.static_pages : [];
      const dynamicArticles = Array.isArray(data.articles)
        ? data.articles
        : Array.isArray(data.dynamic_articles)
          ? data.dynamic_articles
          : [];

      gDynamicById = new Map();
      dynamicArticles.forEach((a) => {
        if (a && a.id !== undefined && a.id !== null) gDynamicById.set(String(a.id), a);
      });

      const counts = data.counts || {};
      const toolCnt = Number(counts.tools ?? counts.tool_pages ?? toolPages.length);
      const staticCnt = Number(counts.static ?? counts.static_pages ?? staticPages.length);
      const dynCnt = Number(counts.dynamic ?? counts.articles ?? dynamicArticles.length);
      const totalCnt = Number(counts.total ?? (toolCnt + staticCnt + dynCnt));

      if ($("seoStatTools")) $("seoStatTools").textContent = String(toolCnt);
      if ($("seoStatStatic")) $("seoStatStatic").textContent = String(staticCnt);
      if ($("seoStatDynamic")) $("seoStatDynamic").textContent = String(dynCnt);
      if ($("seoStatTotal")) $("seoStatTotal").textContent = String(totalCnt);

      gAllUrlRows = [
        ...dynamicArticles.map((a) => ({
          id: a.id,
          source: "dynamic",
          slug: a.slug || "",
          title: a.h1_title || a.meta_title || a.slug || "",
          primary_keyword: a.primary_keyword || "",
          category: a.category || "mxh",
          is_published: a.is_published !== false,
          views_count: typeof a.views_count === "number" ? a.views_count : 0,
          seo_score: typeof a.seo_score === "number" ? a.seo_score : (a.seo_score && typeof a.seo_score.score === "number" ? a.seo_score.score : undefined),
          updated_at: a.updated_at || "",
        })),
        ...toolPages.map((t) => ({
          source: "tool",
          slug: t.slug || "",
          title: t.h1_title || t.meta_title || t.slug || "",
          primary_keyword: t.primary_keyword || "",
          category: "tool",
          is_published: true,
          updated_at: t.updated_at || "",
        })),
        ...staticPages.map((s) => ({
          source: "static",
          slug: s.slug || "",
          title: s.h1_title || s.meta_title || s.slug || "",
          primary_keyword: s.primary_keyword || "",
          category: s.category || "mxh",
          is_published: true,
          updated_at: s.updated_at || "",
        })),
      ];

      renderUrlsTable();
      recomputeLiveScore();
    } catch (err) {
      if (err && err.isAuthRedirect) return;
      if ($("seoLinkIndexNow") && $("seoLinkIndexNow").textContent.includes("Đang tải")) {
        $("seoLinkIndexNow").textContent = "Chưa thể tải khóa IndexNow";
      }
      C.showToast(err?.message || "Không thể tải dữ liệu SEO Studio.", "error");
    } finally {
      gOverviewPromise = null;
    }
    })();
    return gOverviewPromise;
  }

  async function handleSaveSettings(e) {
    e.preventDefault();
    const btn = $("btnSaveSeoSettings");
    const gsc = String($("seoGscCode")?.value || "").trim();
    const bing = String($("seoBingCode")?.value || "").trim();
    if (btn) btn.disabled = true;
    try {
      const res = await C.adminFetch("/api/admin/seo/settings", {
        method: "POST",
        body: JSON.stringify({
          google_site_verification: gsc,
          bing_site_verification: bing,
        }),
      });
      C.showToast(res.msg || "Đã lưu mã xác minh Google Search Console & Bing!", "success");
    } catch (err) {
      if (!err?.isAuthRedirect) C.showToast(err?.message || "Không thể lưu cấu hình SEO.", "error");
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function handlePingIndexNow() {
    const btn = $("btnPingIndexNow");
    const fb = $("seoIndexNowFeedback");
    if (btn) btn.disabled = true;
    if (fb) fb.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Đang gửi toàn bộ Sitemap tới IndexNow...';
    try {
      const res = await C.adminFetch("/api/admin/seo/ping-indexnow", {
        method: "POST",
        body: JSON.stringify({}),
      });
      const count = res.submitted_count ?? res.url_count ?? 0;
      const msg = res.message || res.msg || `Đã gửi ${count} URL tới IndexNow!`;
      if (fb) {
        fb.innerHTML = `<span class="text-emerald"><i class="fa-solid fa-circle-check"></i> ${C.escapeHtml(msg)}</span>`;
      }
      C.showToast(msg, "success");
    } catch (err) {
      if (!err?.isAuthRedirect) {
        const msg = err?.message || "Gửi IndexNow thất bại.";
        if (fb) fb.innerHTML = `<span class="text-danger"><i class="fa-solid fa-triangle-exclamation"></i> ${C.escapeHtml(msg)}</span>`;
        C.showToast(msg, "error");
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function handleSaveArticle(e) {
    e.preventDefault();
    const btn = $("btnSaveSeoArticle");
    const editId = String($("seoArticleId")?.value || "").trim();
    const h1 = String($("seoH1Title")?.value || "").trim();
    const slug = slugifyVi($("seoSlug")?.value || h1);
    const metaTitle = String($("seoMetaTitle")?.value || h1).trim();

    if (!h1 || !slug) {
      C.showToast("Vui lòng nhập Tiêu đề H1 và Slug hợp lệ.", "warning");
      return;
    }

    const payload = {
      h1_title: h1,
      slug,
      category: String($("seoCategory")?.value || "mxh"),
      primary_keyword: String($("seoPrimaryKeyword")?.value || "").trim(),
      meta_title: metaTitle,
      meta_description: String($("seoMetaDesc")?.value || "").trim(),
      content_html: String($("seoContentHtml")?.value || "").trim(),
      cta_label: String($("seoCtaLabel")?.value || "Đặt Đơn Tự Động Ngay").trim(),
      cta_url: String($("seoCtaUrl")?.value || "/?tab=mxh").trim(),
      faqs: collectFaqsFromDom(),
      is_published: Boolean($("seoIsPublished")?.checked),
    };

    if (btn) btn.disabled = true;
    try {
      const url = editId
        ? `/api/admin/seo/articles/${encodeURIComponent(editId)}`
        : "/api/admin/seo/articles";
      const method = editId ? "PUT" : "POST";
      const res = await C.adminFetch(url, {
        method,
        body: JSON.stringify(payload),
      });
      C.showToast(
        res.msg || (editId ? "Đã cập nhật bài SEO thành công!" : "Đã xuất bản bài SEO mới thành công!"),
        "success"
      );
      resetEditor();
      await loadOverview(true);
    } catch (err) {
      if (!err?.isAuthRedirect) C.showToast(err?.message || "Không thể lưu bài viết SEO.", "error");
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function handleDeleteArticle(articleId, slug) {
    if (!articleId) return;
    if (!window.confirm(`Xác nhận xóa bài viết SEO "/${slug}" khỏi hệ thống?`)) return;
    try {
      await C.adminFetch(`/api/admin/seo/articles/${encodeURIComponent(articleId)}`, {
        method: "DELETE",
      });
      C.showToast(`Đã xóa bài viết /${slug}!`, "success");
      if (String($("seoArticleId")?.value || "") === String(articleId)) {
        resetEditor();
      }
      await loadOverview(true);
    } catch (err) {
      if (!err?.isAuthRedirect) C.showToast(err?.message || "Không thể xóa bài viết.", "error");
    }
  }

  function insertHtmlSnippet(kind) {
    const ta = $("seoContentHtml");
    if (!ta) return;
    const snippets = {
      h2: "\n<h2>Tiêu đề mục mới</h2>\n<p>Nhập nội dung giải thích chi tiết tại đây...</p>\n",
      ul: "\n<ul>\n  <li><strong>Ưu điểm 1:</strong> Tự động 24/7 không yêu cầu mật khẩu.</li>\n  <li><strong>Ưu điểm 2:</strong> Bảo hành minh bạch, hoàn tiền bằng Voucher.</li>\n</ul>\n",
      table: "\n<table>\n  <thead><tr><th>Gói dịch vụ</th><th>Tốc độ</th><th>Bảo hành</th></tr></thead>\n  <tbody><tr><td>Gói Tiêu Chuẩn</td><td>10–30 giây</td><td>Có hỗ trợ</td></tr></tbody>\n</table>\n",
    };
    const text = snippets[kind] || "";
    const start = ta.selectionStart ?? ta.value.length;
    const end = ta.selectionEnd ?? ta.value.length;
    ta.value = ta.value.slice(0, start) + text + ta.value.slice(end);
    ta.focus();
    recomputeLiveScore();
  }

  function bindEvents() {
    $("seoSettingsForm")?.addEventListener("submit", handleSaveSettings);
    $("btnPingIndexNow")?.addEventListener("click", handlePingIndexNow);
    $("seoArticleForm")?.addEventListener("submit", handleSaveArticle);
    $("btnSeoResetEditor")?.addEventListener("click", resetEditor);
    $("btnClearSeoForm")?.addEventListener("click", resetEditor);
    $("btnReloadSeoOverview")?.addEventListener("click", () => loadOverview(true));
    $("btnAddSeoFaq")?.addEventListener("click", () => addFaqRow("", ""));

    $("seoH1Title")?.addEventListener("input", () => {
      const h1 = String($("seoH1Title")?.value || "");
      if (!gSlugManuallyEdited && $("seoSlug")) {
        $("seoSlug").value = slugifyVi(h1);
      }
      if (!gMetaTitleManuallyEdited && $("seoMetaTitle")) {
        $("seoMetaTitle").value = h1 ? `${h1} • DTH Portal` : "";
      }
      recomputeLiveScore();
    });

    $("seoSlug")?.addEventListener("input", () => {
      gSlugManuallyEdited = Boolean(String($("seoSlug")?.value || "").trim());
      recomputeLiveScore();
    });

    $("seoMetaTitle")?.addEventListener("input", () => {
      gMetaTitleManuallyEdited = Boolean(String($("seoMetaTitle")?.value || "").trim());
      recomputeLiveScore();
    });

    ["seoPrimaryKeyword", "seoMetaDesc", "seoContentHtml", "seoCtaLabel", "seoCtaUrl"].forEach((id) => {
      $(id)?.addEventListener("input", recomputeLiveScore);
    });

    $("seoFaqEditorList")?.addEventListener("input", recomputeLiveScore);
    $("seoFaqEditorList")?.addEventListener("click", (e) => {
      const btn = e.target.closest(".js-remove-faq");
      if (!btn) return;
      btn.closest(".seo-faq-row")?.remove();
      recomputeLiveScore();
    });

    document.querySelectorAll(".js-insert-snippet").forEach((btn) => {
      btn.addEventListener("click", () => insertHtmlSnippet(btn.getAttribute("data-snippet")));
    });

    document.querySelectorAll(".js-copy-seo-link").forEach((btn) => {
      btn.addEventListener("click", () => {
        const targetId = btn.getAttribute("data-target");
        const val = targetId ? $(targetId)?.textContent?.trim() || "" : "";
        C.copyText(val, "Đã sao chép đường dẫn SEO!");
      });
    });

    $("seoUrlSearch")?.addEventListener("input", renderUrlsTable);

    $("seoSourceFilterPills")?.addEventListener("click", (e) => {
      const pill = e.target.closest(".status-pill");
      if (!pill) return;
      gSourceFilter = pill.getAttribute("data-source") || "all";
      $("seoSourceFilterPills")
        ?.querySelectorAll(".status-pill")
        .forEach((p) => p.classList.toggle("active", p === pill));
      renderUrlsTable();
    });

    $("seoUrlsTableBody")?.addEventListener("click", (e) => {
      const editBtn = e.target.closest(".js-edit-seo-article");
      if (editBtn) {
        const id = editBtn.getAttribute("data-article-id");
        const art = gDynamicById.get(String(id || ""));
        if (art) populateEditorFromArticle(art);
        return;
      }
      const delBtn = e.target.closest(".js-delete-seo-article");
      if (delBtn) {
        const id = delBtn.getAttribute("data-article-id");
        const slug = delBtn.getAttribute("data-article-slug") || "";
        handleDeleteArticle(id, slug);
      }
    });
  }

  function initSeoPage() {
    renderFaqRows([]);
    bindEvents();
    recomputeLiveScore();
    C.registerReloadHandler(() => loadOverview(true));
    loadOverview(false);
  }

  C.registerPage("seo", initSeoPage);
})();
