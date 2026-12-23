import test from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { createServer } from 'vite';

test('schema notice is inside the shell below the header and clears when ready', async () => {
  const server = await createServer({ server: { middlewareMode: true }, appType: 'custom' });
  try {
    const { AppShell } = await server.ssrLoadModule('/src/app/shell/AppShell.tsx');
    const render = (degraded) => renderToStaticMarkup(createElement(MemoryRouter, null, createElement(AppShell, { degraded })));
    const warning = render('Database revision old; expected head. Run alembic upgrade head.');
    assert.ok(warning.indexOf('<header') < warning.indexOf('ui-alert--warning'));
    assert.ok(warning.includes('role="status"') && warning.includes('expected head'));
    const healthy = render(null);
    assert.ok(healthy.includes('app-shell__notice-slot'));
    assert.ok(!healthy.includes('ui-alert--warning'));
  } finally {
    await server.close();
  }
});
