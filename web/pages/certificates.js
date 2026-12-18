/* 증명서 발급: 신청(국문 KO / 영문 EN) → 검토·발급 → 발급대장(내용 고정 해시, 재발급·취소 이력). DEMO 견본, 법적 효력 없음 */
App.page({title: '증명서 발급', crumb: ['증명서 발급'], desc: '재직·경력증명서 신청, 검토·발급, 발급대장 (국문·영문, DEMO 견본 · 법적 효력 없음)', render: async (el, {me}) => {
  const E = App.esc, reviewer = me.actions.includes('cert.review'), issuer = me.actions.includes('cert.issue');
  const TYPE = {EMPLOYMENT: '재직증명서', CAREER: '경력증명서'}, LANG = {KO: '국문', EN: '영문'};
  const who = (id, n) => n ? `${E(n)} <span class="muted">${E(id)}</span>` : E(id || '');
  el.innerHTML = `<div class="panel"><h2>신청</h2>
      <form id="f"><div class="form cert-form">${App.fields([
        ...(issuer ? [{name: 'employee_id', label: '대상 직원 (대리 신청)', type: 'employee', hint: '본인 신청이면 비워 두세요'}] : []),
        {name: 'type', label: '유형', type: 'select', required: true, blank: false, options: Object.entries(TYPE)},
        {name: 'language', label: '언어', type: 'select', required: true, blank: false, options: Object.entries(LANG)},
        {name: 'purpose', label: '용도', required: true, placeholder: '예: 금융기관 제출'},
        {name: 'period_start', label: '경력 기간 시작', type: 'date'}, {name: 'period_end', label: '경력 기간 종료', type: 'date'},
        {name: 'include_concurrent', label: '겸직 표기', type: 'select', blank: false, options: [['', '표기 안 함'], ['1', '표기']]},
        {name: 'show_leave_status', label: '휴직 표기', type: 'select', blank: false, options: [['', '표기 안 함'], ['1', '표기']]}])}</div>
      <div class="cert-foot"><div class="hint" id="rule"></div><button class="primary">신청</button></div></form><div id="msg"></div></div>
    <div class="panel"><div class="sect"><h3>신청 목록</h3></div><div id="req"></div></div>
    <div class="panel"><div class="sect"><h3>발급대장</h3><span class="hint">발급 시점 내용 고정 (SHA-256) · 재발급 = 새 번호 + 원본 참조 · 취소 = 상태만 변경 (원본 보존)</span></div><div id="led"></div></div>`;
  const f = document.getElementById('f'), rule = document.getElementById('rule'), fe = f.elements;
  App.attachPickers(f);
  const RULE = {EMPLOYMENT: '재직증명서: 발급일 기준 재직자만 (휴직자 포함), 과거 기준일 불가', CAREER: '경력증명서: 퇴직자 포함, 마지막 재직일 = 퇴사 효력일 − 1일. 기간을 비우면 전체 재직 기간'};
  const sync = () => { const t = fe.type.value, car = t === 'CAREER';
    ['period_start', 'period_end'].forEach(n => { const box = fe[n].closest('.field'); box.style.display = car ? '' : 'none'; if (!car) fe[n].value = ''; });
    rule.textContent = RULE[t] + ' · DEMO 견본 (법적 효력 없음)'; };
  fe.type.onchange = sync; sync();
  f.onsubmit = async e => { e.preventDefault(); const v = App.read(f); v.include_concurrent = !!v.include_concurrent; v.show_leave_status = !!v.show_leave_status;
    if (!v.employee_id) delete v.employee_id;
    try { const r = await App.api('/api/certificates/requests', {method: 'POST', body: v}); document.getElementById('msg').innerHTML = `<div class="okmsg">${E(r.request_id)} 신청됨 — 담당자 검토 대기</div>`; fe.purpose.value = ''; load(); }
    catch (x) { document.getElementById('msg').innerHTML = `<div class="err">${E(x.message)}</div>`; } };
  const reason = (title, ok, run) => App.modal({title, okLabel: ok, body: `<div class="form">${App.fields([{name: 'reason', label: '사유', type: 'textarea', required: true, full: true}])}</div>`,
    onOk: async m => { await run(App.read(m.body).reason); App.toast(`${ok} 처리했습니다`); load(); }});
  async function load() {
    const reqs = await App.api('/api/certificates/requests');
    document.getElementById('req').innerHTML = App.table([{key: 'requested_at', label: '신청일', render: r => E((r.requested_at || '').slice(0, 10))}, {key: 'display_name', label: '대상자', render: r => who(r.employee_id, r.display_name)},
      {key: 'type', label: '유형', render: r => E(TYPE[r.type] || r.type)}, {key: 'language', label: '언어', render: r => E(LANG[r.language] || r.language)}, {key: 'purpose', label: '용도'},
      {key: 'status', label: '상태', render: r => App.statusTag(r.status)}, {key: 'requester_name', label: '신청자', render: r => E(r.requester_name || r.requester_user_id)},
      {key: 'reviewer_name', label: '검토자', render: r => E(r.reviewer_name || r.reviewer_user_id || '')}, {key: 'decision_reason', label: '사유'},
      {key: 'x', label: '', render: r => reviewer && r.status === 'REQUESTED' && r.requester_user_id !== me.user_id ? `<span class="nw"><button class="sm primary" data-a="1" data-id="${E(r.request_id)}">승인·발급</button> <button class="sm" data-a="0" data-id="${E(r.request_id)}">반려</button></span>` : ''}], reqs, {empty: '신청 내역 없음'});
    document.querySelectorAll('#req button').forEach(b => b.onclick = async () => {
      const url = `/api/certificates/requests/${encodeURIComponent(b.dataset.id)}/decision`;
      if (b.dataset.a === '0') return reason('증명서 신청 반려', '반려', r => App.api(url, {method: 'POST', body: {approve: false, reason: r}}));
      try { await App.api(url, {method: 'POST', body: {approve: true}}); App.toast('발급했습니다'); } catch (x) { App.toast(x.message, true); }
      load();
    });
    const led = await App.api('/api/certificates/issues');
    document.getElementById('led').innerHTML = App.table([{key: 'certificate_no', label: '발급번호', render: r => `<span class="nw">${E(r.certificate_no)}</span>`}, {key: 'display_name', label: '대상자', render: r => who(r.employee_id, r.display_name)},
      {key: 'type', label: '유형', render: r => E(TYPE[r.type] || r.type)}, {key: 'language', label: '언어', render: r => E(LANG[r.language] || r.language)},
      {key: 'issued_at', label: '발급시각', render: r => E((r.issued_at || '').slice(0, 16).replace('T', ' '))}, {key: 'issuer_name', label: '발급자', render: r => E(r.issuer_name || r.issuer_user_id)},
      {key: 'status', label: '상태', render: r => App.statusTag(r.status)}, {key: 'document_hash', label: '해시', render: r => `<span class="src" title="${E(r.document_hash)}">${E(r.document_hash.slice(0, 12))}…</span>`},
      {key: 'replaces_no', label: '원본', render: r => E(r.replaces_no || '')}, {key: 'reason', label: '사유'},
      {key: 'x', label: '', render: r => r.status === 'ISSUED' ? `<span class="nw"><a class="btn sm" href="/api/certificates/issues/${E(r.issue_id)}/pdf" target="_blank">PDF</a>${issuer ? ` <button class="sm" data-r="reissue" data-id="${E(r.issue_id)}">재발급</button> <button class="sm" data-r="revoke" data-id="${E(r.issue_id)}">취소</button>` : ''}</span>` : ''}], led, {empty: '발급 내역 없음'});
    document.querySelectorAll('#led button').forEach(b => b.onclick = () => reason(b.dataset.r === 'reissue' ? '증명서 재발급' : '증명서 취소', b.dataset.r === 'reissue' ? '재발급' : '취소',
      r => App.api(`/api/certificates/issues/${encodeURIComponent(b.dataset.id)}/${b.dataset.r}`, {method: 'POST', body: {reason: r}})));
  }
  load();
}});
