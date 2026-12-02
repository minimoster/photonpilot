import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import ExperimentCanvas from '../src/components/ExperimentCanvas';

test('the default spectra tab renders before a run or cursor exists', () => {
  const noop = () => {};
  const html = renderToStaticMarkup(createElement(ExperimentCanvas, {
    tab: 'spectra', selectedWidths: [], cornerNm: 0, onTabChange: noop,
    onWidthsChange: noop, onCornerChange: noop, onCompare: noop, onIterate: noop, onExport: noop,
  }));
  assert.match(html, /尚无候选指标/);
});
