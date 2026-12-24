/* The sticker book: the “表情” button next to the message box opens it. Pick on the left page, look at it large on the
   right, then send it or wear it as today's mood. Only your own pictures can be your mood. */
RoomExtras.openStickerPicker = (() => {
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
  const button = (cls, text, run) => { const b = el('button', cls, text); b.type = 'button'; b.onclick = run; return b; };
  let book = null, opener = null;

  return trigger => {
    const me = BoardIdentity.me.id;
    if (!AvatarMoods.choices(me).length || RoomExtras.readOnly()) return;
    if (!book) {
      book = el('dialog', 'sticker-book'); book.setAttribute('aria-label', '贴纸册');
      book.addEventListener('close', () => opener?.isConnected && opener.focus({preventScroll:true}));
      book.addEventListener('click', event => { if (event.target === book) { const b = book.getBoundingClientRect(); if (event.clientX < b.left || event.clientX > b.right || event.clientY < b.top || event.clientY > b.bottom) book.close(); } });
      document.body.append(book);
    }
    opener = trigger;
    const people = [me, ...LiveRoom.ROLES].filter(id => AvatarMoods.choices(id).length);
    const tabs = el('div', 'sticker-tabs'), page = el('div', 'sticker-page'), big = el('div', 'sticker-chosen'), act = el('div', 'sticker-do'), said = el('p', 'sticker-said'), label = el('p', 'sticker-name');
    tabs.setAttribute('role', 'group'); tabs.setAttribute('aria-label', '谁的贴纸'); said.setAttribute('role', 'status');
    let who = me, chosen = null, busy = false;
    const picture = row => { const img = el('img'); img.alt = ''; img.src = AvatarMoods.sticker(row); return img; };
    const run = async (work, doing) => {
      if (busy) return;
      busy = true; act.querySelectorAll('button').forEach(b => { b.disabled = true; }); said.textContent = doing;
      try { await work(); book.close(); }
      catch (error) { busy = false; said.textContent = error.message; act.querySelectorAll('button').forEach(b => { b.disabled = false; }); }
    };
    const send = row => run(() => DiscussionRoom.sendSticker(row.key.slice(5)), '正在贴…');      // expr:claude-happy
    function choose(row) {
      if (busy) return;
      chosen = row; said.textContent = '';
      big.replaceChildren(picture(row)); label.textContent = row.label;
      for (const b of page.children) b.setAttribute('aria-pressed', String(b.dataset.key === row.key));
      act.replaceChildren(button('cloth is-main', '贴出去', () => send(row)), ...(who === me ? [button('cloth', '设为心情', () => run(() => AvatarMoods.save(row), '正在换…'))] : []));
      act.firstChild.prepend(RoomCard.icon('plane')); act.children[1]?.prepend(RoomCard.icon('heart'));
    }
    function turn(id) {
      if (busy) return;
      who = id;
      const rows = AvatarMoods.choices(id);
      for (const b of tabs.children) b.setAttribute('aria-pressed', String(b.dataset.who === id));
      page.replaceChildren(...rows.map((row, i) => {
        const b = button('', '', () => chosen === row ? send(row) : choose(row));
        b.dataset.key = row.key; b.title = row.label; b.setAttribute('aria-label', row.label); b.style.setProperty('--i', i); b.append(picture(row));
        return b;
      }));
      choose(rows.find(row => row.key === AvatarMoods.current(id)?.key) || rows[0]);
    }
    for (const id of people) { const b = button('', BoardIdentity.name(id), () => turn(id)); b.dataset.who = id; tabs.append(b); }
    book.replaceChildren(el('h2', 'sticker-word', '贴纸册'), tabs, page, big, label, act, said, button('cloth sticker-close', '关闭', () => book.close()));
    turn(me); book.showModal();
  };
})();

/* The button in the row of tools under the message box. */
BoardIdentity.ready.then(() => AvatarMoods.ready).then(() => {
  const button = document.createElement('button');
  button.id = 'room-stickers'; button.type = 'button'; button.className = 'room-pick'; button.append(RoomCard.icon('face'), '表情');
  button.onclick = () => RoomExtras.openStickerPicker(button); button.hidden = RoomExtras.readOnly();
  document.getElementById('room-tools')?.append(button);
}).catch(() => {});
