import test from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { createServer } from 'vite';
import { readFile } from 'node:fs/promises';

test('narrow invoice tables wrap actions and hide the completed column together', async () => {
  const css = await readFile(new URL('../src/features/invoices/presentation/invoiceHistory.css', import.meta.url), 'utf8');
  assert.match(css, /@container \(max-width: 1100px\)[\s\S]*?\.invoice-history__actions \{ flex-wrap: wrap/);
  assert.match(css, /@container \(max-width: 900px\)[\s\S]*?th:nth-child\(3\), \.invoice-history__table td:nth-child\(3\) \{ display: none/);
});

test('invoice lifecycle actions render as consistent buttons', async () => {
  const server = await createServer({ server: { middlewareMode: true }, appType: 'custom' });
  try {
    const { InvoiceLifecycleActions } = await server.ssrLoadModule('/src/features/invoices/presentation/InvoiceLifecycleActions.tsx');
    const html = renderToStaticMarkup(createElement(MemoryRouter, null, createElement(InvoiceLifecycleActions, {
      invoiceId: 42, onCancelled() {},
    })));
    assert.equal((html.match(/ui-button--secondary/g) ?? []).length, 2);
    assert.match(html, /ui-button--destructive/);
    assert.match(html, /invoices\/new\?invoiceId=42/);
  } finally {
    await server.close();
  }
});
