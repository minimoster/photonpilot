// Run in the browser console on a loaded spectrum after scrolling to the cursor.
// Cover ER (10, 11, 12 dB with a 10 dB goal), transmission (-3.4 dB) and S(p1,p1)
// reflection (-20.8, -20, -20 dB). Use three samples at 1500, 1550 and 1600 nm.
// Check 320x640, 639/640/641x640, 760x640 and 1440x900 desktop, 320x568 and 400x720 touch.
// Toggle the tree and resize the drawer (Home/End). Repeat after clicking and dragging.
(() => {
  const plot = document.querySelector('.ec-plot');
  const slider = document.querySelector('.ec-scrubber input');
  const drawer = document.querySelector('.ec-data-drawer');
  if (!plot || !slider || slider.disabled || !drawer) throw Error('Load a multi-point spectrum first');
  const workspace = plot.closest('.ec-spectrum-workspace');
  if (document.documentElement.scrollWidth > innerWidth || document.body.scrollWidth > innerWidth ||
      workspace.scrollWidth > workspace.clientWidth) {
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
  const index = slider.valueAsNumber;
  const axis = plot.querySelector('.ec-axis-border');
  const cursor = plot.querySelector('.ec-cursor-line');
  const expectedX = axis.x.baseVal.value + axis.width.baseVal.value * index / 2;
  const readout = workspace.querySelector('.ec-readout').textContent;
  if (slider.max !== '2' || !readout.includes((1500 + 50 * index).toFixed(2)) ||
      Math.abs(cursor.x1.baseVal.value - expectedX) > 0.1) {
    throw Error('Expected matching sample index, wavelength and cursor on the three-point fixture');
  }
  return slider.value;
})();
