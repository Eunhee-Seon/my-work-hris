App.page({title: '입사·퇴사·발령·휴복직·보상 변경', unit: '건', source: 'hr_change_requests → 이력 테이블', render: async (el, {me}) => {
  const canHR = me.actions.includes('corehr.request'), canComp = me.actions.includes('comp.request');
  const types = [...(canHR ? ['HIRE', 'TERMINATE', 'TRANSFER', 'LEAVE_START', 'LEAVE_RETURN'] : []), ...(canComp ? ['COMP_CHANGE'] : [])];
  const FIELDS = {HIRE: ['requisition_id', 'display_name', 'nationality', 'hire_date', 'office', 'currency', 'annual_base', 'annual_pbb_target', 'job_title'],
    TERMINATE: ['employee_id', 'exit_date', 'exit_type', 'exit_reason'], TRANSFER: ['employee_id', 'effective_date', 'to_org_id', 'job_title'],
    LEAVE_START: ['employee_id', 'leave_type', 'start_date', 'planned_return_date', 'parent_leave_id'], LEAVE_RETURN: ['leave_id', 'actual_return_date'],
    COMP_CHANGE: ['employee_id', 'effective_date', 'annual_base', 'annual_pbb_target', 'expected_comp_id']};
  const HINT = {HIRE: 'Accepted TO만 가능. 사번은 서버가 발급. 통화 = 근무국가 통화', TERMINATE: '퇴사일 = 재직 종료 효력일(첫 비재직일). 소속·보상·리더·근무지 구간 자동 종료, 과거 기록 유지',
    TRANSFER: '이전 구간을 효력일에 종료하고 새 구간 생성. 조직 리더는 리더 교체 먼저', LEAVE_START: 'leave_type: PARENTAL / MEDICAL / PERSONAL. 시작일에 유효한 정책 버전 적용, 연장·분할은 parent_leave_id',
    LEAVE_RETURN: '실제 복직일 (첫 근무일)', COMP_CHANGE: '빈 칸 = 변경 없음. Base에는 주 12시간 고정 OT 포함'};
  el.innerHTML = `<div class="panel"><h2>변경 요청</h2><div class="sub">요청 → 다른 승인자 승인(4-eyes) → 한 트랜잭션 반영 + 감사 로그. 검증 실패 시 전체 롤백</div>
    ${types.length ? `<form class="inline" id="f"><label>유형<select name="type">${types.map(t => `<option>${t}</option>`).join('')}</select></label><span id="fields" style="display:contents"></span><button class="primary">요청</button></form>
    <div id="hint" class="note"></div>` : '<div class="muted">요청 권한 없음 (승인만 가능)</div>'}<div id="msg"></div></div>
    <div class="panel"><h2>Accepted TO (입사 처리 대상)</h2><div id="acc"></div></div>
    <div class="panel"><h2>요청 목록</h2><div id="list"></div></div>`;
  const f = document.getElementById('f');
  if (f) {
    const draw = () => { const t = f.elements.type.value; document.getElementById('fields').innerHTML = FIELDS[t].map(k => `<label>${k}<input name="${k}" ${/date/.test(k) ? 'type="date"' : ''}></label>`).join(''); document.getElementById('hint').textContent = HINT[t]; };
    f.elements.type.onchange = draw; draw();
    f.onsubmit = async e => { e.preventDefault(); const v = App.form(f); const type = v.type; delete v.type;
      try { const r = await App.api('/api/corehr/requests', {method: 'POST', body: {type, payload: v}}); document.getElementById('msg').innerHTML = `<div class="okmsg">요청 ${App.esc(r.request_id)} 등록 (승인 대기)</div>`; load(); }
      catch (x) { document.getElementById('msg').innerHTML = `<div class="err">${App.esc(x.message)}</div>`; } };
  }
  try {
    const acc = await App.api('/api/recruiting/requisitions?status=Accepted');
    document.getElementById('acc').innerHTML = App.table([{key: 'requisition_id', label: 'TO'}, {key: 'org_id', label: '조직'}, {key: 'job_title', label: '직무'}, {key: 'work_country', label: '국가'}, {key: 'expected_start_date', label: '예정 입사일'}, {key: 'accepted_candidate_id', label: '수락 후보자'}], acc);
  } catch (x) { document.getElementById('acc').innerHTML = `<div class="muted">${App.esc(x.message)}</div>`; }
  async function load() {
    const rows = await App.api('/api/corehr/requests');
    document.getElementById('list').innerHTML = App.table([{key: 'request_id', label: 'ID'}, {key: 'type', label: '유형'}, {key: 'employee_id', label: '사번'}, {key: 'payload_json', label: '내용', render: r => `<code>${App.esc(r.payload_json)}</code>`},
      {key: 'status', label: '상태', render: r => App.statusTag(r.status)}, {key: 'requested_by', label: '요청자'}, {key: 'decided_by', label: '결정자'}, {key: 'result_json', label: '결과', render: r => `<code>${App.esc(r.result_json || '')}</code>`},
      {key: 'x', label: '처리', render: r => r.status === 'PENDING' && r.requested_by !== me.user_id ? `<button data-a="1" data-id="${App.esc(r.request_id)}">승인·반영</button> <button data-a="0" data-id="${App.esc(r.request_id)}">반려</button>` : ''}], rows);
    document.querySelectorAll('#list button').forEach(b => b.onclick = async () => {
      const approve = b.dataset.a === '1'; const reason = approve ? '' : prompt('반려 사유'); if (!approve && !reason) return;
      try { await App.api(`/api/corehr/requests/${b.dataset.id}/decision`, {method: 'POST', body: {approve, reason}}); } catch (x) { alert(x.message); }
      load();
    });
  }
  load();
}});
