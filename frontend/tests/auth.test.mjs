import test from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { createServer } from 'vite';
import { notifyUnauthorized, onUnauthorized } from '../src/shared/api/authEvents.ts';

test('unauthorized event notifies listeners and supports unsubscribe', () => {
  let count = 0;
  const unsubscribe = onUnauthorized(() => {
    count += 1;
  });
  notifyUnauthorized();
  assert.equal(count, 1);
  unsubscribe();
  notifyUnauthorized();
  assert.equal(count, 1);
});

test('apiClient emits unauthorized event on 401 unless skipped', async () => {
  const server = await createServer({ server: { middlewareMode: true }, appType: 'custom' });
  const originalFetch = globalThis.fetch;
  const originalWindow = globalThis.window;
  let unauthorizedCalls = 0;
  let lastInit = null;
  globalThis.window = { setTimeout: globalThis.setTimeout, clearTimeout: globalThis.clearTimeout };
  globalThis.fetch = async (_url, init) => {
    lastInit = init;
    return new Response(JSON.stringify({ detail: 'Authentication required.' }), {
      status: 401,
      headers: { 'content-type': 'application/json' },
    });
  };
  try {
    const events = await server.ssrLoadModule('/src/shared/api/authEvents.ts');
    const { request } = await server.ssrLoadModule('/src/shared/api/apiClient.ts');
    const unsub = events.onUnauthorized(() => {
      unauthorizedCalls += 1;
    });
    await assert.rejects(() => request('/invoices'), (error) => error.status === 401);
    assert.equal(lastInit.credentials, 'include');
    assert.equal(unauthorizedCalls, 1);

    await assert.rejects(
      () => request('/auth/login', { method: 'POST', skipAuthRedirect: true }),
      (error) => error.status === 401,
    );
    assert.equal(unauthorizedCalls, 1);
    unsub();
  } finally {
    globalThis.fetch = originalFetch;
    globalThis.window = originalWindow;
    await server.close();
  }
});

test('app shell renders operator name and logout button', async () => {
  const server = await createServer({ server: { middlewareMode: true }, appType: 'custom' });
  try {
    const { AppShell } = await server.ssrLoadModule('/src/app/shell/AppShell.tsx');
    const html = renderToStaticMarkup(
      createElement(
        MemoryRouter,
        null,
        createElement(AppShell, { degraded: null, operatorName: 'frontdesk', onLogout: () => {} }),
      ),
    );
    assert.ok(html.includes('frontdesk'));
    assert.ok(html.includes('Log out'));
  } finally {
    await server.close();
  }
});

test('login page renders sign-in form fields and submit button', async () => {
  const server = await createServer({ server: { middlewareMode: true }, appType: 'custom' });
  try {
    const { AuthProvider } = await server.ssrLoadModule('/src/features/auth/application/AuthContext.tsx');
    const { LoginPage } = await server.ssrLoadModule('/src/features/auth/presentation/LoginPage.tsx');
    const html = renderToStaticMarkup(
      createElement(
        MemoryRouter,
        { initialEntries: ['/login'] },
        createElement(AuthProvider, null, createElement(LoginPage)),
      ),
    );
    assert.ok(html.includes('Operator sign in'));
    assert.ok(html.includes('name="username"'));
    assert.ok(html.includes('name="password"'));
    assert.ok(html.includes('Sign in'));
  } finally {
    await server.close();
  }
});
