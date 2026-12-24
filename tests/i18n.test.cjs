const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { translate } = require('../board/i18n.js');

const board = name => fs.readFileSync(path.join(__dirname, '../board', name), 'utf8');
const chinese = /[\u4e00-\u9fff]/;

test('interface words are translated as whole phrases', () => {
  for (const [zh, en] of [
    ['需要你做的', 'For you'], ['你的安排', 'Your schedule'], ['进行中', 'Doing'], ['头脑风暴', 'Brainstorm'], [' 发送 ', ' Send ']
  ]) assert.equal(translate(zh, 'en'), en);
});

test('captions keep the names, numbers and titles inside them', () => {
  for (const [zh, en] of [
    ['3 位成员', '3 members'], ['1 位成员', '1 member'], ['今天 · 10-31', 'Today · 10-31'], ['研究，下午好呀', 'Good afternoon, 研究'],
    ['12/60 · 约 23:00', '12/60 · about 23:00'], ['12/60 · 约 明天 00:24', '12/60 · about tomorrow 00:24'],
    ['查看详情：打印门铃外壳', 'Details: 打印门铃外壳'], ['要你点头：运行命令', 'Needs your yes: Run a command'],
    ['在运行命令 · 2 分 5 秒', 'running a command · 2 min 5 s'],
    ['这一轮没写完：还没登录。在终端里运行 codex login 登录一次就好；不用它的话，在设置里关掉（已换 Gemini 接）',
      'This turn did not finish: not signed in. Run codex login once in a terminal. If you do not use it, take it off this board in the settings (Gemini took over)'], ['回复 大肥鱼：', 'Reply to 大肥鱼:'], ['没找到“猫叫”', 'Nothing found for “猫叫”']
  ]) assert.equal(translate(zh, 'en'), en);
});

test('Chinese pages and the project’s own words stay as they are', () => {
  assert.equal(translate('需要你做的', 'zh-CN'), '需要你做的');
  for (const words of ['Example study 42', '我的研究笔记', '需要你做的事已经写在报告里']) assert.equal(translate(words, 'en'), words);
});

test('every word written into the page has an English version', () => {
  for (const name of ['index.html', 'login.html']) {
    const page = board(name).replace(/<script\b[\s\S]*?<\/script>|<style\b[\s\S]*?<\/style>|<!--[\s\S]*?-->|<title>[\s\S]*?<\/title>/g, '');
    if (name === 'login.html') { assert.match(page, chinese); assert.match(board(name), /Sign in|Password/); continue; }     // it carries both languages itself
    const words = [...page.matchAll(/>([^<>]+)</g)].map(m => m[1]).concat([...page.matchAll(/\s(?:title|placeholder|aria-label|data-tape)="([^"]+)"/g)].map(m => m[1]));
    const left = [...new Set(words.map(w => w.trim()).filter(w => chinese.test(w) && chinese.test(translate(w, 'en'))))];
    assert.deepEqual(left, ['粉色手账'].filter(w => left.includes(w)), name);
  }
});

test('a browser that lists any Chinese starts in Chinese, every other one in English, and a choice wins', () => {
  const start = (languages, { search = '', saved = null } = {}) => {
    const window = { location: { href: 'http://127.0.0.1:8780/' + search }, navigator: { languages }, localStorage: { getItem: () => saved, setItem() {} },
      document: { readyState: 'loading', documentElement: {}, addEventListener() {} } };
    vm.runInNewContext(board('i18n.js'), { window, URL });
    assert.equal(window.document.documentElement.lang, window.BoardI18n.language);
    return window.BoardI18n.language;
  };
  assert.equal(start(['zh-HK', 'en']), 'zh-CN');
  assert.equal(start(['fr-FR', 'zh-TW']), 'zh-CN');
  assert.equal(start(['de-DE', 'en']), 'en');
  assert.equal(start(['en'], { saved: 'zh-CN' }), 'zh-CN');
  assert.equal(start(['zh-CN'], { search: '?lang=en', saved: 'zh-CN' }), 'en');
  assert.equal(start(['en'], { saved: 'xx' }), 'en');
});
