// Run on a loaded demo in the browser console with the tree open and closed.
// Sweep 320–1440px, including 759/760/761 and 1300/1301. Use real pointer
// clicks at each tab center, then Home, ArrowLeft, ArrowRight and End.
// Repeat with short and wrapping /projects errors after refreshing the demo.
(() => {
  const toolbar = document.querySelector('.lab-toolbar');
  const banner = document.querySelector('.lab-banner');
  if (banner && banner.getBoundingClientRect().top < toolbar.getBoundingClientRect().bottom) {
    throw Error('Error banner covers the toolbar');
  }
  const tabs = [...toolbar.querySelectorAll('[role="tab"]')];
  const actions = toolbar.querySelector('.toolbar-actions').getBoundingClientRect();
  const buttons = [...toolbar.querySelectorAll('button')].filter(button => button.offsetWidth);
  if (tabs.length !== 4 || tabs.some(tab => !buttons.includes(tab))) throw Error('Missing canvas tab');
  if (document.documentElement.scrollWidth > innerWidth || document.body.scrollWidth > innerWidth) {
    throw Error('Page exceeds viewport width');
  }
  for (const button of buttons) {
    const box = button.getBoundingClientRect();
    const hit = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
    if (!button.contains(hit) || box.left < 0 || box.right > innerWidth ||
        box.top < 0 || box.bottom > toolbar.getBoundingClientRect().bottom) {
      throw Error('Clipped or blocked control ' + (button.id || button.className));
    }
    if (tabs.includes(button) && box.left < actions.right && box.right > actions.left &&
        box.top < actions.bottom && box.bottom > actions.top) throw Error('Actions overlap ' + button.id);
  }
  const selected = tabs.filter(tab => tab.ariaSelected === 'true');
  if (selected.length !== 1 || document.querySelector('#lab-canvas-panel')?.getAttribute('aria-labelledby') !== selected[0].id) {
    throw Error('Canvas and selected tab disagree');
  }
  return selected[0].id;
})();
