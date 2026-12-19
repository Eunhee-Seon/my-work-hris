/* 증명서 발급: 신청(국문 KO / 영문 EN) → 검토·발급 → 발급대장(내용 고정 해시, 재발급·취소 이력). DEMO 견본, 법적 효력 없음 */
App.page({title: '증명서 발급', crumb: ['증명서 발급'], desc: '재직·경력증명서 신청, 검토·발급, 발급대장 (국문·영문, DEMO 견본 · 법적 효력 없음)', render: async (el, {me}) => {
  const E = App.esc, reviewer = me.actions.includes('cert.review'), issuer = me.actions.includes('cert.issue');
  const TYPE = {EMPLOYMENT: '재직증명서', CAREER: '경력증명서'}, LANG = {KO: '국문', EN: '영문'};
  const who = (id, n) => n ? `${E(n)} <span class="muted">${E(id)}</span>` : E(id || '');
  const today = new Date().toISOString().slice(0, 10);
  const D = App.ds;
  // 4열 × 2행 입력 그리드: 1행 대상·종류·언어·용도 / 2행 경력 기간(시작·종료)·겸직 표기·휴직 표기. 안내 문구는 그리드 아래, 신청 버튼은 오른쪽.
  const cell = (label, inner, req = false, cls = '') => `<div class="field ${cls}"><span class="flabel">${E(label)}${req ? ' <span class="req">*</span>' : ''}</span>${inner}</div>`;
  const tog = (name, text) => `<label class="cert-tog"><input type="checkbox" name="${name}"> ${E(text)}</label>`;
  el.innerHTML = `<div id="kpi"></div>
    <div class="panel"><div class="sect"><h3>증명서 신청</h3><span class="hint">담당자 검토 후 발급 · DEMO 견본 (법적 효력 없음)</span></div>
      <form id="f" class="cert-f">
        <div class="ds-fgrid cert-grid" style="--cols:4">
          ${issuer ? App.fields([{name: 'employee_id', label: '대상 직원 (대리 신청)', type: 'employee'}]) : cell('신청인', `<input value="${E(me.display_name)} (본인)" disabled aria-label="신청인">`)}
          ${cell('증명서 종류', D.seg('ctype', [['EMPLOYMENT', '재직증명서'], ['CAREER', '경력증명서']], 'EMPLOYMENT'), true)}
          ${cell('언어', D.seg('lang', [['KO', '국문'], ['EN', '영문 English']], 'KO'), true)}
          ${App.fields([{name: 'purpose', label: '용도', required: true, placeholder: '예: 금융기관 제출'}])}
          ${App.fields([{name: 'period_start', label: '경력 기간 시작', type: 'date'}, {name: 'period_end', label: '경력 기간 종료', type: 'date'}])}
          ${cell('겸직 이력', tog('include_concurrent', '겸직 이력도 표기'), false, 'cert-car')}
          ${cell('휴직 표기', tog('show_leave_status', "휴직 중이면 '휴직 중' 표기"), false, 'cert-emp')}
        </div>
        <div class="ds-callout" role="note"><ul class="ds-hints"><li><b>재직증명서</b> · 발급일 현재 재직 사실 (휴직자 포함), 과거 기준일 불가</li><li><b>경력증명서</b> · 재직 기간·소속·직무 이력 (퇴직자 포함), 마지막 재직일 = 퇴사 효력일 − 1일</li>
          <li><b>경력 기간</b> · 경력증명서에서만 입력 · 비우면 전체 재직 기간</li>${issuer ? '<li><b>대상 직원</b> · 본인 신청이면 비워 두세요</li>' : ''}</ul></div>
        <div class="ds-actbar"><span class="left" id="rule"></span><span id="msg"></span><button type="button" id="pvbtn">PDF 미리보기</button><button class="primary">신청하기</button></div>
      </form></div>
    <div class="cert-wrap">
      <div><div class="panel"><div class="sect"><h3>신청 목록</h3></div><div id="req"></div></div>
        <div class="panel"><div class="sect"><h3>발급대장</h3><span class="hint">발급 시점 내용 고정 (SHA-256) · 재발급 = 새 번호 + 원본 참조 · 취소 = 상태만 변경 (원본 보존)</span></div><div id="led"></div></div></div>
      <div class="panel cert-prev-panel"><div class="sect"><h3>미리보기</h3><span class="hint" id="prevhint">[PDF 미리보기]를 누르면 실제 기록으로 채워집니다 · 저장되지 않음</span></div><div id="prev"></div></div>
    </div>`;
  const f = document.getElementById('f'), rule = document.getElementById('rule'), fe = f.elements;
  App.attachPickers(f);
  const RULE = {EMPLOYMENT: '재직증명서: 발급일 기준 재직자만 (휴직자 포함), 과거 기준일 불가', CAREER: '경력증명서: 퇴직자 포함, 마지막 재직일 = 퇴사 효력일 − 1일'};
  const val = n => (f.querySelector(`input[name=${n}]:checked`) || {}).value;
  const sealSvg = (ko = true) => `<svg class="seal" viewBox="0 0 100 100" aria-label="가상 회사 견본 도장"><defs><path id="sr" d="M50,50 m-33,0 a33,33 0 1,1 66,0 a33,33 0 1,1 -66,0"/></defs>
      <circle cx="50" cy="50" r="46" fill="none" stroke="currentColor" stroke-width="4"/><circle cx="50" cy="50" r="26" fill="none" stroke="currentColor" stroke-width="1.6"/>
      <text font-size="12.5" fill="currentColor" letter-spacing="2"><textPath href="#sr">넥소라컴퓨팅주식회사 ★</textPath></text>
      <text x="50" y="48" font-size="10" text-anchor="middle" fill="currentColor">대표이사</text><text x="50" y="65" font-size="16" text-anchor="middle" fill="currentColor">인</text></svg>`;
  let real = null;   // server preview (same data as an issue, nothing stored); cleared whenever the form changes
  function preview() {
    const t = val('ctype'), en = val('lang') === 'EN', car = t === 'CAREER';
    const L = en ? {EMPLOYMENT: 'Certificate of Employment', CAREER: 'Certificate of Career', name: 'Name', org: 'Department', job: 'Job title', hire: 'Date of hire', purpose: 'Purpose', period: 'Employment',
        body: car ? "This is to certify that the above person's career with the company is as stated above." : 'This is to certify that the above person is employed by the company as of the issue date.',
        co: 'NEXORA Computing (fictional company)', rep: 'Chief Executive Officer'}
      : {EMPLOYMENT: '재 직 증 명 서', CAREER: '경 력 증 명 서', name: '성명', org: '소속', job: '직무', hire: '입사일', purpose: '용도', period: '재직기간',
        body: car ? '위 사람의 당사 경력이 위와 같음을 증명합니다.' : '위 사람은 발급일 현재 당사에 재직 중임을 증명합니다.', co: '넥소라 컴퓨팅 (가상 회사)', rep: '대표이사 (인)'};
    const who = (f.querySelector('.picker input[type=text]') || {}).value || (en ? '(applicant)' : '(신청인)');
    const em = real && real.employment, cr = real && real.career, segs = cr ? cr.segments : [];
    const rows = [[L.name, real ? real.employee.name : who], [L.org, em ? em.org_name : segs.length ? segs[segs.length - 1].org_name : '…'], [L.job, em ? em.job_title : segs.length ? segs[segs.length - 1].job_title : '…'],
      car ? [L.period, cr ? (cr.period_start || cr.employment_spells[0].hire_date) + ' ~ ' + (cr.period_end || (en ? 'present' : '현재')) : (fe.period_start.value || '…') + ' ~ ' + (fe.period_end.value || '…')] : [L.hire, em ? em.hire_date : '…'],
      [L.purpose, fe.purpose.value || '…']];
    document.getElementById('prev').innerHTML = `<div class="paper"><div class="paper-top"><span>NEXORA Computing · ${en ? 'fictional company' : '가상 회사'}</span><span>No. NXC-${today.slice(0, 4)}-······</span></div>
      <div class="paper-title">${E(L[t])}</div><table class="paper-kv">${rows.map(r => `<tr><th>${E(r[0])}</th><td>${E(r[1])}</td></tr>`).join('')}</table>
      <p class="paper-body">${E(L.body)}</p><p class="paper-date">${en ? today : today.replaceAll('-', '. ') + '.'}</p>
      <div class="paper-sign"><b>${E(L.co)}</b><span>${E(L.rep)}</span>${sealSvg()}</div><div class="paper-wm">DEMO / 견본</div>
      <div class="paper-foot">SYNTHETIC DEMO — 가상 데이터 견본 · 법적 효력 없음 · 직인은 가상 회사 견본 도장</div></div>`;
  }
  const sync = () => { const car = val('ctype') === 'CAREER';   // 경력 항목은 경력증명서일 때만, 휴직 표기는 재직증명서일 때만 활성화 (숨기지 않음)
    [fe.period_start, fe.period_end, fe.include_concurrent].forEach(i => { i.disabled = !car; });
    fe.show_leave_status.disabled = car;
    if (!car) { fe.period_start.value = ''; fe.period_end.value = ''; fe.include_concurrent.checked = false; } else fe.show_leave_status.checked = false;
    rule.textContent = RULE[val('ctype')]; preview(); };
  const stale = () => { real = null; document.getElementById('prevhint').textContent = '[PDF 미리보기]를 누르면 실제 기록으로 채워집니다 · 저장되지 않음'; };
  f.addEventListener('change', () => { stale(); sync(); }); f.addEventListener('input', () => { stale(); preview(); }); sync();
  const bodyOf = () => { const v = App.read(f);
    const body = {type: val('ctype'), language: val('lang'), purpose: v.purpose, period_start: v.period_start || null, period_end: v.period_end || null,
      include_concurrent: !!v.include_concurrent, show_leave_status: !!v.show_leave_status};
    if (v.employee_id) body.employee_id = v.employee_id;
    return body; };
  let pdfUrl = null;
  document.getElementById('pvbtn').onclick = async () => {   // read-only: allowed on the showcase too (nothing is stored)
    const msg = document.getElementById('msg'), body = bodyOf(); msg.innerHTML = '';
    try {
      real = await App.api('/api/certificates/preview', {method: 'POST', body}); preview();
      document.getElementById('prevhint').textContent = '실제 기록으로 채운 미리보기 · 발급번호 없음 · 저장되지 않음';
      const r = await fetch('/api/certificates/preview/pdf', {method: 'POST', credentials: 'same-origin', headers: {'X-Requested-With': 'nexora', 'Content-Type': 'application/json'}, body: JSON.stringify(body)});
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
      if (pdfUrl) URL.revokeObjectURL(pdfUrl);
      pdfUrl = URL.createObjectURL(await r.blob());
      App.modal({title: '증명서 PDF 미리보기', wide: true, cancelLabel: '닫기', footNote: '미리보기 · 발급된 증명서가 아님 (저장·번호 부여 없음)',
        body: `<iframe src="${pdfUrl}" title="증명서 PDF 미리보기" style="width:100%;height:70vh;border:1px solid var(--ds-border, #E4E7EC);border-radius:8px"></iframe>`});
    } catch (x) { msg.innerHTML = `<div class="err">${E(x.message)}</div>`; }
  };
  f.onsubmit = async e => { e.preventDefault(); const body = bodyOf();
    try { const r = await App.api('/api/certificates/requests', {method: 'POST', body}); document.getElementById('msg').innerHTML = `<div class="okmsg">${E(r.request_id)} 신청됨 — 담당자 검토 대기</div>`; fe.purpose.value = ''; preview(); load(); }
    catch (x) { document.getElementById('msg').innerHTML = `<div class="err">${E(x.message)}</div>`; } };
  const reason = (title, ok, run) => App.modal({title, okLabel: ok, body: `<div class="form">${App.fields([{name: 'reason', label: '사유', type: 'textarea', required: true, full: true}])}</div>`,
    onOk: async m => { await run(App.read(m.body).reason); App.toast(`${ok} 처리했습니다`); load(); }});
  async function load() {
    const reqs = await App.api('/api/certificates/requests');
    const led0 = await App.api('/api/certificates/issues');
    document.getElementById('kpi').innerHTML = D.stats([{label: '신청 전체', value: reqs.length}, {label: '검토 대기', value: reqs.filter(r => r.status === 'REQUESTED').length},
      {label: '발급 완료', value: led0.filter(r => r.status === 'ISSUED').length}, {label: '재발급·취소', value: led0.filter(r => r.replaces_no || r.status !== 'ISSUED').length}]);
    document.getElementById('req').innerHTML = App.table([{key: 'requested_at', label: '신청일', render: r => E((r.requested_at || '').slice(0, 10))}, {key: 'display_name', label: '대상자', render: r => who(r.employee_id, r.display_name)},
      {key: 'type', label: '유형', render: r => E(TYPE[r.type] || r.type)}, {key: 'language', label: '언어', render: r => E(LANG[r.language] || r.language)}, {key: 'purpose', label: '용도'},
      {key: 'status', label: '상태', render: r => App.statusTag(r.status)}, {key: 'x', label: '', render: r => reviewer && r.status === 'REQUESTED' && r.requester_user_id !== me.user_id ? `<span class="nw"><button class="sm primary" data-a="1" data-id="${E(r.request_id)}">승인·발급</button> <button class="sm" data-a="0" data-id="${E(r.request_id)}">반려</button></span>` : ''}, {key: 'requester_name', label: '신청자', render: r => E(r.requester_name || r.requester_user_id)},
      {key: 'reviewer_name', label: '검토자', render: r => E(r.reviewer_name || r.reviewer_user_id || '')}, {key: 'decision_reason', label: '사유'}], reqs, {empty: '신청 내역 없음'});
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
      {key: 'status', label: '상태', render: r => App.statusTag(r.status)}, {key: 'x', label: '', render: r => r.status === 'ISSUED' ? `<span class="nw"><a class="btn sm" href="/api/certificates/issues/${E(r.issue_id)}/pdf" target="_blank">PDF</a>${issuer ? ` <button class="sm" data-r="reissue" data-id="${E(r.issue_id)}">재발급</button> <button class="sm" data-r="revoke" data-id="${E(r.issue_id)}">취소</button>` : ''}</span>` : ''}, {key: 'document_hash', label: '해시', render: r => `<span class="src" title="${E(r.document_hash)}">${E(r.document_hash.slice(0, 12))}…</span>`},
      {key: 'replaces_no', label: '원본', render: r => E(r.replaces_no || '')}, {key: 'reason', label: '사유'}], led, {empty: '발급 내역 없음'});
    document.querySelectorAll('#led button').forEach(b => b.onclick = () => reason(b.dataset.r === 'reissue' ? '증명서 재발급' : '증명서 취소', b.dataset.r === 'reissue' ? '재발급' : '취소',
      r => App.api(`/api/certificates/issues/${encodeURIComponent(b.dataset.id)}/${b.dataset.r}`, {method: 'POST', body: {reason: r}})));
  }
  load();
}});
