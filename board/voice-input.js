/* Speaking into the message box on a phone. The browser's own speech recognition writes the words where the cursor is;
   nothing is sent until you press send, and the board itself records nothing. On a computer, and in browsers without
   speech recognition, the button stays away; the microphone on the phone's keyboard works everywhere. */
window.VoiceInput = (() => {
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const WHY = {
    'not-allowed': '麦克风没放行，去浏览器的网站设置里允许；点键盘上的麦克风说也行。',
    'service-not-allowed': '这个浏览器不让网页听写，点键盘上的麦克风说。',
    'audio-capture': '没找到能用的麦克风。',
    'no-speech': '没听清，靠近一点再说一次。',
    network: '听写要连网，等一下再试。',
  };

  function mount(input, submit) {
    const button = document.createElement('button'), label = document.createElement('span'), note = document.getElementById('room-status');
    let ear = null, base = '', tail = '', failed = '';
    button.type = 'button'; button.id = 'room-voice'; button.className = 'room-pick';
    button.append(RoomCard.icon('mic'), label); submit.before(button);
    const tell = (text, bad = false) => { note.textContent = text; note.classList.toggle('error', bad); };
    function show(on) {
      if (on) input.form.dataset.voice = 'hear'; else delete input.form.dataset.voice;      // room-compose.js keeps the box open meanwhile.
      label.textContent = on ? '在听' : '语音'; button.setAttribute('aria-pressed', String(on));
      button.setAttribute('aria-label', on ? '停下，把话写进来' : '语音输入'); button.title = on ? '再点一下就停' : '点一下开始说，再点一下停；用的是浏览器自带的听写';
    }
    function write(words) {
      input.value = (base + words + tail).slice(0, input.maxLength > 0 ? input.maxLength : undefined);
      input.selectionStart = input.selectionEnd = Math.min(input.value.length, base.length + words.length);
      input.dispatchEvent(new Event('input', {bubbles: true}));
    }
    function start() {
      failed = ''; ear = new Recognition();
      ear.lang = window.BoardI18n?.language === 'en' ? 'en-US' : 'zh-CN'; ear.interimResults = true; ear.continuous = true;
      base = input.value.slice(0, input.selectionEnd); tail = input.value.slice(input.selectionEnd);
      ear.onresult = event => write([...event.results].map(row => row[0].transcript).join(''));
      ear.onerror = event => { if (event.error !== 'aborted') failed = WHY[event.error] || '没听成，再点一次试试。'; };
      ear.onend = () => { ear = null; show(false); tell(failed, !!failed); };
      ear.start(); show(true); tell('说吧，再点一下就停');
    }
    const stop = () => ear?.stop();
    button.onmousedown = event => event.preventDefault();      // The cursor stays in the message box.
    button.onclick = () => { if (ear) stop(); else try { start(); } catch (_) { ear = null; show(false); tell('没听成，再点一次试试。', true); } };
    input.form.addEventListener('submit', stop);
    document.addEventListener('visibilitychange', () => { if (document.hidden) stop(); });
    show(false);
  }

  if (Recognition && matchMedia('(pointer:coarse)').matches) BoardIdentity.ready.then(() => AvatarMoods.ready).then(() => {
    const input = document.getElementById('room-text'), submit = document.getElementById('room-submit');
    if (input && submit && !RoomExtras.readOnly()) mount(input, submit);
  }).catch(() => {});
})();
