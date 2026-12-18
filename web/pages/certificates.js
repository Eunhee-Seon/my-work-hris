/* 증명서 발급: 신청(국문 KO / 영문 EN) → 검토·발급 → 발급대장(내용 고정 해시, 재발급·취소 이력). DEMO 견본, 법적 효력 없음 */
App.page({title: '증명서 발급', crumb: ['증명서 발급'], desc: '재직·경력증명서 신청, 검토·발급, 발급대장 (국문·영문, DEMO 견본 · 법적 효력 없음)', render: async (el, {me}) => {
  const E = App.esc, reviewer = me.actions.includes('cert.review'), issuer = me.actions.includes('cert.issue');
  const TYPE = {EMPLOYMENT: '재직증명서', CAREER: '경력증명서'}, LANG = {KO: '국문', EN: '영문'};
  const who = (id, n) => n ? `${E(n)} <span class="muted">${E(id)}</span>` : E(id || '');
  const today = new Date().toISOString().slice(0, 10);
  el.innerHTML = `<div class="kpirow cert-kpi" id="kpi"></div>
    <div class="cert-wrap">
      <div class="panel"><div class="sect"><h3>증명서 신청</h3><span class="hint">담당자 검토 후 발급 · DEMO 견본 (법적 효력 없음)</span></div>
        <form id="f" class="cert-f">
          ${issuer ? `<div class="form">${App.fields([{name: 'employee_id', label: '대상 직원 (대리 신청)', type: 'employee', hint: '본인 신청이면 비워 두세요', full: true}])}</div>` : ''}
          <div class="field"><span class="flabel">증명서 종류 <span class="req">*</span></span><div class="choices">
            <label class="choice"><input type="radio" name="ctype" value="EMPLOYMENT" checked><span><b>재직증명서</b><small>발급일 현재 재직 사실 (휴직자 포함)</small></span></label>
            <label class="choice"><input type="radio" name="ctype" value="CAREER"><span><b>경력증명서</b><small>재직 기간·소속·직무 이력 (퇴직자 포함)</small></span></label></div></div>
          <div class="field"><span class="flabel">언어 <span class="req">*</span></span><div class="seg">
            <label><input type="radio" name="lang" value="KO" checked><span>국문</span></label><label><input type="radio" name="lang" value="EN"><span>영문 English</span></label></div></div>
          <div class="form">${App.fields([{name: 'purpose', label: '용도', required: true, placeholder: '예: 금융기관 제출', full: true}])}</div>
          <div class="cert-career"><div class="form">${App.fields([{name: 'period_start', label: '경력 기간 시작', type: 'date', hint: '비우면 전체 재직 기간'}, {name: 'period_end', label: '경력 기간 종료', type: 'date'}])}</div>
            <label class="ctog"><input type="checkbox" name="include_concurrent"> 겸직 이력도 표기</label></div>
          <label class="ctog cert-emp"><input type="checkbox" name="show_leave_status"> 휴직 중이면 '휴직 중' 표기</label>
          <div class="cert-foot"><div class="hint" id="rule"></div><button class="primary">신청하기</button></div><div id="msg"></div>
        </form></div>
      <div class="panel cert-prev-panel"><div class="sect"><h3>미리보기</h3><span class="hint">발급 시 실제 기록으로 채워집니다</span></div><div id="prev"></div></div>
    </div>
    <div class="panel"><div class="sect"><h3>신청 목록</h3></div><div id="req"></div></div>
    <div class="panel"><div class="sect"><h3>발급대장</h3><span class="hint">발급 시점 내용 고정 (SHA-256) · 재발급 = 새 번호 + 원본 참조 · 취소 = 상태만 변경 (원본 보존)</span></div><div id="led"></div></div>`;
  const f = document.getElementById('f'), rule = document.getElementById('rule'), fe = f.elements;
  App.attachPickers(f);
  const RULE = {EMPLOYMENT: '재직증명서: 발급일 기준 재직자만 (휴직자 포함), 과거 기준일 불가', CAREER: '경력증명서: 퇴직자 포함, 마지막 재직일 = 퇴사 효력일 − 1일'};
  const val = n => (f.querySelector(`input[name=${n}]:checked`) || {}).value;
  const sealSvg = (ko = true) => `<svg class="seal" viewBox="0 0 100 100" aria-label="가상 회사 견본 도장"><defs><path id="sr" d="M50,50 m-33,0 a33,33 0 1,1 66,0 a33,33 0 1,1 -66,0"/></defs>
      <circle cx="50" cy="50" r="46" fill="none" stroke="currentColor" stroke-width="4"/><circle cx="50" cy="50" r="26" fill="none" stroke="currentColor" stroke-width="1.6"/>
      <text font-size="12.5" fill="currentColor" letter-spacing="2"><textPath href="#sr">넥소라컴퓨팅주식회사 ★</textPath></text>
      <text x="50" y="48" font-size="10" text-anchor="middle" fill="currentColor">대표이사</text><text x="50" y="65" font-size="16" text-anchor="middle" fill="currentColor">인</text></svg>`;
  function preview() {
    const t = val('ctype'), en = val('lang') === 'EN', car = t === 'CAREER';
    const L = en ? {EMPLOYMENT: 'Certificate of Employment', CAREER: 'Certificate of Career', name: 'Name', org: 'Department', job: 'Job title', hire: 'Date of hire', purpose: 'Purpose', period: 'Employment',
        body: car ? "This is to certify that the above person's career with the company is as stated above." : 'This is to certify that the above person is employed by the company as of the issue date.',
        co: 'NEXORA Computing (fictional company)', rep: 'Chief Executive Officer'}
      : {EMPLOYMENT: '재 직 증 명 서', CAREER: '경 력 증 명 서', name: '성명', org: '소속', job: '직무', hire: '입사일', purpose: '용도', period: '재직기간',
        body: car ? '위 사람의 당사 경력이 위와 같음을 증명합니다.' : '위 사람은 발급일 현재 당사에 재직 중임을 증명합니다.', co: '넥소라 컴퓨팅 (가상 회사)', rep: '대표이사 (인)'};
    const who = (f.querySelector('.picker input[type=text]') || {}).value || (en ? '(applicant)' : '(신청인)');
    const rows = [[L.name, who], [L.org, '…'], [L.job, '…'], car ? [L.period, (fe.period_start.value || '…') + ' ~ ' + (fe.period_end.value || '…')] : [L.hire, '…'], [L.purpose, fe.purpose.value || '…']];
    document.getElementById('prev').innerHTML = `<div class="paper"><div class="paper-top"><span>NEXORA Computing · ${en ? 'fictional company' : '가상 회사'}</span><span>No. NXC-${today.slice(0, 4)}-······</span></div>
      <div class="paper-title">${E(L[t])}</div><table class="paper-kv">${rows.map(r => `<tr><th>${E(r[0])}</th><td>${E(r[1])}</td></tr>`).join('')}</table>
      <p class="paper-body">${E(L.body)}</p><p class="paper-date">${en ? today : today.replaceAll('-', '. ') + '.'}</p>
      <div class="paper-sign"><b>${E(L.co)}</b><span>${E(L.rep)}</span>${sealSvg()}</div><div class="paper-wm">DEMO / 견본</div>
      <div class="paper-foot">SYNTHETIC DEMO — 가상 데이터 견본 · 법적 효력 없음 · 직인은 가상 회사 견본 도장</div></div>`;
  }
  const sync = () => { const car = val('ctype') === 'CAREER';
    f.querySelector('.cert-career').style.display = car ? '' : 'none'; f.querySelector('.cert-emp').style.display = car ? 'none' : '';
    if (!car) { fe.period_start.value = ''; fe.period_end.value = ''; }
    rule.textContent = RULE[val('ctype')]; preview(); };
  f.addEventListener('change', sync); f.addEventListener('input', preview); sync();
  f.onsubmit = async e => { e.preventDefault(); const v = App.read(f);
    const body = {type: val('ctype'), language: val('lang'), purpose: v.purpose, period_start: v.period_start || null, period_end: v.period_end || null,
      include_concurrent: !!v.include_concurrent, show_leave_status: !!v.show_leave_status};
    if (v.employee_id) body.employee_id = v.employee_id;
    try { const r = await App.api('/api/certificates/requests', {method: 'POST', body}); document.getElementById('msg').innerHTML = `<div class="okmsg">${E(r.request_id)} 신청됨 — 담당자 검토 대기</div>`; fe.purpose.value = ''; preview(); load(); }
    catch (x) { document.getElementById('msg').innerHTML = `<div class="err">${E(x.message)}</div>`; } };
  const reason = (title, ok, run) => App.modal({title, okLabel: ok, body: `<div class="form">${App.fields([{name: 'reason', label: '사유', type: 'textarea', required: true, full: true}])}</div>`,
    onOk: async m => { await run(App.read(m.body).reason); App.toast(`${ok} 처리했습니다`); load(); }});
  async function load() {
    const reqs = await App.api('/api/certificates/requests');
    const led0 = await App.api('/api/certificates/issues');
    document.getElementById('kpi').innerHTML = `<div>신청 전체<b>${reqs.length}</b></div><div>검토 대기<b>${reqs.filter(r => r.status === 'REQUESTED').length}</b></div>
      <div>발급 완료<b>${led0.filter(r => r.status === 'ISSUED').length}</b></div><div>재발급·취소<b>${led0.filter(r => r.replaces_no || r.status !== 'ISSUED').length}</b></div>`;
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
