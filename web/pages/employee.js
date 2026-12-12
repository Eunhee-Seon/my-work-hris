App.page({title: 'Employee 360', unit: '건 / 원통화', source: '이력 테이블 (원본 ID 표시)', render: async (el, {asOf}) => {
  const id = App.qs.get('id');
  const d = await App.api(`/api/employees/${encodeURIComponent(id)}?as_of=${encodeURIComponent(asOf)}`);
  const b = d.basic, T = App.table, src = k => r => `<span class="src">${App.esc(r[k])}</span>`;
  const pos = b.positions.length ? b.positions.map(p => `${App.esc(p.role)} (${App.esc(p.org_id)})`).join(', ') : '<span class="blank">공란</span>';
  const rl = b.reporting_line;
  const rlt = rl.status === 'KNOWN' ? `<a href="employee.html?id=${App.esc(rl.manager_id)}&as_of=${App.esc(asOf)}">${App.esc(rl.manager_name)}</a> <span class="src">${App.esc(rl.via_org_id)} · ${App.esc(rl.source_id)}</span>`
    : rl.status === 'UNKNOWN' ? `${App.statusTag('UNKNOWN')} <span class="src">${App.esc(rl.org_id)} 리더 이력 없음</span>` : App.esc(rl.note || rl.status);
  const TABS = [['history', '발령·겸직·직책', 'assignments'], ['edu', '학력·경력', 'education'], ['leave', '휴직', 'leave'], ['comp', '보상·PBB·스톡', 'compensation'],
    ['perf', '성과평가', 'performance'], ['rnd', '특허·논문·과제·기술', 'patents'], ['learn', '교육·자격', 'training'], ['restricted', '제한 정보', 'restricted'],
    ['cert', '증명서', 'certificates'], ['rec', '채용 경로', 'recruiting']].filter(t => t[2] in d);
  el.innerHTML = `<div class="panel"><div class="grid2"><dl class="kv">
    <dt>이름</dt><dd><b>${App.esc(b.display_name)}</b> <span class="src">${App.esc(b.employee_id)}</span></dd>
    <dt>상태</dt><dd>${App.statusTag(b.status)}</dd><dt>입사일</dt><dd>${App.esc(b.hire_date)} <span class="src">${App.esc(b.spell_source)}</span></dd>
    <dt>퇴사 효력일</dt><dd>${b.exit_date ? App.esc(b.exit_date) + ` <span class="src">(마지막 재직일 ${App.esc(b.last_working_day)})</span>` : '<span class="blank">—</span>'}</dd>
    <dt>고용형태</dt><dd>${App.esc(b.employment_type)}</dd><dt>국적</dt><dd>${App.esc(b.nationality)}</dd></dl>
    <dl class="kv"><dt>소속</dt><dd>${App.esc(b.org_name || '')} <span class="src">${App.esc(b.org_id || '')} · ${App.esc(b.assignment_source || '')}</span></dd>
    <dt>직무</dt><dd>${App.esc(b.job_title || '')}</dd><dt>직책</dt><dd>${pos}</dd><dt>리포팅</dt><dd>${rlt}</dd>
    <dt>근무지</dt><dd>${App.esc((b.work_country || '') + ' · ' + (b.office || ''))} <span class="src">${App.esc(b.location_source || '')}</span></dd></dl></div>
    <form class="filters" id="asof" style="margin-top:10px"><label>기준일 변경<input type="date" name="as_of" value="${App.esc(asOf)}"></label><button>조회</button></form>
    <div class="note">기준일 ${App.esc(d.as_of)}의 값을 이력에서 계산. 권한상 숨김: ${d.hidden_sections.map(App.esc).join(', ') || '없음'}</div></div>
    <div class="panel"><div class="tabs">${TABS.map((t, i) => `<button data-t="${t[0]}" class="${i ? '' : 'on'}">${t[1]}</button>`).join('')}</div><div id="tab"></div></div>`;
  document.getElementById('asof').onsubmit = e => { e.preventDefault(); location.search = `?id=${encodeURIComponent(id)}&as_of=${e.target.elements.as_of.value}`; };
  const R = {
    history: () => `<div class="note">${App.esc(d.position_note)}</div>` + T([{key: 'assignment_id', label: 'ID', render: src('assignment_id')}, {key: 'assignment_type', label: '구분'}, {key: 'org_name', label: '조직'}, {key: 'job_title', label: '직무'}, {key: 'valid_from', label: '시작'}, {key: 'valid_to', label: '종료(효력일)'}, {key: 'change_reason', label: '사유'}], d.assignments)
      + '<h2 style="margin-top:12px">리더 이력 (직책)</h2>' + T([{key: 'leadership_id', label: 'ID', render: src('leadership_id')}, {key: 'org_id', label: '조직'}, {key: 'role', label: '직책'}, {key: 'valid_from', label: '시작'}, {key: 'valid_to', label: '종료'}], d.leadership, {empty: '리더 이력 없음 — 직책 공란'})
      + '<h2 style="margin-top:12px">고용 구간</h2>' + T([{key: 'spell_id', label: 'ID', render: src('spell_id')}, {key: 'hire_date', label: '입사'}, {key: 'exit_date', label: '퇴사 효력일'}, {key: 'exit_type', label: '퇴사 유형'}], d.spells),
    edu: () => T([{key: 'degree', label: '학위'}, {key: 'school_code', label: '학교(가상코드)'}, {key: 'major', label: '전공'}, {key: 'lab_name', label: '연구실'}, {key: 'start_date', label: '시작'}, {key: 'end_date', label: '종료'}, {key: 'study_months', label: '개월', num: 1}], d.education)
      + '<h2 style="margin-top:12px">이전 경력</h2>' + T([{key: 'company_code', label: '회사(가상코드)'}, {key: 'job_family', label: '직군'}, {key: 'start_date', label: '시작'}, {key: 'end_date', label: '종료'}], d.career),
    leave: () => T([{key: 'leave_id', label: 'ID', render: src('leave_id')}, {key: 'leave_type', label: '유형'}, {key: 'policy_id', label: '정책 버전'}, {key: 'start_date', label: '시작'}, {key: 'planned_return_date', label: '복직 예정'}, {key: 'actual_return_date', label: '실제 복직'}, {key: 'status', label: '상태', render: r => App.statusTag(r.status)}], d.leave),
    comp: () => `<div class="note">${App.esc(d.compensation_note || '')}</div>` + (d.compensation ? T([{key: 'comp_id', label: 'ID', render: src('comp_id')}, {key: 'valid_from', label: '시작'}, {key: 'valid_to', label: '종료'}, {key: 'currency', label: '통화'}, {key: 'annual_base', label: '연 Base(원통화)', num: 1}, {key: 'annual_pbb_target', label: '목표 PBB', num: 1}, {key: 'annual_base_krw', label: 'Base KRW 환산', num: 1}], d.compensation) : '')
      + (d.bonus ? '<h2 style="margin-top:12px">성과급 실지급 (다음 해 1/1 재직자 대상)</h2>' + T([{key: 'payment_id', label: 'ID', render: src('payment_id')}, {key: 'year', label: '성과연도'}, {key: 'final_grade', label: '등급'}, {key: 'payment_date', label: '지급일'}, {key: 'currency', label: '통화'}, {key: 'amount', label: '지급액', num: 1}, {key: 'payment_status', label: '상태'}], d.bonus) : '')
      + (d.stock ? '<h2 style="margin-top:12px">스톡옵션 (주 수, 가치 아님)</h2>' + T([{key: 'grant_id', label: 'ID', render: src('grant_id')}, {key: 'grant_date', label: '부여일'}, {key: 'shares_granted', label: '부여', num: 1}, {key: 'vested_shares', label: '베스팅(기준일)', num: 1}, {key: 'exercised_shares', label: '행사', num: 1}, {key: 'outstanding_shares', label: '잔여', num: 1}, {key: 'grant_status', label: '상태'}], d.stock) : ''),
    perf: () => T([{key: 'review_id', label: 'ID', render: src('review_id')}, {key: 'year', label: '연도'}, {key: 'status', label: '상태', render: r => App.statusTag(r.status)}, {key: 'final_grade', label: '등급'}, {key: 'finalized_date', label: '확정일'}, {key: 'revision_no', label: '정정', num: 1},
      {key: 'goals', label: '목표 (실적/목표, 가중치)', render: r => r.goals.map(g => `${App.esc(g.goal_name)}: ${App.fmt(g.actual)}/${App.fmt(g.target)} (${App.fmt(g.weight_pct)}%)`).join('<br>')}], d.performance),
    rnd: () => T([{key: 'patent_id', label: '특허', render: src('patent_id')}, {key: 'title', label: '제목'}, {key: 'status', label: '상태'}, {key: 'filed_date', label: '출원'}, {key: 'registered_date', label: '등록'}, {key: 'inventor_order', label: '발명자 순서', num: 1}, {key: 'n_inventors', label: '공동 발명자 수', num: 1}], d.patents)
      + '<h2 style="margin-top:12px">논문</h2>' + T([{key: 'publication_id', label: 'ID', render: src('publication_id')}, {key: 'title', label: '제목'}, {key: 'venue', label: '발표처'}, {key: 'published_date', label: '게재일'}, {key: 'author_order', label: '저자 순서', num: 1}], d.publications)
      + '<h2 style="margin-top:12px">연구과제</h2>' + T([{key: 'project_id', label: 'ID'}, {key: 'name', label: '과제'}, {key: 'role', label: '역할'}, {key: 'start_date', label: '참여 시작'}, {key: 'end_date', label: '참여 종료'}], d.projects)
      + '<h2 style="margin-top:12px">기술 (자기보고, 미검증)</h2>' + T([{key: 'skill', label: '기술'}, {key: 'level', label: '수준', num: 1}, {key: 'data_source', label: '출처'}], d.skills),
    learn: () => T([{key: 'course', label: '과정'}, {key: 'completed_date', label: '이수일'}, {key: 'hours', label: '시간', num: 1}, {key: 'status', label: '상태'}], d.training) + '<h2 style="margin-top:12px">자격</h2>' + T([{key: 'name', label: '자격'}, {key: 'issued_date', label: '취득'}, {key: 'expiry_date', label: '만료'}], d.certifications),
    restricted: () => '<div class="note">제한 정보 — 조회가 감사 로그에 기록됨</div>' + (d.restricted ? `<dl class="kv">${Object.entries(d.restricted).map(([k, v]) => `<dt>${App.esc(k)}</dt><dd>${App.esc(v)}</dd>`).join('')}</dl>` : '')
      + (d.military ? '<h2 style="margin-top:12px">전문연구요원 (가상, 법적 계산 아님)</h2>' + T([{key: 'start_date', label: '시작'}, {key: 'planned_end_date', label: '종료 예정'}, {key: 'note', label: '비고'}], d.military) : ''),
    cert: () => T([{key: 'request_id', label: '요청'}, {key: 'type', label: '유형'}, {key: 'language', label: '언어'}, {key: 'status', label: '요청 상태', render: r => App.statusTag(r.status)}, {key: 'certificate_no', label: '발급번호'}, {key: 'issue_status', label: '발급 상태'},
      {key: 'issue_id', label: 'PDF', render: r => r.issue_id && r.issue_status === 'ISSUED' ? `<a href="/api/certificates/issues/${App.esc(r.issue_id)}/pdf" target="_blank">열기</a>` : ''}], d.certificates),
    rec: () => T([{key: 'requisition_id', label: 'TO'}, {key: 'plan_id', label: '계획'}, {key: 'org_id', label: '조직'}, {key: 'job_title', label: '직무'}, {key: 'approved_date', label: '승인일'}, {key: 'candidate_id', label: '후보자'}, {key: 'channel', label: '채널'}], d.recruiting, {empty: 'TO 연계 없음 (창업 멤버 등)'}),
  };
  const show = t => { document.querySelectorAll('.tabs button').forEach(x => x.classList.toggle('on', x.dataset.t === t)); document.getElementById('tab').innerHTML = R[t](); };
  document.querySelectorAll('.tabs button').forEach(x => x.onclick = () => show(x.dataset.t));
  if (TABS.length) show(TABS[0][0]);
}});
