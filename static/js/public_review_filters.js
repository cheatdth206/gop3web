/* Filter already-rendered verified reviews; never creates review content or fetches additional data. */
(() => {
  "use strict";
  function init() {
    const grid = document.getElementById("reviewsGrid");
    const services = document.getElementById("reviewServiceFilter");
    const stars = document.getElementById("reviewRatingFilter");
    const result = document.getElementById("reviewFilterResult");
    if (!grid || !services || !stars || !result) return;
    const currentCards = () => Array.from(grid.querySelectorAll(".review-verified-card"));
    const serviceFor = card => (card.querySelector(".review-service-row .seo-badge")?.textContent || "").trim();
    const ratingFor = card => {
      const row = card.querySelector(".review-stars");
      if (!row) return "";
      const label = row.getAttribute("aria-label") || "";
      const rating = label.match(/([1-5])\s+trên\s+5/);
      if (rating) return rating[1];
      const selected = row.querySelectorAll(".fa-solid.fa-star").length;
      return selected >= 1 && selected <= 5 ? String(selected) : "";
    };
    function updateServices() {
      const before = services.value;
      const values = [...new Set(currentCards().map(serviceFor).filter(Boolean))].sort((a,b)=>a.localeCompare(b,"vi"));
      const blank = document.createElement("option");
      blank.value = ""; blank.textContent = "Tất cả dịch vụ";
      services.replaceChildren(blank);
      for (const value of values) {
        const option = document.createElement("option");
        option.value = value; option.textContent = value; services.append(option);
      }
      if (values.includes(before)) services.value = before;
    }
    function apply() {
      let shown = 0;
      const cards = currentCards();
      for (const card of cards) {
        const visible = (!services.value || serviceFor(card) === services.value) && (!stars.value || ratingFor(card) === stars.value);
        card.hidden = !visible;
        if (visible) shown++;
      }
      const filtering = Boolean(services.value || stars.value);
      result.hidden = !filtering;
      result.textContent = shown ? `Hiển thị ${shown} đánh giá phù hợp trong danh sách.` : "Không có đánh giá phù hợp với bộ lọc hiện tại.";
    }
    services.addEventListener("change",apply);
    stars.addEventListener("change",apply);
    new MutationObserver(()=>{updateServices();apply();}).observe(grid,{childList:true});
    updateServices();apply();
  }
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",init,{once:true});else init();
})();
