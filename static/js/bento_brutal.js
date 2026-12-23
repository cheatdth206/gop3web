/* Public storefront presentation only. Existing order handlers, API, QR and
 * validator state remain the source of truth. No network calls or fake data. */
(() => {
  "use strict";
  const doc = document;
  const q = (s, root = doc) => root.querySelector(s);
  const qa = (s, root = doc) => Array.from(root.querySelectorAll(s));
  const make = (tag, cls, value) => {const e=doc.createElement(tag);if(cls)e.className=cls;if(value!==undefined)e.textContent=value;return e;};
  function init() {
    if (!doc.body.classList.contains("lh-landing-body")) return;
    const home = doc.body;
    const header = q(".ct-public-header");
    if(header){
      const title=q(".brand-title",header);
      if(title) title.textContent="DTH PORTAL"; const brandLink=q(".brand-link",header);if(brandLink)brandLink.setAttribute("aria-label","DTH Portal Trang chủ");
      const icon=q(".brand-icon", header);
      if(icon){icon.replaceChildren(make("span","bento-star-mark","✦"));icon.setAttribute("aria-hidden","true");}
      const brand=q(".brand-text",header);
      if(brand) brand.append(make("span","StatusBadge bento-auto-pill","24/7 AUTO"));
    }
    const hero=q(".dth-ux-hero");
    if(hero) {
      hero.classList.add("BentoCard");
      const title=q(".dth-ux-hero-title",hero);
      if(title) title.textContent="HỆ THỐNG TỰ ĐỘNG 24/7";
      const subtitle=q(".dth-ux-hero-sub",hero);
      if(subtitle) subtitle.textContent="Chọn dịch vụ. Thanh toán VietQR. Theo dõi đơn dễ dàng.";
      const badge=q(".dth-native-hero-badge",hero);
      if(badge) badge.textContent="DỊCH VỤ SỐ • VIETQR";
      const art=q(".dth-native-hero-art",hero);
      if(art){
        const star=make("div","bento-hero-art");
        star.setAttribute("aria-hidden","true");
        star.append(make("span","bento-hero-star","✦"),make("span","bento-hero-spark","✧"));
        art.replaceWith(star);
      }
      const cta=q("#heroPrimaryCta");
      if(cta){cta.classList.add("BrutalButton");cta.textContent="KHÁM PHÁ DỊCH VỤ →";}
    }
    const picker=q("#dthServicePicker");
    const grid=q(".dth-svc-grid",picker||doc);
    if(picker&&grid){
      const filter=make("div","bento-filters");
      filter.setAttribute("role","group");filter.setAttribute("aria-label","Lọc dịch vụ");
      const byKey=card=>card.dataset.serviceCardTab||card.dataset.tabTarget||"tools";
      const groups={all:null,locket:new Set(["locket"]),game:new Set(["hotlike","chungsuc"]),mxh:new Set(["mxh"])};
      for(const [key,label] of [["all","Tất cả"],["locket","Locket"],["game","Game"],["mxh","MXH"]]){
        const button=make("button","BrutalButton bento-filter",label);
        button.type="button";button.dataset.bentoFilter=key;
        button.setAttribute("aria-pressed", String(key==="all"));
        button.addEventListener("click",()=>{
          qa("[data-bento-filter]",filter).forEach(b=>b.setAttribute("aria-pressed",String(b===button)));
          qa(".dth-svc-card",grid).forEach(card=>{card.classList.toggle("bento-filter-hidden",groups[key]!==null&&!groups[key].has(byKey(card)));});
        });
        filter.append(button);
      }
      const search=q("#heroQuickSearchForm");
      if(search){const field=q("#heroQuickSearchInput",search);if(field)field.placeholder="Dán UID, link hoặc tìm dịch vụ…";search.classList.add("bento-quick-search");}
      picker.insertBefore(filter,grid);
      if(search)picker.insertBefore(search,grid);
      qa(".dth-svc-card",grid).forEach(card=>{card.classList.add("BentoCard");card.dataset.bentoKind=byKey(card);});
      // Keep full catalog available after leaving a filtered overview.
      const reset=()=>{if(home.classList.contains("lh-step2-open")){qa(".bento-filter-hidden",grid).forEach(c=>c.classList.remove("bento-filter-hidden"));qa("[data-bento-filter]",filter).forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.bentoFilter==="all")));}};
      new MutationObserver(reset).observe(home,{attributes:true,attributeFilter:["class"]});
    }
    const trust=q("#dthTrustBar"),station=q("#dthBentoStation");
    if(trust&&grid){trust.classList.add("BentoCard");grid.append(trust);}
    const support=q("#khac");
    if(support){
      support.classList.add("BentoCard");
      const wrapper=support.closest(".dth-service-groups");
      if(wrapper&&station)station.after(wrapper);
    }
    const supportNav=q("[data-bento-support]");
    const syncSupportNav=()=>{if(location.hash==="#khac"&&!home.classList.contains("lh-step2-open")&&supportNav){qa("#dthMobileStickyBar .dth-sticky-btn").forEach(a=>{const on=a===supportNav;a.classList.toggle("is-active",on);if(on)a.setAttribute("aria-current","page");else a.removeAttribute("aria-current")});}};
    window.addEventListener("hashchange",syncSupportNav);
    supportNav?.addEventListener("click",()=>requestAnimationFrame(syncSupportNav));
    syncSupportNav();
    const pay=q("#paymentModal");
    if(pay){pay.classList.add("VietQRModal");const btn=q("#btnConfirmPaidNow",pay);if(btn){btn.classList.add("BrutalButton");const label=q("span",btn);if(label)label.textContent="KIỂM TRA ĐƠN — Tôi đã chuyển khoản";}}
    qa(".pkg-card,.hotlike-service-option").forEach(el=>el.classList.add("PackageOptionCard"));
    const receipt=q("#receiptModal");
    if(receipt){
      receipt.classList.add("DigitalReceipt");
      const footer=q(".modal-footer",receipt);
      if(footer&&!q(".bento-receipt-home",footer)){const print=make("button","BrutalButton bento-receipt-home","In biên lai");print.type="button";print.addEventListener("click",()=>window.print());const a=make("a","BrutalButton bento-receipt-home","Trang chủ");a.href="/";footer.append(print,a);}
      const update=()=>{
        if(receipt.hidden||receipt.style.display==="none")return;
        const order=window.__lastReceiptOrder||{};
        renderReceiptTicket(receipt,order);
      };
      new MutationObserver(update).observe(receipt,{attributes:true,attributeFilter:["style","class","aria-hidden"]});
    }
  }
  // The original receipt action supplies the order and owns open/download/share.
  // Draw a visual ticket from that exact existing object, never a demo state.
  function renderReceiptTicket(modal,order){
    const canvas=q("#receiptCanvas",modal);
    if(!canvas||!order||typeof order!=="object")return;
    const status=String(order.status||order.order_status||"").toUpperCase();
    const confirmed=["PAID","PROCESSING","DISPATCHING","COMPLETED","SUCCESS","FULFILLED"].includes(status)||(!status&&Boolean(order.paid_at));
    const state=confirmed?"THANH TOÁN THÀNH CÔNG":"CHƯA XÁC NHẬN THANH TOÁN";
    canvas.setAttribute("role","img");
    canvas.setAttribute("aria-label",state+" — "+String(order.order_id||order.order_code||""));
    const rows=[
      ["Mã đơn",order.order_id||order.order_code],
      ["Dịch vụ",order.package_name||order.service_name||order.service_label],
      ["Tài khoản / mục tiêu",order.username||order.uid||order.code||order.link||order.target||order.zalo],
      ["Phương thức",order.paid_by_voucher?"Voucher hoàn tiền":(order.payment_method||"VietQR")],
      ["Thời gian",order.paid_at||order.completed_at||order.created_at],
      ["Trạng thái đơn",status||"—"]
    ];
    if(order.voucher_code&&Number(order.voucher_discount)>0)rows.push(["Voucher",String(order.voucher_code)+" (−"+Number(order.voucher_discount).toLocaleString("vi-VN")+"đ)"]);
    if(order.voucher_remaining_after!==undefined&&order.voucher_remaining_after!==null&&order.voucher_remaining_after!=="")rows.push(["Số dư voucher",Number(order.voucher_remaining_after).toLocaleString("vi-VN")+"đ"]);
    const ctx=canvas.getContext("2d"),w=600,h=Math.max(760,310+rows.length*65+75);
    canvas.width=w;canvas.height=h;
    const c={ink:"#18181B",paper:"#FAF8F2",yellow:"#FFD91A",green:"#98F0DF"};
    ctx.fillStyle=c.paper;ctx.fillRect(0,0,w,h);
    ctx.fillStyle=c.ink;ctx.fillRect(18,22,w-30,h-30);
    ctx.fillStyle="#FFFFFF";ctx.fillRect(10,12,w-28,h-30);
    ctx.strokeStyle=c.ink;ctx.lineWidth=4;ctx.strokeRect(10,12,w-28,h-30);
    ctx.fillStyle=c.yellow;ctx.fillRect(12,14,w-32,94);
    ctx.textAlign="center";ctx.font="800 28px sans-serif";ctx.fillStyle=c.ink;ctx.fillText("✦ DTH PORTAL",w/2,56);
    ctx.font="700 17px sans-serif";ctx.fillText("BIÊN LAI ĐIỆN TỬ",w/2,82);
    ctx.fillStyle=confirmed?c.green:c.paper;ctx.fillRect(54,126,w-108,54);ctx.strokeRect(54,126,w-108,54);
    ctx.fillStyle=c.ink;ctx.font="bold 21px sans-serif";ctx.fillText(state,w/2,160);
    const amount=order.amount_formatted||(Number.isFinite(Number(order.amount))&&order.amount!==null&&order.amount!==undefined?Number(order.amount).toLocaleString("vi-VN")+"đ":"—");
    ctx.font="bold 38px monospace";ctx.fillText(String(amount),w/2,237,w-50);
    ctx.textAlign="left";
    let y=276;
    for(const [label,val] of rows){
      ctx.font="700 17px sans-serif";ctx.fillStyle=c.ink;ctx.fillText(label,36,y);
      ctx.font="bold 19px monospace";ctx.fillText(String(val??"—"),36,y+25,w-72);
      ctx.setLineDash([3,6]);ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(36,y+38);ctx.lineTo(w-36,y+38);ctx.stroke();ctx.setLineDash([]);
      y+=65;
    }
    // Decorative stripes only: no encoded order/account, no functional barcode.
    ctx.fillStyle=c.ink;for(let i=0;i<43;i++)ctx.fillRect(125+i*8,y+9,2+(i%4),28);
    ctx.textAlign="center";ctx.font="13px sans-serif";ctx.fillText("DTH PORTAL • BIÊN LAI",w/2,y+56);
  }
  if(doc.readyState==="loading")doc.addEventListener("DOMContentLoaded",init,{once:true});else init();
})();
