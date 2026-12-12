/* 시스템 설정: decision/default settings, grade scale, comp change types, exit reasons. Policies are read-only here (changed only by migration). */
App.page({title: '시스템 설정', crumb: ['Administration', '시스템 설정'], desc: '운영 결정·기본값과 코드 체계입니다. 정책 값은 마이그레이션으로만 변경되며 화면에서 수정하지 않습니다',
  render: async el => {
    const s = await App.api('/api/settings'), E = App.esc, T = App.table;
    const top = s.exit_reasons.filter(r => !r.parent_code);
    el.innerHTML = `<div class="grid2" style="align-items:start"><div class="panel"><h2>평가 등급 체계</h2><div class="sub">높은 등급 → 낮은 등급 순 · 등급별 인상률·PBB 지급률 정책 없음 (자동 계산 안 함)</div>
        <div class="keyfacts">${s.grades.map(g => `<span class="tag">${E(g)}</span>`).join(' ')}</div></div>
      <div class="panel"><h2>연봉 변경 유형</h2><div class="sub">연봉 변경·연봉조정 시 1개 이상 선택</div>${T([{key: 'sort_order', label: '#', num: 1}, {key: 'code', label: '코드'}, {key: 'name_ko', label: '이름'}], s.comp_change_types)}</div></div>
      <div class="panel"><h2>운영 설정·결정</h2><div class="sub">출처: USER_DECISION/USER_DEFAULT = 사용자 결정·승인된 기본값, 그 외 = 시스템/명세 기본값</div>
        ${T([{key: 'key', label: '키'}, {key: 'value', label: '값'}, {key: 'description', label: '설명'}, {key: 'source', label: '출처'}], s.settings)}</div>
      <div class="panel"><div class="card-head"><h2>퇴사 사유 분류</h2><span class="grow"></span>${s.can_edit_exit_reasons ? '<button class="btn" id="addr">+ 세부 사유</button>' : ''}</div>
        ${T([{key: 'code', label: '코드'}, {key: 'name_ko', label: '이름', render: r => (r.parent_code ? '&nbsp;&nbsp;└ ' : '<b>') + E(r.name_ko) + (r.parent_code ? '' : '</b>')}, {key: 'parent_code', label: '상위'}], s.exit_reasons)}</div>`;
    const b = document.getElementById('addr');
    if (b) b.onclick = () => App.modal({title: '세부 퇴사 사유 추가', body: App.fields([{name: 'parent_code', label: '상위 분류', type: 'select', required: 1, options: top.map(r => [r.code, r.name_ko])}, {name: 'name', label: '세부 사유명', required: 1}]),
      onOk: async m => { await App.api('/api/exit-reasons', {method: 'POST', body: App.read(m.body)}); location.reload(); }});
  }});
