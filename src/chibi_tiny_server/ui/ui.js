'use strict';
const el = id => document.getElementById(id);
const key = el('key'), text = el('text'), speed = el('speed'), strength = el('strength');
const go = el('go'), audio = el('audio');
const language = el('language');
const examples = {ja: [
  text.value,
  'ふふ、それ、私のセリフですよ？えっへへ、ちょっと照れちゃいますね。',
  'おはようございます！現在時刻は7時30分です。今日は10時からミーティングがあります。'
], en: [
  'Good morning, Master. Did you sleep well?', '',
  'Your next meeting starts at ten. Would you like a reminder?'
], zh: [
  '主人，早上好！昨天晚上睡得好吗？', '',
  '上午十点有个会议，需要我提前提醒你吗？'
]};
const drafts = {};
const hints = {
  auto: '「ふふ」「うっふふ」「あはは」など、句読点で区切られた笑い声を補正します。タグがあれば、その部分だけを補正します。',
  tagged: '例　<laugh>うふふ。</laugh>秘密ですよ。　タグで囲んだ部分だけを補正します。',
  off: 'タグを取り除き、モデルが予測した長さで読み上げます。'
};
const mode = () => document.querySelector('input[name=laugh]:checked').value;
let objectUrl;
function displayKey(show) {
  el('keyRow').hidden = !show;
  el('keyToggle').setAttribute('aria-expanded', String(show));
}
function message(s = '') {
  el('error').textContent = s;
  el('error').hidden = !s;
}
function refresh() {
  const length = [...text.value].length;
  el('count').textContent = length + ' / 400';
  el('count').classList.toggle('over', length > 400);
  el('rate').value = (+speed.value).toFixed(2) + '×';
  el('power').value = (+strength.value).toFixed(2);
  el('hint').textContent = hints[mode()];
}
function forget() {
  try { sessionStorage.removeItem('chibi-tiny.key'); } catch {}
  key.value = '';
  el('keyStatus').textContent = 'APIキー';
  displayKey(true);
  key.focus();
}
try { key.value = sessionStorage.getItem('chibi-tiny.key') || ''; } catch {}
if (key.value) { displayKey(false); el('keyStatus').textContent = 'キー設定済み'; }
el('keyToggle').onclick = () => { displayKey(el('keyRow').hidden); if (!el('keyRow').hidden) key.focus(); };
el('forget').onclick = forget;
el('clear').onclick = () => { text.value = ''; text.focus(); refresh(); };
const setDefaults = () => {
  speed.value = speed.defaultValue; strength.value = strength.defaultValue;
  document.querySelector('input[name=laugh][value=' + document.body.dataset.mode + ']').checked = true;
};
setDefaults();
function changeLanguage() {
  drafts[text.lang] = text.value;
  text.lang = language.value;
  text.value = drafts[text.lang] ?? examples[text.lang][0];
  const japanese = text.lang === 'ja';
  el('openDict').hidden = el('strengthControl').hidden = !japanese;
  for (const q of ['.modes', '#laughTitle', '#hint', '[data-example="1"]']) {
    document.querySelector(q).hidden = !japanese || document.body.dataset.laugh === '0';
  }
  refresh();
  message();
}
language.onchange = changeLanguage;
changeLanguage();
el('reset').onclick = () => {
  setDefaults();
  refresh();
};
for (const button of document.querySelectorAll('[data-example]')) {
  button.onclick = () => {
    text.value = examples[language.value][+button.dataset.example];
    if (button.dataset.example === '1' && mode() === 'tagged')
      text.value = '<laugh>ふふ、</laugh>それ、私のセリフですよ？<laugh>えっへへ、</laugh>ちょっと照れちゃいますね。';
    refresh();
  };
}
document.addEventListener('input', () => { refresh(); message(); });
document.addEventListener('keydown', e => {
  if (!el('dict').open && !e.isComposing && e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); go.click(); }
});
const errors = {
  400: '文章と設定を確認してください。', 401: 'APIキーを確認してください。',
  422: '選択した言語で読み上げられる文章を入力してください。', 429: '混雑中です。少し待って再度お試しください。',
  504: '時間がかかっています。文章を短くしてみてください。'
};
go.onclick = async () => {
  const token = key.value.trim();
  if (!token || !/^[\x21-\x7e]+$/.test(token)) {
    displayKey(true); key.focus(); return message('APIキーを入力してください。');
  }
  if (!text.value.trim() || [...text.value].length > 400) {
    text.focus(); return message('1〜400文字で入力してください。');
  }
  const payload = {text: text.value, language: language.value, speed: +speed.value};
  if (language.value === 'ja') Object.assign(payload, {exclamation_strength: +strength.value, laugh: mode()});
  go.disabled = true; go.querySelector('span').textContent = '合成中…'; message();
  audio.pause();
  const abort = new AbortController(), timer = setTimeout(() => abort.abort(), 65000);
  try {
    const r = await fetch('/synthesize', {method: 'POST', headers: {
      'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'
    }, body: JSON.stringify(payload), signal: abort.signal, redirect: 'error'});
    if (!r.ok) {
      if (r.status === 401 && key.value.trim() === token) forget();
      return message(errors[r.status] || '合成に失敗しました。再度お試しください。');
    }
    const wav = await r.blob();
    if (key.value.trim() === token) {
      try { sessionStorage.setItem('chibi-tiny.key', token); } catch {}
      displayKey(false); el('keyStatus').textContent = 'キー設定済み';
    }
    if (objectUrl) URL.revokeObjectURL(objectUrl);
    objectUrl = URL.createObjectURL(wav);
    audio.src = el('save').href = objectUrl;
    el('save').download = document.querySelector('h1').textContent + '-' + Date.now() + '.wav';
    el('player').hidden = false;
    const time = (r.headers.get('Server-Timing') || '').match(/synth;dur=([\d.]+)/);
    el('stats').textContent = '音声 ' + Number(r.headers.get('X-Audio-Seconds')).toFixed(2) +
      ' 秒' + (time ? '　合成 ' + Math.round(+time[1]) + ' ms' : '');
    el('player').scrollIntoView({block:'nearest'});
    try { await audio.play(); } catch { message('再生ボタンを押してお聴きください。'); }
  } catch {
    message('サーバーに接続できませんでした。接続先とサーバーの状態を確認してください。');
  } finally {
    clearTimeout(timer); go.disabled = false; go.querySelector('span').textContent = '合成して再生';
  }
};
