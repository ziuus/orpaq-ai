/* Actual layout/page components in a browserless DOM. Inert read-only API
   fixtures; no server, browser, discovery worker, credential or provider calls. */
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const ts = require('typescript');
const { JSDOM } = require('jsdom');

for (const extension of ['.ts', '.tsx']) {
  require.extensions[extension] = (module, filename) => {
    const { outputText } = ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
      compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true },
      fileName: filename,
    });
    module._compile(outputText, filename);
  };
}

test('fresh local dashboard, old login bookmark, and blocked remote/configured API origins', async () => {
  const dom = new JSDOM('<div id="root"></div>', { url: 'http://127.0.0.1:3001/' });
  global.window = dom.window;
  global.document = dom.window.document;
  global.localStorage = dom.window.localStorage;
  Object.defineProperty(global, 'navigator', { configurable: true, value: dom.window.navigator });
  global.IS_REACT_ACT_ENVIRONMENT = true;
  const React = require('react');
  const { createRoot } = require('react-dom/client');
  const { renderToString } = require('react-dom/server');
  const { act } = React;
  const previous = { fetch: global.fetch, moduleLoad: Module._load, api: process.env.NEXT_PUBLIC_API_URL };
  const traces = [];
  const redirects = [];
  process.env.NEXT_PUBLIC_API_URL = 'http://127.0.0.1:8000/api/v1';

  // Actual dashboard and layout, with only read-only list/stats transport
  // substituted. Any unexpected worker/POST/external call fails the fixture.
  Module._load = function(request, parent, isMain) {
    if (request === './globals.css') return {};
    if (request === 'next/navigation') return { useRouter: () => ({ push: value => redirects.push(value) }) };
    if (request === '@/lib/api') return {
      leadsApi: {
        getLeads: async () => { traces.push('leads'); return { leads: [] }; },
        getStats: async () => { traces.push('stats'); return { leads: { total: 0, hot: 0, medium: 0, low: 0 } }; },
      },
    };
    if (request.startsWith('@/')) request = path.join(__dirname, '../src', request.slice(2));
    return previous.moduleLoad.call(this, request, parent, isMain);
  };
  global.fetch = async (url, options = {}) => {
    const parsed = new URL(url);
    assert.equal(parsed.origin, 'http://127.0.0.1:8000');
    assert.ok(!options.method || options.method === 'GET');
    traces.push(parsed.pathname);
    if (parsed.pathname === '/api/v1/suggestions') return new Response('[]');
    if (parsed.pathname === '/api/v1/research-candidates') return new Response('{"total":0,"candidates":[],"next_cursor":null}');
    throw new Error('Unexpected request: ' + parsed.pathname);
  };

  const RootLayout = require('../src/app/layout.tsx').default;
  const Dashboard = require('../src/app/page.tsx').default;
  const FormerLogin = require('../src/app/login/page.tsx').default;
  const { LocalWorkspaceGate } = require('../src/lib/local-workspace.tsx');
  let root;
  const renderRoute = async (Page, origin) => {
    if (root) await act(async () => root.unmount());
    dom.reconfigure({ url: origin });
    global.localStorage = dom.window.localStorage;
    root = createRoot(document.getElementById('root'));
    const layout = RootLayout({ children: React.createElement(Page) });
    // Mount exactly the root layout's body subtree, avoiding nested <html>
    // markup in the DOM test container. Server rendering is verified below.
    const subtree = layout.props.children.props.children;
    assert.equal(subtree.type, LocalWorkspaceGate);
    await act(async () => root.render(subtree));
  };

  try {
    const ssr = renderToString(React.createElement(RootLayout, null, React.createElement(Dashboard)));
    assert.match(ssr, /Checking local workspace/);
    assert.doesNotMatch(ssr, /Evidence review queue/);
    assert.equal(traces.length, 0);

    await renderRoute(Dashboard, 'http://127.0.0.1:3001/');
    assert.match(document.body.textContent, /Evidence review queue/);
    assert.match(document.body.textContent, /Local workspace · No account/);
    assert.match(document.body.textContent, /No reviewed research recorded yet/);
    assert.deepEqual(redirects, []);
    assert.ok(traces.includes('leads'));
    assert.ok(traces.includes('stats'));
    assert.ok(traces.includes('/api/v1/research-candidates'));

    const count = traces.length;
    await renderRoute(FormerLogin, 'http://127.0.0.1:3001/login');
    assert.match(document.body.textContent, /No account or password is required/);
    assert.equal(document.querySelector('input[type=email],input[type=password],form'), null);
    assert.equal(document.querySelector('a').getAttribute('href'), '/');
    assert.equal(traces.length, count);

    // Direct navigation through the old bookmark must not expose a remote UI.
    for (const page of [Dashboard, FormerLogin]) {
      await renderRoute(page, 'https://external.example/');
      assert.match(document.querySelector('[role=alert]').textContent, /Local workspace unavailable/);
      assert.doesNotMatch(document.body.textContent, /Evidence review queue/);
      assert.equal(traces.length, count);
    }
    for (const api of ['https://external.example/api/v1', 'http://127.0.0.1.evil.example/api/v1', 'not a URL']) {
      process.env.NEXT_PUBLIC_API_URL = api;
      await renderRoute(Dashboard, 'http://127.0.0.1:3001/');
      assert.match(document.querySelector('[role=alert]').textContent, /Local workspace unavailable/);
      assert.equal(traces.length, count);
    }
    assert.deepEqual(redirects, []);
  } finally {
    if (root) await act(async () => root.unmount());
    global.fetch = previous.fetch;
    Module._load = previous.moduleLoad;
    if (previous.api === undefined) delete process.env.NEXT_PUBLIC_API_URL;
    else process.env.NEXT_PUBLIC_API_URL = previous.api;
    dom.window.close();
  }
});
