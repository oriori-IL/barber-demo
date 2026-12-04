(function () {
  "use strict";

  var grid = document.getElementById("galleryGrid");
  if (!grid) return;

  var images;
  try {
    images = JSON.parse(grid.dataset.images || "[]");
  } catch (e) {
    images = [];
  }
  if (!images.length) return;

  var cells = Array.prototype.slice.call(grid.querySelectorAll(".gallery-cell"));
  var cellCount = cells.length;

  function fillCellInstant(cell, item) {
    var img = cell.querySelector("img");
    var cap = cell.querySelector(".gallery-caption");
    img.src = item.src;
    img.alt = item.caption || "";
    if (cap) cap.textContent = item.caption || "";
  }

  function fillCellFaded(cell, item) {
    cell.classList.add("is-fading");
    window.setTimeout(function () {
      fillCellInstant(cell, item);
      cell.classList.remove("is-fading");
    }, 260);
  }

  // initial fill - if fewer photos than slots, the pool simply repeats
  cells.forEach(function (cell, i) {
    fillCellInstant(cell, images[i % images.length]);
  });

  // nothing left to rotate in if the whole pool already fits on screen
  if (images.length <= cellCount) return;

  var poolIndex = cellCount % images.length;
  var cellIndex = 0;

  window.setInterval(function () {
    var item = images[poolIndex % images.length];
    fillCellFaded(cells[cellIndex % cellCount], item);
    poolIndex++;
    cellIndex++;
  }, 3200);
})();
