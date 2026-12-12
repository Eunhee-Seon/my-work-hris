App.page({title: '증명서 발급', crumb: ['증명서 발급'], desc: '재직·경력증명서 신청, 검토·발급, 발급대장 (DEMO 견본 · 법적 효력 없음)', render: async (el, {me}) => {
  const reviewer = me.actions.includes('cert.review'), issuer = me.actions.includes('cert.issue');
  el.innerHTML = `<div class="panel"><h2>신청</h2><div class="sub">재직증명서: 발급일 기준 재직자만 (휴직자 포함), 과거 기준일 불가 · 경력증명서: 퇴직자 포함, 마지막 재직일 = 퇴사 효력일 − 1일 · DEMO 견본 (법적 효력 없음)</div>
    <form class="inline" id="f">${issuer ? '<label>사번 (대리 신청)<input name="employee_id" placeholder="본인이면 비움"></label>' : ''}
    <label>유형<select name="type"><option value="EMPLOYMENT">재직증명서</option><option value="CAREER">경력증명서</option></select></label>
    <label>언어<select name="language"><option>KO</option><option>EN</option></select></label><label>용도<input name="purpose" required></label>
    <label>기간 시작 (경력)<input type="date" name="period_start"></label><label>기간 종료 (경력)<input type="date" name="period_end"></label>
    <label>겸직 표기<select name="include_concurrent"><option value="">아니오</option><option value="1">예</option></select></label>
    <label>휴직 표기<select name="show_leave_status"><option value="">아니오</option><option value="1">예</option></select></label><button class="primary">신청</button></form><div id="msg"></div></div>
    <div class="panel"><h2>신청 목록</h2><div id="req"></div></div>
    <div class="panel"><h2>발급대장</h2><div class="sub">발급 시점 내용 고정 (SHA-256). 재발급 = 새 번호 + 원본 참조, 취소 = 상태만 변경 (원본 보존)</div><div id="led"></div></div>`;
  const f = document.getElementById('f');
  f.onsubmit = async e => { e.preventDefault(); const v = App.form(f); v.include_concurrent = !!v.include_concurrent; v.show_leave_status = !!v.show_leave_status;
    try { const r = await App.api('/api/certificates/requests', {method: 'POST', body: v}); document.getElementById('msg').innerHTML = `<div class="okmsg">${App.esc(r.request_id)} 신청됨 — 담당자 검토 대기</div>`; load(); }
    catch (x) { document.getElementById('msg').innerHTML = `<div class="err">${App.esc(x.message)}</div>`; } };
  async function load() {
    const reqs = await App.api('/api/certificates/requests');
    document.getElementById('req').innerHTML = App.table([{key: 'request_id', label: 'ID'}, {key: 'employee_id', label: '사번'}, {key: 'type', label: '유형'}, {key: 'language', label: '언어'}, {key: 'purpose', label: '용도'},
      {key: 'status', label: '상태', render: r => App.statusTag(r.status)}, {key: 'requester_user_id', label: '신청자'}, {key: 'reviewer_user_id', label: '검토자'}, {key: 'decision_reason', label: '사유'},
      {key: 'x', label: '검토', render: r => reviewer && r.status === 'REQUESTED' && r.requester_user_id !== me.user_id ? `<button data-a="1" data-id="${App.esc(r.request_id)}">승인·발급</button> <button data-a="0" data-id="${App.esc(r.request_id)}">반려</button>` : ''}], reqs);
    document.querySelectorAll('#req button').forEach(b => b.onclick = async () => {
      const approve = b.dataset.a === '1'; const reason = approve ? '' : prompt('반려 사유'); if (!approve && !reason) return;
      try { await App.api(`/api/certificates/requests/${b.dataset.id}/decision`, {method: 'POST', body: {approve, reason}}); } catch (x) { alert(x.message); }
      load();
    });
    const led = await App.api('/api/certificates/issues');
    document.getElementById('led').innerHTML = App.table([{key: 'certificate_no', label: '발급번호'}, {key: 'employee_id', label: '사번'}, {key: 'type', label: '유형'}, {key: 'language', label: '언어'}, {key: 'issued_at', label: '발급시각'}, {key: 'issuer_user_id', label: '발급자'},
      {key: 'status', label: '상태', render: r => App.statusTag(r.status)}, {key: 'document_hash', label: '해시', render: r => `<span class="src">${App.esc(r.document_hash.slice(0, 16))}…</span>`}, {key: 'replaces_issue_id', label: '원본'}, {key: 'reason', label: '사유'},
      {key: 'x', label: '', render: r => r.status === 'ISSUED' ? `<a href="/api/certificates/issues/${App.esc(r.issue_id)}/pdf" target="_blank">PDF</a>${issuer ? ` <button data-r="re" data-id="${App.esc(r.issue_id)}">재발급</button> <button data-r="revoke" data-id="${App.esc(r.issue_id)}">취소</button>` : ''}` : ''}], led);
    document.querySelectorAll('#led button').forEach(b => b.onclick = async () => {
      const reason = prompt(b.dataset.r === 're' ? '재발급 사유' : '취소 사유'); if (!reason) return;
      try { await App.api(`/api/certificates/issues/${b.dataset.id}/${b.dataset.r === 're' ? 'reissue' : 'revoke'}`, {method: 'POST', body: {reason}}); } catch (x) { alert(x.message); }
      load();
    });
  }
  load();
}});
