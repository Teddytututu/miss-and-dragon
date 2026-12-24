const test = require('node:test');
const assert = require('node:assert/strict');
const FileIndex = require('../board/index-tabs.js');
const today = '2030-03-12';

const links = [
  { title: 'Demo report', cat: '研究', path: 'demo/report.md', made: '2030-03-12' },
  { title: 'DEMO1001 first', cat: '学习', path: 'demo/first.md', made: '2030-03-11' },
  { title: 'DEMO1001 second', cat: '学习', path: 'demo/second.md', made: '2030-02-20' },
  { title: 'General file', path: 'demo/file.txt', made: '2030-03-08' },
  { title: 'Archived study', cat: '学习', path: 'demo/old.md', made: '2030-03-12', archived: true }
];
/* The same preparation the page does before it draws. */
function prepared(list) {
  const rows = FileIndex.entries(list);
  for (const row of rows) {
    row.day = FileIndex.day(row, today); row.shelf = FileIndex.shelf(row); row.name = FileIndex.clean(row.title);
    row.text = [row.title, row.shelf, ...row.kids.map(kid => kid.title)].join(' ').toLocaleLowerCase();
  }
  return rows;
}
const titles = page => page.parts.flatMap(part => part.rows.map(row => row.title));

test('shelves keep the order of the agent command and skip empty categories', () => {
  assert.deepEqual(FileIndex.shelves(prepared(links)), ['最近', '研究', '学习', '其他']);
  assert.deepEqual(FileIndex.shelves(prepared([...links, { title: 'Own', cat: '烘焙', path: 'a.md' }])), ['最近', '研究', '学习', '烘焙', '其他']);
});

test('the first page is newest first in stretches of time and leaves archived files out', () => {
  const page = FileIndex.pages(prepared(links), '最近', '', today);
  assert.deepEqual(titles(page), ['Demo report', 'DEMO1001 first', 'General file', 'DEMO1001 second']);
  assert.deepEqual(page.parts.map(part => part.label), ['今天', '昨天', '这几天', '更早']);
  assert.deepEqual(titles(FileIndex.pages(prepared(links), '学习', '', today)), ['DEMO1001 first', 'DEMO1001 second']);
});

test('search looks through every shelf and still finds archived files', () => {
  assert.deepEqual(titles(FileIndex.pages(prepared(links), '研究', 'demo1001', today)), ['DEMO1001 first', 'DEMO1001 second']);
  const old = FileIndex.pages(prepared(links), '研究', 'archived', today);
  assert.deepEqual(titles(old), ['Archived study']); assert.equal(old.parts[0].label, '收起来的旧材料');
  assert.equal(FileIndex.pages(prepared(links), '研究', 'nothing like it', today).total, 0);
});

test('a date in the title wins over the saved date, and is not repeated in the row', () => {
  const at = (title, made) => FileIndex.day({ title, made, path: 'x.md' }, today);
  assert.equal(at('Notes 2030-02-01', '2030-03-01'), '2030-02-01');
  assert.equal(at('Notes 3-05', '2030-03-11'), '2030-03-05');
  assert.equal(at('Notes 12-31', '2030-03-11'), '2030-03-11');       // a day that has not come yet is not its date
  assert.equal(at('Notes', undefined), '');
  assert.equal(FileIndex.clean('★ Notes · 2030-02-01'), 'Notes');
});

test('supporting files hang under their report, and stand alone when it is missing or put away', () => {
  const [finding, orphan] = FileIndex.entries([
    { title: 'Finding', path: 'a.html' }, { title: 'Counts table', path: 'b.csv', under: 'a.html' }, { title: 'Orphan', path: 'c.csv', under: 'missing.html' }]);
  assert.deepEqual(finding.kids.map(kid => [kid.title, kid.i]), [['Counts table', 1]]);
  assert.deepEqual([orphan.title, orphan.i, orphan.type], ['Orphan', 2, 'CSV']);
  const away = FileIndex.entries([{ title: 'Old', path: 'a.html', archived: true }, { title: 'Data', path: 'b.csv', under: 'a.html' }]);
  assert.deepEqual(away.map(row => row.title), ['Old', 'Data']);
  assert.deepEqual(FileIndex.pages(prepared([{ title: 'Finding', path: 'a.html' }, { title: 'Counts table', path: 'b.csv', under: 'a.html' }]), '最近', 'counts', today).total, 1);
});

test('a report opens in a tab, other files on the computer, and the help card follows the language', async () => {
  const opened = [], requests = [], said = [];
  global.window = { open: (...args) => opened.push(args[0]), BoardI18n: { language: 'en' } };
  global.fetch = async (url, options) => { requests.push([url, JSON.parse(options.body)]); return { ok: false, status: 403 }; };
  try {
    await FileIndex.open({ path: '/help' }); window.BoardI18n.language = 'zh-CN'; await FileIndex.open({ path: '/help' });
    await FileIndex.open({ path: 'a.html', reader_url: '/report/abc/' }); await FileIndex.open({ path: 'https://example.org/' });
    assert.deepEqual(opened, ['/help.en.html', '/help.html', '/report/abc/', 'https://example.org/']);
    await FileIndex.open({ path: 'b.csv', i: 7 }, (...words) => said.push(words));
    assert.deepEqual(requests, [['/api/open', { i: 7 }]]); assert.deepEqual(said, [['只能在电脑上打开', false]]);
  } finally { delete global.window; delete global.fetch; }
});
