(() => {
  'use strict';
  const dialog = el('dict'), word = el('word'), reading = el('reading'), test = el('testLine');
  const list = el('wordList'), filter = el('filterWords'), player = el('wordAudio');
  let entries = [], revision = '', original = null, previewUrl, busy = false;

  function feedback(s = '', bad = false) {
    el('dictMsg').textContent = s;
    el('dictMsg').classList.toggle('bad', bad);
  }
  function clearAudio() {
    player.pause();
    player.hidden = true;
    player.removeAttribute('src');
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = null;
  }
  function edit(entry) {
    clearAudio();
    original = entry?.word ?? null;
    word.value = original || '';
    reading.value = entry?.reading || '';
    test.value = '';
    el('putWord').textContent = original ? '変更を保存' : '辞書に追加';
    el('cancelWord').hidden = !original;
    feedback();
    if (entry) { reading.focus(); dialog.scrollTop = 0; }
  }
  function render() {
    el('dictCount').textContent = '登録単語　' + entries.length + '件';
    filter.hidden = entries.length < 5 && !filter.value;
    const q = filter.value.trim().normalize('NFKC').toLowerCase();
    list.replaceChildren();
    for (const item of entries) {
      if (!item.word.toLowerCase().includes(q) && !item.reading.includes(q)) continue;
      const row = document.createElement('div'), label = document.createElement('div');
      row.className = 'wordRow';
      label.textContent = item.word;
      const kana = document.createElement('small');
      kana.textContent = item.reading;
      label.append(kana);
      row.append(label);
      for (const action of ['編集','削除']) {
        const b = document.createElement('button');
        b.type = 'button';
        b.textContent = action;
        if (action === '削除') b.className = 'del';
        b.onclick = () => {
          if (busy) return;
          if (action === '編集') edit(item);
          else if (confirm('共有辞書から「' + item.word + '」を削除しますか？'))
            run('DELETE', {original: item.word, revision});
        };
        row.append(b);
      }
      list.append(row);
    }
    if (!list.childElementCount) {
      const empty = document.createElement('p');
      empty.className = 'empty';
      empty.textContent = entries.length ? '一致する単語がありません。' : 'ユーザー辞書は空です。標準の読み推定を使います。';
      list.append(empty);
    }
  }
  async function run(action, payload) {
    if (busy) return;
    const token = key.value.trim();
    if (!token || !/^[\x21-\x7e]+$/.test(token)) {
      if (dialog.open) dialog.close();
      displayKey(true); key.focus(); message('辞書を開くにはAPIキーを入力してください。'); return;
    }
    const route = action === 'POST' ? '/dictionary/preview' : action === 'TSV' ? '/dictionary.tsv' : '/dictionary';
    busy = true;
    feedback('処理中…');
    const ctrl = new AbortController(), timeout = setTimeout(() => ctrl.abort(), 65000);
    const controls = dialog.querySelectorAll('input,button:not(#dictClose)');
    controls.forEach(c => c.disabled = true);
    try {
      const r = await fetch(route, {method: action === 'TSV' ? 'GET' : action, redirect:'error',
        headers:{Authorization:'Bearer ' + token,'Content-Type':'application/json'},
        body:payload ? JSON.stringify(payload) : undefined, signal:ctrl.signal});
      if (r.status === 401) {
        if (dialog.open) dialog.close();
        forget(); message(errors[401]); return;
      }
      if (!r.ok) {
        const reason = await r.json().catch(()=>({}));
        feedback(reason.error || errors[r.status] || '操作に失敗しました。', true); return;
      }
      if (!dialog.open) return;
      if (action === 'POST') {
        clearAudio();
        const wav = await r.blob();
        if (!dialog.open) return;
        previewUrl = URL.createObjectURL(wav);
        player.src = previewUrl; player.hidden = false;
        feedback('試聴中の設定はまだ保存されていません。');
        try { await player.play(); } catch { feedback('再生ボタンで試聴できます。'); }
      } else if (action === 'TSV') {
        const a = document.createElement('a');
        a.href=URL.createObjectURL(await r.blob()); a.download='words.tsv'; a.click();
        setTimeout(()=>URL.revokeObjectURL(a.href),10000);
        feedback();
      } else {
        const data = await r.json();
        entries = data.entries; revision = data.revision; filter.value = '';
        if (action === 'GET' && key.value.trim() === token) {
          try { sessionStorage.setItem('chibi-tiny.key', token); } catch {}
          displayKey(false); el('keyStatus').textContent = 'キー設定済み';
        }
        if (action !== 'GET' || !revision) edit(null);
        render();
        feedback(action === 'PUT' ? '保存しました。次の合成から反映されます。' :
                 action === 'DELETE' ? '削除しました。' : '');
      }
    } catch { feedback('通信できませんでした。辞書を再読み込みしてください。', true); }
    finally {
      clearTimeout(timeout);
      busy = false;
      controls.forEach(c => c.disabled = false);
      el('putWord').disabled = !revision;
      el('tryWord').disabled = !revision;
    }
  }
  el('openDict').onclick = () => {
    if (busy) return;
    message(); audio.pause(); edit(null); entries = []; revision = ''; filter.value = '';
    list.replaceChildren(); el('dictCount').textContent = '登録単語';
    if (key.value.trim()) dialog.showModal();
    run('GET');
  };
  dialog.onclose = () => { clearAudio(); list.replaceChildren(); };
  el('dictClose').onclick = () => dialog.close();
  el('cancelWord').onclick = () => edit(null);
  el('reloadDict').onclick = () => { edit(null); run('GET'); };
  el('downloadDict').onclick = () => run('TSV');
  filter.oninput = render;
  for (const input of [word,reading,test]) input.oninput = () => { clearAudio(); feedback(); };
  el('mark').onclick = () => {
    const i=reading.selectionStart, s=reading.value, strip = x=>x.replace(/['’‘＇]/g,'');
    const left=strip(s.slice(0,i));
    reading.value=left+"'" + strip(s.slice(i));
    reading.focus(); reading.setSelectionRange(left.length+1,left.length+1);
    clearAudio(); feedback();
  };
  const item=()=>({original,word:word.value.trim(),reading:reading.value.trim()});
  el('putWord').onclick = () => run('PUT',{...item(),revision});
  el('tryWord').onclick = () => {
    const entry = item(), phrase = test.value.trim() || entry.word+'を見てください。';
    if (entry.word && !phrase.normalize('NFKC').includes(entry.word.normalize('NFKC'))) {
      feedback('試聴文に登録する表記を含めてください。', true); return;
    }
    run('POST',{entry,text:phrase,speed:+speed.value,exclamation_strength:+strength.value,laugh:mode()});
  };
  // Keep the exact same bytes and dictionary revision between preview and commit.
  const importer = el('importDialog'), picker = el('tsvFile'), replace = el('replaceReadings');
  const apply = el('applyImport'), summary = el('importPreview'), status = el('importStatus');
  let bytes, plan, transferring = false;
  function resetImport() {
    bytes = plan = null;
    summary.hidden = true;
    status.textContent = '';
    status.classList.remove('bad');
    replace.checked = false;
    apply.disabled = true;
    apply.textContent = '一括登録';
    el('importRows').replaceChildren();
  }
  function updatePlan() {
    const count = plan.additions.length + (replace.checked ? plan.changes.length : 0);
    apply.disabled = !count;
    apply.textContent = count ? count + '件を登録' : '変更なし';
    el('importNote').textContent = '登録後は合計' + plan.total + '件です。ファイルにない単語は残ります。';
  }
  function preview(data) {
    plan = data;
    el('addCount').textContent = data.additions.length + '件';
    el('diffCount').textContent = data.changes.length + '件';
    el('sameCount').textContent = data.identical + '件';
    status.textContent = data.duplicates ? 'ファイル内の同じ表記・読みの重複を' + data.duplicates + '件まとめました。' : '';
    el('replaceLabel').hidden = !data.changes.length;
    for (const item of [...data.changes, ...data.additions]) {
      const row = document.createElement('div');
      const title = document.createElement('strong'), diff = document.createElement('span');
      title.textContent = item.word;
      diff.textContent = (item.previous ? item.previous + ' → ' : '＋ ') + item.reading;
      row.append(title, diff);
      el('importRows').append(row);
    }
    updatePlan();
    summary.hidden = false;
  }
  async function transfer(commit) {
    if (transferring || (commit && (!plan || !bytes || apply.disabled))) return;
    if (!commit) resetImport();
    const file = picker.files[0];
    if (!file) return;
    el('fileName').textContent = file.name;
    status.textContent = commit ? '登録中…' : '読み込み中…';
    transferring = picker.disabled = apply.disabled = replace.disabled = el('cancelImport').disabled = true;
    const ctrl = new AbortController(), timer = setTimeout(() => ctrl.abort(), 30000);
    let saved;
    try {
      if (file.size > 2097152) throw new Error('ファイルの上限は2 MiBです。');
      if (!commit) bytes = await file.arrayBuffer();
      const headers = {Authorization:'Bearer ' + key.value.trim(), 'Content-Type':'text/tab-separated-values'};
      if (commit) headers['If-Match'] = '"' + plan.revision + '"';
      const url = '/dictionary/import' + (commit ? '?apply=1&overwrite=' + Number(replace.checked) : '');
      const r = await fetch(url, {method:'POST', headers, body:bytes, redirect:'error', signal:ctrl.signal});
      if (r.status === 401) {
        importer.close(); dialog.close(); forget(); message(errors[401]); return;
      }
      const data = await r.json();
      if (!r.ok) throw new Error(data.error || 'ファイルを確認してください。');
      if (commit) saved = data;
      else preview(data);
    } catch (e) {
      resetImport();
      status.classList.add('bad');
      status.textContent = e.name === 'Error' ? e.message : '通信に失敗しました。辞書の状態を再確認してください。';
    } finally {
      clearTimeout(timer);
      transferring = picker.disabled = replace.disabled = el('cancelImport').disabled = false;
      // Clear the input after errors so the same file can be reselected.
      if (!plan) picker.value = '';
    }
    if (saved) {
      importer.close();
      edit(null);
      await run('GET');
      if (revision === saved.revision) {
        feedback('追加 ' + saved.additions.length + '件、更新 ' + saved.updated + '件。合計' + saved.total + '件です。');
        el('dictMsg').scrollIntoView({block:'nearest'});
      }
    }
  }
  el('importDict').onclick = () => {
    if (busy) return;
    clearAudio(); resetImport(); picker.value = '';
    el('fileName').textContent = '未選択';
    importer.showModal();
  };
  importer.oncancel = e => { if (transferring) e.preventDefault(); };
  importer.onclose = () => { picker.value = ''; resetImport(); };
  picker.onchange = () => transfer(false);
  replace.onchange = updatePlan;
  apply.onclick = () => transfer(true);
  el('cancelImport').onclick = () => importer.close();
})();
