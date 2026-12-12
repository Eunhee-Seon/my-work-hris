App.page({title: '감사 로그', crumb: ['데이터 및 시스템 관리', '감사 로그'], desc: '추가만 가능(수정·삭제 불가)한 변경·조회 기록', render: async (el) => {
  el.innerHTML = `<div class="panel"><form class="filters" id="f"><label>엔터티<input name="entity" placeholder="예: compensation_history"></label><button class="primary">조회</button></form><div id="res"></div></div>`;
  const f = document.getElementById('f');
  async function load() {
    const rows = await App.api('/api/audit?' + new URLSearchParams(App.form(f)));
    document.getElementById('res').innerHTML = App.table([{key: 'audit_id', label: '#', num: 1}, {key: 'recorded_at', label: '시각'}, {key: 'actor_user_id', label: '행위자'}, {key: 'action', label: '행위'}, {key: 'entity', label: '엔터티'}, {key: 'entity_id', label: 'ID'},
      {key: 'before_json', label: '변경 전', render: r => `<code>${App.esc((r.before_json || '').slice(0, 160))}</code>`}, {key: 'after_json', label: '변경 후', render: r => `<code>${App.esc((r.after_json || '').slice(0, 160))}</code>`},
      {key: 'correlation_id', label: '상관 ID', render: r => `<span class="src">${App.esc(r.correlation_id)}</span>`}], rows);
  }
  f.onsubmit = e => { e.preventDefault(); load(); };
  load();
}});
