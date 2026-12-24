/* The characters' faces. Every portrait on the page wears its owner's current mood; the sticker book, the person
   card and the reaction picker choose from the same pictures. The list comes from moods.py. */
window.AvatarMoods = (() => {
  'use strict';
  let rows = [], actors = {}, moods = {}, planned = false;
  const broken = new Map();      // A picture that failed to load rests for a minute.
  const PORTRAITS = '.room-avatar[data-mention-id],.brand-person[data-character],[data-avatar-id]';
  const roleOf = id => actors[id] || null;
  const choices = id => rows.filter(row => row.role === roleOf(id));
  const sticker = row => row.url;

  function resolve(id, value) {
    const name = String(value || '').replace(/^expr:/, ''), own = choices(id);
    return own.find(row => row.key === value || row.name === name) || own.find(row => row.aliases.includes(name)) || null;
  }
  /* Nobody picked a mood yet: the calm picture, unless this character has a portrait of its own. */
  function current(id) {
    const own = BoardIdentity.accounts.find(row => row.id === id)?.avatar?.file || '';
    return resolve(id, moods[roleOf(id)]?.mood) || (/\.(?:png|svg)$/.test(own) ? null : resolve(id, 'calm'));
  }

  function dress(portrait) {
    const id = portrait.dataset.mentionId || portrait.dataset.character || portrait.dataset.avatarId, row = current(id);
    const worn = portrait.querySelector(':scope > .mood-avatar-face'), failed = row && broken.get(row.url);
    if (!row || (failed && Date.now() - failed < 60000)) { worn?.remove(); portrait.classList.remove('has-avatar-mood'); return; }
    if (worn?.dataset.expression === row.key) return;
    worn?.remove();
    const frame = document.createElement('span'), image = document.createElement('img');
    frame.className = 'mood-avatar-face'; frame.dataset.expression = row.key; frame.setAttribute('aria-hidden', 'true');
    image.className = 'mood-avatar-image'; image.alt = ''; image.decoding = 'async';
    image.onload = () => broken.delete(row.url);
    image.onerror = () => { broken.set(row.url, Date.now()); frame.remove(); portrait.classList.remove('has-avatar-mood'); };
    image.src = sticker(row); frame.append(image); portrait.append(frame); portrait.classList.add('has-avatar-mood');
    portrait.dataset.mood = row.key;
  }
  function decorate() { planned = false; document.querySelectorAll(PORTRAITS).forEach(dress); }
  function plan() { if (!planned) { planned = true; requestAnimationFrame(decorate); } }

  function update(value) {
    const overview = value?.overview || value || {};
    for (const [id, role] of Object.entries(actors)) {
      const record = overview[id.toLowerCase() + '_mood'];
      if (record) moods[role] = record;
    }
    plan();
  }
  async function save(row) {
    const response = await fetch('/api/mood', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({mood: row.key})});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || '请选择自己的表情。');
    moods[roleOf(BoardIdentity.me.id)] = data; plan();
  }

  const ready = (async () => {
    await BoardIdentity.ready;
    const response = await fetch('/api/expressions', {cache: 'no-store'});
    if (!response.ok) throw new Error('表情正在准备。');
    const data = await response.json();
    rows = data.items; actors = data.actors; moods = data.moods || {};
    RoomExtras.setCharacterCatalog(rows);
    new MutationObserver(plan).observe(document.body, {subtree: true, childList: true});
    window.addEventListener('overview', event => update(event.detail));
    window.addEventListener('accountschange', plan);
    decorate();
  })();
  ready.catch(() => {});
  return {ready, resolve, current, decorate, choices, save, sticker};
})();
