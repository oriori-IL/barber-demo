/* Static-demo shell: explains, instead of failing, the actions a link without a
   server can't perform (saving admin forms, dialing the invented numbers...). */
(function () {
  "use strict";
  var toast = document.createElement("div");
  toast.className = "demo-toast"; toast.hidden = true;
  toast.style.cssText = "position:fixed;bottom:100px;left:50%;transform:translateX(-50%);z-index:999;padding:14px 22px;border-radius:14px;background:rgba(12,20,40,.96);border:1px solid rgba(106,168,255,.4);color:#fff;font-weight:600;font-size:14.5px;box-shadow:0 20px 50px rgba(0,0,0,.5);max-width:90vw;text-align:center;font-family:Heebo,system-ui,sans-serif";
  document.addEventListener("DOMContentLoaded", function () { document.body.appendChild(toast); });
  var timer;
  function say(msg) { toast.textContent = msg; toast.hidden = false; clearTimeout(timer); timer = setTimeout(function () { toast.hidden = true; }, 3400); }
  window.demoSay = say;

  document.addEventListener("click", function (e) {
    var a = e.target.closest("a[href]");
    if (!a) return;
    var href = a.getAttribute("href");
    if (href.indexOf("https://wa.me") === 0) { e.preventDefault(); say("באתר האמיתי הכפתור פותח שיחת וואטסאפ ישירה עם הספר 💬"); }
    else if (href.indexOf("tel:") === 0) { e.preventDefault(); say("באתר האמיתי הלחיצה מחייגת ישר למספרה 📞"); }
    else if (href === "#demo") { e.preventDefault(); say("בגרסת ההדגמה העמוד הזה סגור. באתר האמיתי הכל פעיל ✨"); }
  }, true);

  document.addEventListener("submit", function (e) {
    e.preventDefault();
    say("זו גרסת הדגמה, אז שינויים לא נשמרים. במערכת האמיתית זה נשמר מיד ✔");
  }, true);
})();
