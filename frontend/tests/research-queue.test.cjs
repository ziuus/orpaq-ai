/* Browserless React DOM interaction + actual FastAPI via ASGI stdin/stdout bridge.
   No HTTP listener, browser automation, discovery worker or real research. */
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
    const result = ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
      compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true },
      fileName: filename,
    });
    module._compile(result.outputText, filename);
  };
}

test('local evidence form round trips actual API, exact retry and conflict; no scoring or outreach', async () => {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'orpaq-ui-fixture-'));
  const dom = new JSDOM('<div id="root"></div>', { url: 'http://127.0.0.1:3000' });
  global.window = dom.window;
  global.document = dom.window.document;
  Object.defineProperty(global, 'navigator', { configurable: true, value: dom.window.navigator });
  global.IS_REACT_ACT_ENVIRONMENT = true;
  const React = require('react');
  const { createRoot } = require('react-dom/client');
  const { act } = React;
  const { ResearchQueue } = require('../src/components/dashboard/research-queue.tsx');
  const { localResearchBase, researchApi } = require('../src/lib/research-api.ts');
  const old = { fetch: global.fetch, api: process.env.NEXT_PUBLIC_API_URL };
  process.env.NEXT_PUBLIC_API_URL = 'http://127.0.0.1:8000/api/v1';
  const traces = [];
  const bridge = (method, route, body) => {
    const result = spawnSync(process.env.PYTHON || 'python', [path.join(__dirname, 'research-api-fixture.py')], {
      input: JSON.stringify({ method, path: route, body }), encoding: 'utf8', timeout: 20000,
      env: { ...process.env, SQLITE_PATH: path.join(temp, 'fixture.db') },
    });
    assert.equal(result.status, 0, result.stderr);
    return JSON.parse(result.stdout);
  };
  global.fetch = async (url, options) => {
    assert.equal(new URL(url).origin, 'http://127.0.0.1:8000');
    assert.equal(options.credentials, 'omit');
    assert.equal(options.redirect, 'error');
    const route = new URL(url).pathname;
    const method = options.method || 'GET';
    const body = options.body ? JSON.parse(options.body) : undefined;
    traces.push({ method, route, body });
    const result = bridge(method, route, body);
    return new Response(JSON.stringify(result.data), { status: result.status, headers: { 'content-type': 'application/json' } });
  };
  const root = createRoot(document.getElementById('root'));
  const values = {
    name: 'Fixture Workshop', location: 'Fixture City', category: 'repair',
    source_url: 'https://workshop.example/services', observed_on: '2026-01-02',
    observation: 'Service page lists options, but no quote request form.',
    proposed_service: 'Structured quote request form',
    benefit_hypothesis: 'May reduce repetitive calls by collecting job details upfront.',
    contact_page_url: 'https://workshop.example/contact',
  };
  const field = name => document.querySelector('[name="' + name + '"]');
  const change = (name, value) => {
    const node = field(name);
    const prototype = node.tagName === 'TEXTAREA' ? dom.window.HTMLTextAreaElement.prototype : dom.window.HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(prototype, 'value').set.call(node, value);
    node.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
  };
  const fill = async data => {
    await act(async () => {
      for (const [name, value] of Object.entries(data)) change(name, value);
      if (!field('reviewed_public_business_record').checked) field('reviewed_public_business_record').click();
    });
  };
  const submit = async () => act(async () => document.querySelector('form').dispatchEvent(new dom.window.Event('submit', { bubbles: true, cancelable: true })));
  const records = () => document.querySelectorAll('article');
  try {
    assert.throws(() => localResearchBase('https://external.example/api/v1', 'http://127.0.0.1:3000'), /local-only/);
    assert.throws(() => localResearchBase('http://127.0.0.1:8000/api/v1', 'https://external.example'), /local-only/);
    process.env.NEXT_PUBLIC_API_URL = 'https://external.example/api/v1';
    await assert.rejects(researchApi.save({ ...values, reviewed_public_business_record: true }), /local-only/);
    assert.equal(traces.length, 0);
    process.env.NEXT_PUBLIC_API_URL = 'http://127.0.0.1:8000/api/v1';
    await act(async () => root.render(React.createElement(ResearchQueue)));
    assert.match(document.body.textContent, /No reviewed research recorded yet/);
    assert.equal(document.querySelector('button[type=submit]').disabled, true);
    await fill(values);
    assert.equal(document.querySelector('button[type=submit]').disabled, false);
    await submit();
    assert.match(document.querySelector('[role=status]').textContent, /Saved to the local review queue/);
    assert.equal(records().length, 1);
    for (const value of Object.values(values)) assert.ok(document.body.textContent.includes(value), value);
    assert.match(records()[0].textContent, /Needs review/);
    assert.equal(field('name').value, '');
    assert.equal(traces.at(-1).body.reviewed_public_business_record, true);
    assert.ok(!('lead_score' in traces.at(-1).body));
    await fill(values);
    await submit();
    assert.match(document.querySelector('[role=status]').textContent, /no duplicate was created/);
    assert.equal(records().length, 1);
    await fill({ ...values, observation: 'New observation that must not overwrite the existing record.' });
    await submit();
    assert.match(document.querySelector('[role=alert]').textContent, /Nothing was overwritten/);
    assert.equal(field('observation').value, 'New observation that must not overwrite the existing record.');
    assert.equal(records().length, 1);
    assert.ok(records()[0].textContent.includes(values.observation));
    await act(async () => change('source_url', 'https://workshop.example/path?token=fiction'));
    await submit();
    assert.match(document.querySelector('[role=alert]').textContent, /Public evidence page/);
    assert.equal(field('source_url').value, 'https://workshop.example/path?token=fiction');
    await act(async () => document.querySelector('button[type=button]').click());
    assert.equal(records().length, 1);
    assert.ok(records()[0].textContent.includes(values.source_url));
    const button = text => [...document.querySelectorAll('button')].find(item => item.textContent.trim() === text);
    await act(async () => button('Discard draft').click());
    await act(async () => button('Correct evidence').click());
    assert.equal(field('name').readOnly, true);
    assert.equal(field('location').readOnly, true);
    assert.equal(field('reviewed_public_business_record').checked, false);
    assert.equal(document.querySelector('button[type=submit]').disabled, true);
    const correction = 'New local observation: quote form appeared but callback time is unclear.';
    await fill({ observation: correction });
    await submit();
    assert.match(document.querySelector('[role=status]').textContent, /Correction saved/);
    assert.match(records()[0].textContent, /Revision 2/);
    assert.ok(records()[0].textContent.includes(correction));
    const update = traces.at(-1);
    assert.equal(update.method, 'PUT');
    assert.equal(update.body.expected_revision, 1);
    assert.equal(update.body.reviewed_public_business_record, true);

    // Another local tab publishes a correction after this form captured v2.
    await act(async () => button('Correct evidence').click());
    const rival = 'Another reviewed local observation from a second editor.';
    const external = bridge('PUT', update.route, {
      ...values, observation: rival, reviewed_public_business_record: true, expected_revision: 2,
    });
    assert.equal(external.status, 200);
    assert.equal(external.data.revision, 3);
    const stale = 'My stale correction should not overwrite the second editor.';
    await fill({ observation: stale });
    await submit();
    assert.match(document.querySelector('[role=alert]').textContent, /Correction conflict.*Nothing was overwritten/);
    assert.equal(field('observation').value, stale);
    assert.equal(traces.at(-1).body.expected_revision, 2);
    await act(async () => button('Refresh research').click());
    assert.match(records()[0].textContent, /Revision 3/);
    assert.ok(records()[0].textContent.includes(rival));
    assert.equal(field('observation').value, stale);
    await act(async () => button('Discard correction draft').click());
    await act(async () => button('Correct evidence').click());
    assert.match(document.querySelector('[role=status]').textContent, /revision 3/);
    assert.equal(field('observation').value, rival);
    assert.equal(field('reviewed_public_business_record').checked, false);

    // A handoff uses the actual displayed saved revision, not a correction draft,
    // and never contacts a supplied URL or any endpoint to prepare a download.
    const download = button('Download saved brief');
    assert.ok(download, 'an operator must be able to export an evidence brief');
    await act(async () => change('observation', 'Unsaved text that must never appear in the handoff.'));
    const previousCalls = traces.length;
    const oldCreate = URL.createObjectURL;
    const oldRevoke = URL.revokeObjectURL;
    const oldAnchorClick = dom.window.HTMLAnchorElement.prototype.click;
    let exported;
    let filename;
    URL.createObjectURL = blob => { exported = blob; return 'blob:fixture-download'; };
    URL.revokeObjectURL = () => {};
    dom.window.HTMLAnchorElement.prototype.click = function () { filename = this.download; };
    try {
      await act(async () => download.click());
      assert.equal(filename, 'orpaq-review-revision-3.txt');
      assert.equal(exported.type, 'text/plain;charset=utf-8');
      const brief = await exported.text();
      assert.match(brief, /Saved revision: 3/);
      assert.match(brief, /Needs review/);
      assert.match(brief, /Fixture Workshop/);
      assert.ok(brief.includes(rival));
      assert.ok(brief.includes(values.source_url));
      assert.ok(brief.includes(values.observed_on));
      assert.ok(brief.includes(values.proposed_service));
      assert.ok(brief.includes(values.benefit_hypothesis));
      assert.match(brief, /not a verified recipient/);
      assert.match(brief, /not measured/);
      assert.doesNotMatch(brief, /Unsaved text/);
      assert.equal(field('observation').value, 'Unsaved text that must never appear in the handoff.');
      assert.equal(traces.length, previousCalls);
      URL.createObjectURL = () => { throw new Error('fixture download failure'); };
      await act(async () => download.click());
      assert.match(document.querySelector('[role=alert]').textContent, /Could not start the download/);
      assert.equal(field('observation').value, 'Unsaved text that must never appear in the handoff.');
      assert.equal(traces.length, previousCalls);
    } finally {
      URL.createObjectURL = oldCreate;
      URL.revokeObjectURL = oldRevoke;
      dom.window.HTMLAnchorElement.prototype.click = oldAnchorClick;
    }

    assert.equal(bridge('GET', '/api/v1/leads').data.total, 0);
    assert.ok(traces.every(trace => trace.route === '/api/v1/research-candidates'
      || (/^\/api\/v1\/research-candidates\/[0-9a-f-]{36}$/.test(trace.route) && trace.method === 'PUT')));
  } finally {
    await act(async () => root.unmount());
    global.fetch = old.fetch;
    if (old.api === undefined) delete process.env.NEXT_PUBLIC_API_URL;
    else process.env.NEXT_PUBLIC_API_URL = old.api;
    dom.window.close();
    fs.rmSync(temp, { recursive: true, force: true });
  }
});
