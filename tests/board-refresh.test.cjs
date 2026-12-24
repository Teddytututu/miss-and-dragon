const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync('board/index.html', 'utf8');
const source = html.slice(html.indexOf("let lastRev = '';"), html.indexOf('const secs ='));
const flush = () => new Promise(resolve => setImmediate(resolve));

function harness() {
  const requests = [], events = [], timers = new Map();
  let serial = 0, renders = 0;
  const h = { document: { hidden: false }, status: { hidden: true, textContent: '' },
    next: async () => ({ ok: true, status: 200, json: async () => ({ revision: 'one', overview: {}, tasks: [], discussion: { items: [] } }) }) };
  const context = {
    document: h.document, BoardIdentity: { channel: 'main' }, AbortController,
    setTimeout(fn) { const id = ++serial; timers.set(id, fn); return id; }, clearTimeout(id) { timers.delete(id); },
    fetch(url, options) { requests.push({ url, options }); return h.next(options); },
    console: { warn() {} }, window: { dispatchEvent(event) { events.push(event); } },
    CustomEvent: class { constructor(type, data) { this.type = type; this.detail = data.detail; } },
    taskNames() { return {}; }, BOARD: {}, DiscussionRoom: { update() {} }, $: () => h.status,
    renderTodo() { renders++; }, renderPlan() {}, renderProgress() {}, renderTree() {}, renderTasks() {}, renderFiles() {},
    renderPatrols() {}, renderPermissionHolds() {}
  };
  vm.runInNewContext(source + '\nthis.refresh = load; this.revision = () => lastRev;', context);
  return Object.assign(h, { context, requests, events, timers, refresh: context.refresh, renders: () => renders });
}

test('unchanged poll uses since and keeps the last successful rendered data', async () => {
  const h = harness(); await h.refresh();
  h.next = async () => ({ status: 204, json() { throw Error('204 must have no JSON body'); } });
  await h.refresh();
  assert.equal(h.requests[1].url, '/api/board?since=one');
  assert.equal(h.renders(), 1);
  assert.equal(h.context.revision(), 'one');
  assert.equal(h.timers.size, 0);
});

test('hidden page does zero polling and a visible page resumes', async () => {
  const h = harness(); h.document.hidden = true; await h.refresh();
  assert.equal(h.requests.length, 0);
  h.document.hidden = false; await h.refresh(); assert.equal(h.requests.length, 1);
});

test('overlapping refreshes keep one active request and coalesce follow-up', async () => {
  const h = harness(); let finish;
  h.next = () => new Promise(resolve => { finish = resolve; });
  const first = h.refresh(); await h.refresh(); await h.refresh();
  assert.equal(h.requests.length, 1);
  h.next = async () => ({ status: 204 });
  finish({ status: 200, ok: true, json: async () => ({ revision: 'one', overview: {} }) });
  await first; await flush();
  assert.equal(h.requests.length, 2);
  assert.equal(h.renders(), 1);
});

test('HTTP failure preserves good data and the next refresh can recover', async () => {
  const h = harness(); await h.refresh();
  h.next = async () => ({ status: 503, ok: false }); await h.refresh();
  assert.equal(h.renders(), 1); assert.equal(h.context.revision(), 'one');
  assert.equal(h.status.hidden, false); assert.match(h.status.textContent, /正在重试/);
  h.next = async () => ({ status: 200, ok: true, json: async () => ({ revision: 'two', overview: { todo: [{ what: 'New' }] } }) });
  await h.refresh(); assert.equal(h.renders(), 2); assert.equal(h.context.revision(), 'two');
  assert.equal(h.status.hidden, true);
});

test('stalled fetch aborts and releases the request slot', async () => {
  const h = harness();
  h.next = options => new Promise((resolve, reject) => options.signal.addEventListener('abort', () => reject(Error('Timeout'))));
  const pending = h.refresh(); assert.equal(h.timers.size, 1);
  [...h.timers.values()][0](); await pending;
  assert.equal(h.timers.size, 0);
  h.next = async () => ({ status: 204 }); await h.refresh(); assert.equal(h.requests.length, 2);
});

test('a panel is drawn again only when what it shows has changed', async () => {
  const h = harness(); await h.refresh();
  h.next = async () => ({ status: 200, ok: true, json: async () => ({ revision: 'two', overview: { progress_lines: [{ title: 'New line' }] } }) });
  await h.refresh(); assert.equal(h.context.revision(), 'two'); assert.equal(h.renders(), 1);
});

test('sending a message never fetches the whole board', () => {
  const discussion = fs.readFileSync('board/discussion.js', 'utf8');
  assert.doesNotMatch(discussion, /\/api\/board|boardrefresh/);
  assert.match(html, /addEventListener\('boardrefresh'/);
});
