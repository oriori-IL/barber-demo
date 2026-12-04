(function () {
  "use strict";
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // ---- reveal on scroll ----
  var items = document.querySelectorAll(".reveal");
  if ("IntersectionObserver" in window && !reduce) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); }
      });
    }, { threshold: 0.12, rootMargin: "0px 0px -40px 0px" });
    items.forEach(function (el) { io.observe(el); });
  } else {
    items.forEach(function (el) { el.classList.add("in"); });
  }

  // ---- animated counters ----
  function runCounter(el) {
    var target = parseFloat(el.dataset.count), dec = parseInt(el.dataset.decimals || "0", 10);
    var suffix = el.dataset.suffix || "", start = null, dur = 1600;
    function fmt(v) { return (dec ? v.toFixed(dec) : Math.round(v).toLocaleString("en-US")) + suffix; }
    if (reduce) { el.textContent = fmt(target); return; }
    function step(ts) {
      if (!start) start = ts;
      var p = Math.min((ts - start) / dur, 1), eased = 1 - Math.pow(1 - p, 3);
      el.textContent = fmt(target * eased);
      if (p < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }
  document.querySelectorAll("[data-count]").forEach(function (el) { setTimeout(function () { runCounter(el); }, 500); });

  // ---- before / after slider ----
  var ba = document.getElementById("beforeAfter");
  if (ba) {
    var range = ba.querySelector("input"), before = ba.querySelector(".ba-before"), handle = ba.querySelector(".ba-handle");
    var setPos = function (v) {
      // RTL: "before" covers the right side of the frame
      before.style.clipPath = "inset(0 0 0 " + (100 - v) + "%)";
      handle.style.left = (100 - v) + "%";
    };
    range.addEventListener("input", function () { setPos(range.value); });
    setPos(range.value);
  }

  // ---- gallery lightbox ----
  var lb = document.getElementById("lightbox");
  if (lb) {
    var lbImg = lb.querySelector("img"), lbCap = lb.querySelector(".lb-cap");
    document.querySelectorAll(".m-item").forEach(function (b) {
      b.addEventListener("click", function () {
        lbImg.src = b.dataset.src; lbCap.textContent = b.dataset.caption || "";
        lb.hidden = false; document.body.style.overflow = "hidden";
      });
    });
    var close = function () { lb.hidden = true; document.body.style.overflow = ""; };
    lb.addEventListener("click", function (e) { if (e.target === lb || e.target.closest(".lb-close")) close(); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") close(); });
  }

  // ---- broken external image fallback ----
  document.querySelectorAll("img").forEach(function (img) {
    img.addEventListener("error", function () { img.closest(".m-item, .member-ph, .ba")?.classList.add("img-missing"); img.style.visibility = "hidden"; }, { once: true });
  });
})();
