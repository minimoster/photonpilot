// Run in the browser console on a loaded spectrum after scrolling to the cursor.
// Cover ER (10, 11, 12 dB with a 10 dB goal) and S-matrix dB (around -3.4).
// Check 320x640 desktop, 320x568 and 400x720 touch, and 1440x900 desktop.
(() => {
  const plot = document.querySelector('.ec-plot');
  const slider = document.querySelector('.ec-scrubber input');
  const drawer = document.querySelector('.ec-data-drawer');
  if (!plot || !slider || slider.disabled || !drawer) throw Error('Load a multi-point spectrum first');
  if (document.documentElement.scrollWidth > innerWidth || document.body.scrollWidth > innerWidth) {
    throw Error('Page exceeds viewport width');
  }

  const title = plot.querySelector('.ec-axis-title[transform]').getBoundingClientRect();
  const ticks = plot.querySelectorAll('.ec-axis-label[text-anchor="end"]');
  if (!ticks.length) throw Error('Missing vertical scale');
  for (const tick of ticks) {
    const box = tick.getBoundingClientRect();
    if (box.bottom > title.top && box.top < title.bottom && box.left <= title.right) {
      throw Error('Vertical title overlaps tick ' + tick.textContent);
    }
  }

  const range = slider.getBoundingClientRect();
  if (range.bottom > drawer.getBoundingClientRect().top) throw Error('Drawer covers cursor');
  for (const fraction of [0.1, 0.5, 0.9]) {
    const hit = document.elementFromPoint(range.left + range.width * fraction, range.top + range.height / 2);
    if (hit !== slider) throw Error('Cursor is unreachable at ' + fraction);
  }
  return slider.value;
})();
