/* The message box on a phone: one line (plus, box, microphone, send) that opens up while you type, keep a draft or
   speak, and folds back while you read older messages. Its looks are in room-paper.css. The brainstorm button works
   everywhere. */
(() => {
  const at = id => document.getElementById(id), phone = matchMedia('(max-width:600px)');
  const form = at('room-form'), input = at('room-text'), log = at('room-threads'), plus = at('room-plus'), more = at('room-tools');
  let up = false, stuck = true, last = 0, touched = 0;      // Reading upwards; resting on the newest message; last position; last touch of the list.
  plus.append(RoomCard.icon('plus'));

  /* Brainstorm: while it is on, everybody at the table answers a message that names nobody. The board keeps the switch,
     so a phone and the computer agree; the button shows only where assistants may be started. */
  const storm = Object.assign(document.createElement('button'), {type: 'button', id: 'room-storm', className: 'room-pick', hidden: true}), lit = Object.assign(document.createElement('button'), {type: 'button', id: 'room-storming', hidden: true});
  const usual = input.placeholder, words = document.createElement('span');
  words.textContent = '头脑风暴'; storm.append(RoomCard.icon('idea'), words); more.append(storm); form.append(lit);
  lit.textContent = '头脑风暴开着'; lit.title = '点一下关掉'; lit.setAttribute('aria-label', '头脑风暴开着，点一下关掉');
  const usually = () => '没点名的只归 '+BoardIdentity.name(LiveRoom.state.lead);
  function brew() {
    const on = LiveRoom.access.allowed && LiveRoom.state.storm === true;
    storm.hidden = !LiveRoom.access.allowed || LiveRoom.ROLES.length < 2; storm.setAttribute('aria-pressed', String(on)); storm.title = on ? '关掉以后'+usually() : '打开以后没点名的一句，每位各答一条';
    lit.hidden = !on; input.placeholder = on ? '说一句，每位都来答…' : usual;
  }
  async function flip() {
    const note = at('room-status'), on = !LiveRoom.state.storm;
    try { await LiveRoom.post('', 'storm', {on}); note.classList.remove('error'); note.textContent = on ? '头脑风暴开了，没点名的一句每位各答一条' : '头脑风暴关了，'+usually(); }
    catch (error) { note.classList.add('error'); note.textContent = error.message || '没切换成，再点一次。'; }
  }
  storm.onclick = flip; lit.onclick = flip;
  window.addEventListener('livechange', brew); brew();

  const below = () => log.scrollHeight - log.scrollTop - log.clientHeight;
  const shown = id => { const node = at(id); return !!node && !node.hidden; };
  function menu(on) { form.classList.toggle('more', on); plus.setAttribute('aria-expanded', String(on)); }
  function fit() {
    if (!phone.matches) { form.classList.remove('open', 'up'); menu(false); return; }
    const busy = !!form.dataset.voice, open = busy || !up && (document.activeElement === input || !!input.value || shown('room-attach') || shown('room-reply-context'));
    const none = !more.querySelector('.room-pick:not([hidden])'); if (plus.hidden !== none) plus.hidden = none;      // Written only when it changes, or the observer below would call itself.
    form.classList.toggle('up', up && !busy);
    if (open !== form.classList.contains('open')) { form.classList.toggle('open', open); DiscussionRoom.resizeInput(); }
  }
  const down = () => { if (up) { up = false; fit(); } };

  plus.onclick = () => menu(!form.classList.contains('more'));
  more.addEventListener('click', () => menu(false));
  form.addEventListener('mousedown', event => { if (phone.matches && event.target.closest('button') && document.activeElement === input) event.preventDefault(); });      // The keyboard stays, so the button does not move away.
  input.addEventListener('pointerdown', down);
  input.addEventListener('focus', () => { up = false; fit(); });
  input.addEventListener('input', () => { up = false; fit(); if (stuck) requestAnimationFrame(() => { log.scrollTop = log.scrollHeight; }); });
  input.addEventListener('blur', () => setTimeout(fit, 150));
  form.addEventListener('submit', () => { menu(false); setTimeout(fit, 0); });
  for (const name of ['touchstart', 'touchmove', 'wheel']) log.addEventListener(name, () => { touched = Date.now(); }, {passive: true});
  log.addEventListener('scroll', () => {
    const now = log.scrollTop, gap = below();
    stuck = gap < 72;
    if (now < last - 3 && gap > 160 && Date.now() - touched < 2500 && !up) { up = true; menu(false); fit(); }
    else if (gap < 30) down();
    last = now;
  }, {passive: true});
  new ResizeObserver(() => { if (stuck) log.scrollTop = log.scrollHeight; }).observe(log);      // The newest message stays in view when the box grows.
  new MutationObserver(fit).observe(form, {subtree: true, childList: true, attributes: true, attributeFilter: ['hidden', 'data-voice']});
  phone.addEventListener('change', fit);
  fit();
})();
