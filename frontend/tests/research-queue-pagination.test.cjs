/* Browserless React component and the real local HTTP handler over ASGI.
   All records are fictional. No live server, browser or provider is used. */
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const ts = require('typescript');
const { JSDOM } = require('jsdom');

for (const extension of ['.ts', '.tsx']) {
  require.extensions[extension] = (module, filename) => {
    const { outputText } = ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
      compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
      fileName: filename,
    });
    module._compile(outputText, filename);
  };
}

const ROUTE = '/api/v1/research-candidates';
const input = n => ({
  name: 'Fictional pagination workshop ' + n,
  location: 'Fictional city',
  category: 'Fictional workshop',
  source_url: 'https://workshop.example/evidence',
  observed_on: '2026-01-02',
  observation: 'A fictional observation about an evidence page.',
  proposed_service: 'A fictional improvement for local testing.',
  benefit_hypothesis: 'A hypothetical benefit, not a measured claim.',
  contact_page_url: null,
  reviewed_public_business_record: true,
});

test('continue, retry, correct an older record and keep the loaded queue', async () => {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'orpaq-pages-fixture-'));
  const dom = new JSDOM('<div id="root"></div>', { url: 'http://127.0.0.1:3000' });
  global.window = dom.window;
  global.document = dom.window.document;
  Object.defineProperty(global, 'navigator', { configurable: true, value: dom.window.navigator });
  global.IS_REACT_ACT_ENVIRONMENT = true;
  const React = require('react');
  const { act } = React;
  const { createRoot } = require('react-dom/client');
  const { ResearchQueue } = require('../src/components/dashboard/research-queue.tsx');
  const oldFetch = global.fetch;
  const oldApi = process.env.NEXT_PUBLIC_API_URL;
  process.env.NEXT_PUBLIC_API_URL = 'http://127.0.0.1:8000/api/v1';
  const traces = [];
  let failureMode = null;
  const bridge = request => {
    const result = spawnSync(process.env.PYTHON || 'python', [path.join(__dirname, 'research-api-fixture.py')], {
      input: JSON.stringify(request), encoding: 'utf8', timeout: 20000,
      env: { ...process.env, PYTHONDONTWRITEBYTECODE: '1', SQLITE_PATH: path.join(temp, 'fixture.db') },
    });
    assert.equal(result.status, 0, result.stderr);
    return JSON.parse(result.stdout);
  };
  global.fetch = async (url, options) => {
    const parsed = new URL(url);
    assert.equal(parsed.origin, 'http://127.0.0.1:8000');
    assert.equal(options.credentials, 'omit');
    assert.equal(options.redirect, 'error');
    assert.equal(options.cache, 'no-store');
    assert.equal(options.referrerPolicy, 'no-referrer');
    const request = {
      method: options.method || 'GET', path: parsed.pathname + parsed.search,
      body: options.body ? JSON.parse(options.body) : undefined,
    };
    traces.push(request);
    if (failureMode === 'network' && parsed.search) throw new Error('Fictional temporary failure');
    const response = bridge(request);
    if (failureMode === 'cursor' && parsed.search) response.data.next_cursor = parsed.searchParams.get('cursor');
    return new Response(JSON.stringify(response.data), { status: response.status });
  };
  const root = createRoot(document.getElementById('root'));
  const button = (label, scope = document) => [...scope.querySelectorAll('button')].find(n => n.textContent.trim() === label);
  const cards = () => [...document.querySelectorAll('article')];
  const names = () => cards().map(card => card.querySelector('h4').textContent);
  const field = name => document.querySelector('[name="' + name + '"]');
  const change = (name, value) => {
    const el = field(name);
    const proto = el.tagName === 'TEXTAREA' ? dom.window.HTMLTextAreaElement.prototype : dom.window.HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, value);
    el.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
  };
  const submit = () => act(async () => document.querySelector('form').dispatchEvent(new dom.window.Event('submit', { bubbles: true, cancelable: true })));

  try {
    for (const [offset, count] of [[0, 103], [103, 100]]) {
      const seeded = bridge(Array.from({ length: count }, (_, n) => ({
        method: 'POST', path: ROUTE, body: input(offset + n),
      })));
      assert.ok(seeded.every(item => item.status === 201));
    }
    const firstPage = bridge({ method: 'GET', path: ROUTE }).data;
    const nextPath = ROUTE + '?cursor=' + firstPage.next_cursor;
    const nextPage = bridge({ method: 'GET', path: nextPath }).data;
    assert.equal(firstPage.candidates.length, 100);
    assert.equal(nextPage.candidates.length, 100);
    const tailPath = ROUTE + '?cursor=' + nextPage.next_cursor;
    const tailPage = bridge({ method: 'GET', path: tailPath }).data;
    assert.equal(tailPage.candidates.length, 3);
    assert.equal(tailPage.next_cursor, null);
    const expected = firstPage.candidates.concat(nextPage.candidates, tailPage.candidates).map(row => row.name);

    await act(async () => root.render(React.createElement(ResearchQueue)));
    assert.deepEqual(names(), expected.slice(0, 100));
    assert.ok(button('Load older research'), 'older saved evidence must be reachable from the dashboard');
    assert.deepEqual(traces.map(item => item.path), [ROUTE]);

    for (const mode of ['network', 'cursor']) {
      failureMode = mode;
      await act(async () => button('Load older research').click());
      assert.deepEqual(names(), expected.slice(0, 100));
      assert.ok(document.querySelector('[role=alert]'));
      assert.ok(button('Load older research'));
      assert.equal(button('Correct evidence').disabled, false);
    }

    failureMode = null;
    await act(async () => {
      button('Load older research').click();
      button('Load older research')?.click();
    });
    assert.deepEqual(names(), expected.slice(0, 200));
    assert.equal(new Set(names()).size, 200);
    assert.ok(button('Load older research'));
    assert.equal(document.querySelector('[role=alert]'), null);
    assert.deepEqual(traces.map(item => item.path), [ROUTE, nextPath, nextPath, nextPath]);

    await act(async () => button('Correct evidence', cards().at(-1)).click());
    assert.equal(field('name').value, expected[199]);
    assert.equal(field('reviewed_public_business_record').checked, false);
    const correction = 'Corrected fictional evidence for the older boundary record.';
    await act(async () => {
      change('observation', correction);
      field('reviewed_public_business_record').click();
    });
    await submit();
    assert.equal(traces.at(-1).method, 'PUT');
    assert.equal(traces.at(-1).path, ROUTE + '/' + nextPage.candidates.at(-1).id);
    assert.equal(traces.at(-1).body.expected_revision, 1);
    assert.deepEqual(names(), expected.slice(0, 200));
    assert.match(cards().at(-1).textContent, /Revision 2/);
    assert.ok(cards().at(-1).textContent.includes(correction));

    // A new record is added without dropping any of the older loaded records.
    const values = input(500);
    await act(async () => {
      for (const [key, value] of Object.entries(values)) if (typeof value === 'string') change(key, value);
      field('reviewed_public_business_record').click();
    });
    await submit();
    assert.equal(traces.at(-1).method, 'POST');
    assert.deepEqual(names(), [values.name, ...expected.slice(0, 200)]);
    assert.ok(cards().at(-1).textContent.includes(correction));

    // Saving and correcting the boundary did not change the pending cursor.
    await act(async () => button('Load older research').click());
    assert.equal(traces.at(-1).path, tailPath);
    assert.deepEqual(names(), [values.name, ...expected]);
    assert.ok(cards()[200].textContent.includes(correction));
    assert.ok(!button('Load older research'));

    // Explicit refresh restarts from the newest page; the same older correction
    // remains persisted and reachable in the new traversal.
    await act(async () => button('Refresh research').click());
    assert.equal(cards().length, 100);
    assert.equal(names()[0], values.name);
    for (const count of [200, 204]) {
      assert.ok(button('Load older research'));
      await act(async () => button('Load older research').click());
      assert.equal(cards().length, count);
    }
    assert.ok(!button('Load older research'));
    assert.deepEqual(names(), [values.name, ...expected]);
    assert.ok(cards()[200].textContent.includes(correction));
    assert.equal(bridge({ method: 'GET', path: '/api/v1/leads' }).data.total, 0);
  } finally {
    await act(async () => root.unmount());
    global.fetch = oldFetch;
    if (oldApi === undefined) delete process.env.NEXT_PUBLIC_API_URL;
    else process.env.NEXT_PUBLIC_API_URL = oldApi;
    dom.window.close();
    fs.rmSync(temp, { recursive: true, force: true });
  }
});
