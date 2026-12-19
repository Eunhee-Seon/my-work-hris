App.page({title: '감사 로그', crumb: ['데이터 및 시스템 관리', '감사 로그'], desc: '추가만 가능(수정·삭제 불가)한 변경·조회 기록', render: async (el) => {
  el.innerHTML = `<form class="ds-filterbar" role="search" id="f"><label class="grow">엔터티<input name="entity" placeholder="예: compensation_history"></label><button class="primary">조회</button></form><div class="panel"><div id="res"></div></div>`;
  const f = document.getElementById('f');
  const parse = j => { try { return j ? JSON.parse(j) : null; } catch (e) { return null; } };
  const val = v => v === null || v === undefined || v === '' ? '—' : typeof v === 'object' ? JSON.stringify(v) : String(v);
  // #2: changed fields only (before → after); creation/view records show their first fields; the raw JSON stays one click away
  const summ = r => { const b = parse(r.before_json), a = parse(r.after_json), E = App.esc;
    if (!b && !a) return '<span class="blank">—</span>';
    const keys = b && a ? Object.keys({...b, ...a}).filter(k => JSON.stringify(b[k]) !== JSON.stringify(a[k])) : Object.keys(a || b);
    const items = keys.slice(0, 4).map(k => b && a ? `<b>${E(k)}</b> ${E(val(b[k]).slice(0, 40))} → ${E(val(a[k]).slice(0, 40))}` : `<b>${E(k)}</b> ${E(val((a || b)[k]).slice(0, 60))}`);
    return `<span class="au-sum">${items.join('<br>') || '<span class="muted">값 변화 없음</span>'}${keys.length > 4 ? `<br><span class="muted">외 ${keys.length - 4}개 항목</span>` : ''}</span>`; };
  let rows = [];
  async function load() {
    rows = await App.api('/api/audit?' + new URLSearchParams(App.form(f)));
    document.getElementById('res').innerHTML = App.table([{key: 'audit_id', label: '#', num: 1}, {key: 'recorded_at', label: '시각', render: r => `<span class="nw">${App.esc(String(r.recorded_at || '').replace('T', ' ').slice(0, 19))}</span>`}, {key: 'actor_user_id', label: '행위자'}, {key: 'action', label: '행위'}, {key: 'entity', label: '엔터티'}, {key: 'entity_id', label: 'ID'},
      {key: 'after_json', label: '변경 내용', render: r => `${summ(r)}${r.before_json || r.after_json ? ` <button type="button" class="sm ghost" data-raw="${r.audit_id}">원본 보기</button>` : ''}`},
      {key: 'correlation_id', label: '상관 ID', render: r => `<span class="src">${App.esc(r.correlation_id)}</span>`}], rows);
    document.querySelectorAll('[data-raw]').forEach(b => b.onclick = () => { const r = rows.find(x => String(x.audit_id) === b.dataset.raw), pre = j => `<pre class="au-raw">${App.esc(JSON.stringify(parse(j), null, 2) || '—')}</pre>`;
      App.modal({title: `감사 기록 #${r.audit_id} 원본`, wide: true, cancelLabel: '닫기', body: `<div class="grid2"><div><h3>변경 전</h3>${pre(r.before_json)}</div><div><h3>변경 후</h3>${pre(r.after_json)}</div></div>`}); });
  }
  f.onsubmit = e => { e.preventDefault(); load(); };
  load();
}});
