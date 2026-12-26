// Run in a loaded demo after opening tree then Pi, and again in reverse.
// Pass the last toolbar choice. Repeat with Escape and pass null after closing.
(expected => {
  const panels = {
    tree: ['.experiment-sidebar', '.sidebar-close'],
    pi: ['.pi-panel', '.pi-panel [aria-label="收起 Pi 面板"]'],
  };
  for (const [name, [panel, close]] of Object.entries(panels)) {
    if (!matchMedia(name === 'tree' ? '(max-width:759px)' : '(max-width:1179px)').matches) continue;
    if (!!document.querySelector(panel)?.offsetWidth !== (name === expected)) {
      throw Error('Unexpected overlay visibility for ' + name);
    }
    if (name !== expected) continue;
    const button = document.querySelector(close);
    const { x, y, width, height } = button.getBoundingClientRect();
    if (!button.contains(document.elementFromPoint(x + width / 2, y + height / 2))) {
      throw Error('Covered close button for ' + name);
    }
  }
})
