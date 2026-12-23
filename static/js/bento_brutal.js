/* Public storefront presentation only. Existing order handlers, API, QR and
 * validator state remain the source of truth. No network calls or fake data. */
(() => {
  "use strict";
  const doc = document;
  const q = (s, root = doc) => root.querySelector(s);
  const qa = (s, root = doc) => Array.from(root.querySelectorAll(s));
  const make = (tag, cls, value) => {const e=doc.createElement(tag);if(cls)e.className=cls;if(value!==undefined)e.textContent=value;return e;};
  function init() {
    if (!doc.body.classList.contains("lh-landing-body")) {
      if(location.pathname==="/tra-cuu") initLookupHelp();
      return;
    }
    const home = doc.body;
    const header = q(".ct-public-header");
    if(header){
      if(!header.id)header.id="bentoSiteHeader";
      const desktopNav=q(".dth-pc-nav",header);if(desktopNav&&!desktopNav.id)desktopNav.id="bentoDesktopNav";
      if(desktopNav){
        const labels=[["Tất cả","/#dthServicePicker"],["Locket","/?tab=locket"],["Liên Quân","/?tab=hotlike"],["MXH","/?tab=mxh"],["Top","/?tab=top"],["GiftCode","/?tab=giftcode"],["Free Tools","/?tab=tools"],["Tra cứu","/tra-cuu"]];
        // Keep existing navigation links and their listeners; add route chips separately.
        const existing=qa("a",desktopNav);
        existing.forEach(a=>a.classList.add("bento-nav-existing"));
        labels.forEach(([text,href])=>{const a=make("a","ct-header-nav-link bento-nav-new",text);a.href=href;desktopNav.append(a);});
      }
      const cart=q("#headerCartBtn",header),badge=q("#headerCartBadge",header);
      if(cart&&badge){const count=make("span","bento-cart-count");count.setAttribute("aria-hidden","true");cart.append(count);const sync=()=>{count.textContent=(badge.textContent.trim()||"0")+"/10";};new MutationObserver(sync).observe(badge,{childList:true,characterData:true,subtree:true});sync();}
      const desktopCurrency=q(".dth-pc-currency-wrap",header);if(desktopCurrency&&!desktopCurrency.id)desktopCurrency.id="bentoDesktopCurrency";
      const title=q(".brand-title",header);
      if(title) title.textContent="DTHub"; const brandLink=q(".brand-link",header);if(brandLink)brandLink.setAttribute("aria-label","DTHub Trang chủ");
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
      // Reuse the same live search form, not a duplicate. Desktop has a left
      // quick-find panel and featured hero; mobile keeps hero above quick-find.
      const intro=make("div","bento-intro");
      const quick=make("section","BentoCard bento-quick-panel");
      quick.setAttribute("aria-label","Tìm và lọc dịch vụ");
      const quickTitle=make("h2","bento-quick-heading","Tìm đúng dịch vụ");
      quick.append(quickTitle);
      if(search)quick.append(search);
      quick.append(filter);
      if(hero){hero.before(intro);intro.append(hero,quick);}else picker.insertBefore(quick,grid);
      qa(".dth-svc-card",grid).forEach(card=>{card.classList.add("BentoCard");card.dataset.bentoKind=byKey(card);});
      const locket=q("[data-bento-kind=locket]",grid);
      if(hero&&locket){const featured=make("a","bento-featured-link");featured.href="/?tab=locket";hero.append(featured);
        const sync=()=>{const name=q(".dth-svc-card__title",locket)?.textContent.trim()||"Locket Gold";const price=q(".dth-svc-card__price",locket)?.textContent.trim()||"";featured.textContent=locket.classList.contains("is-maintenance")?name+" · Đang bảo trì":name+" · "+price+" →";featured.hidden=locket.classList.contains("is-maintenance");};
        new MutationObserver(sync).observe(locket,{childList:true,characterData:true,subtree:true,attributes:true,attributeFilter:["class"]});sync();}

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
    // Use actual cart service_type from the existing read-only cart getter. Never parse names or set prices.
    const cartList=q("#cartItemsList");
    if(cartList){const syncCart=()=>{if(typeof getCartItems!=="function")return;const items=getCartItems();qa(".dth-cart-item[data-cart-idx]",cartList).forEach(row=>{const kind=String(items[Number(row.dataset.cartIdx)]?.service_type||"").toLowerCase();row.dataset.bentoService=kind;});};new MutationObserver(syncCart).observe(cartList,{childList:true,subtree:true});syncCart();}
    qa(".lh-panel-prose-details").forEach(el=>{el.open=false;});
    const pay=q("#paymentModal");
    if(pay){pay.classList.add("VietQRModal");const btn=q("#btnConfirmPaidNow",pay);if(btn){btn.classList.add("BrutalButton");const label=q("span",btn);if(label)label.textContent="KIỂM TRA ĐƠN — Tôi đã chuyển khoản";}}
    qa(".pkg-card,.hotlike-service-option").forEach(el=>el.classList.add("PackageOptionCard"));
    // Present the existing four card-theme options without changing the
    // selected field, validation, gifting or submit logic.
    qa(".dth-gift3d-options select[id$=GiftTheme]").forEach(select=>{
      const choices=make("div","bento-gift-choices");
      choices.setAttribute("role","group");choices.setAttribute("aria-label",select.getAttribute("aria-label")||"Chủ đề thiệp quà");
      const update=()=>qa("button",choices).forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.option===select.value)));
      Array.from(select.options).forEach(opt=>{
        const button=make("button","bento-gift-choice",opt.textContent);
        button.type="button";button.dataset.option=opt.value;button.disabled=opt.disabled;
        button.addEventListener("click",()=>{select.value=opt.value;select.dispatchEvent(new Event("change",{bubbles:true}));update();});
        choices.append(button);
      });
      select.after(choices);select.classList.add("bento-gift-select");select.setAttribute("aria-hidden","true");select.tabIndex=-1;
      select.addEventListener("change",update);update();
    });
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
  function initLookupHelp(){
    const main=q("#main-content"),mount=q("#lookupResultMount");
    if(!main||!mount||q("#bentoLookupFaq"))return;
    const section=make("section","BentoCard bento-lookup-faq");section.id="bentoLookupFaq";
    section.append(make("h2","","Câu hỏi thường gặp"));
    [["Cần gì để tra cứu đơn?","Nhập mã đơn và số điện thoại đã dùng khi đặt hàng. Nếu đã đăng nhập, bạn có thể tra cứu đơn thuộc tài khoản của mình."],["Đã chuyển tiền nhưng chưa thấy cập nhật?","Giữ nguyên mã đơn và thông tin chuyển khoản. Sử dụng chức năng yêu cầu đối chiếu ngay trên trang này nếu giao dịch chưa được nhận diện."],["Tìm hỗ trợ ở đâu?","Kiểm tra trạng thái hệ thống hoặc xem phần hỗ trợ trên trang chủ."]].forEach(([title,body])=>{
      const row=make("details","bento-faq-row");row.append(make("summary","",title),make("p","",body));section.append(row);
    });
    const links=make("div","bento-faq-links");
    for(const [label,href] of [["Trạng thái hệ thống","/status"],["Hỗ trợ","/#khac"]]){const a=make("a","BrutalButton",label);a.href=href;links.append(a);}
    section.append(links);mount.after(section);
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
    const token=getComputedStyle(doc.documentElement);
    const c=Object.fromEntries(Object.entries({ink:"ink",paper:"paper",yellow:"yellow-accent",green:"mint",surface:"surface"}).map(([key,name])=>[key,token.getPropertyValue("--bb-"+name).trim()]));
    ctx.fillStyle=c.paper;ctx.fillRect(0,0,w,h);
    ctx.fillStyle=c.ink;ctx.fillRect(18,22,w-30,h-30);
    ctx.fillStyle=c.surface;ctx.fillRect(10,12,w-28,h-30);
    ctx.strokeStyle=c.ink;ctx.lineWidth=4;ctx.strokeRect(10,12,w-28,h-30);
    ctx.fillStyle=c.yellow;ctx.fillRect(12,14,w-32,94);
    ctx.textAlign="center";ctx.font="800 28px sans-serif";ctx.fillStyle=c.ink;ctx.fillText("✦ DTHub",w/2,56);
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
    ctx.textAlign="center";ctx.font="13px sans-serif";ctx.fillText("DTHub • BIÊN LAI",w/2,y+56);
  }
  if(doc.readyState==="loading")doc.addEventListener("DOMContentLoaded",init,{once:true});else init();
})();
