(() => {
  const orders=document.getElementById("ctvDailyOrders"), profit=document.getElementById("ctvProfitPerOrder");
  if(!orders||!profit) return;
  function update(){
    const qty=Math.max(1,Math.min(100,Math.trunc(Number(orders.value)||1)));
    const gain=Math.max(0,Math.min(1000000,Math.trunc(Number(profit.value)||0)));
    document.getElementById("ctvDailyValue").textContent=String(qty);
    document.getElementById("ctvMonthlyEstimate").textContent=(qty*gain*30).toLocaleString("vi-VN")+"đ";
  }
  orders.addEventListener("input",update);profit.addEventListener("input",update);update();
})();
