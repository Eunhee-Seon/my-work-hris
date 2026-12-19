App.page({title: '데이터 검증', crumb: ['데이터 및 시스템 관리', '데이터 검증'], desc: '품질 규칙 결과와 SQL 대조. 규칙 코드·원천 정보는 이 화면에서만 표시합니다', render: async (el, {me}) => {
  const d = await App.api('/api/quality/latest');
  const r = d.run || {}, rs = d.results || [], cnt = k => rs.filter(x => x.status === k).length;
  // rule level (how serious a violation would be) is a property of the rule; the result is what this run found — shown separately (#3)
  const LV = {FAIL: '차단', WARN: '경고', INFO: '정보'}, RS = {PASS: '통과', FAIL: '실패', WARN: '경고', INFO: '정보'}, RT = {PASS: 't-ok', FAIL: 't-bad', WARN: 't-warn', INFO: 't-info'};
  el.innerHTML = `<div class="panel"><h2>최근 실행 ${App.esc(r.run_id)}</h2><div class="sub">기준일 ${App.esc(r.as_of_date)} · 규칙셋 ${App.esc(r.ruleset_version)} · 실행 ${App.esc(r.ran_at)}
    ${me.actions.includes('corehr.approve') ? ' <button id="run">지금 재실행</button>' : ''}</div>
    ${App.ds.stats([{label: '규칙', value: rs.length, unit: '개'}, {label: '통과', value: cnt('PASS'), unit: '개'}, {label: '실패', value: cnt('FAIL'), unit: '개'}, {label: '경고', value: cnt('WARN'), unit: '개'}, {label: '정보', value: cnt('INFO'), unit: '개'}])}
    ${App.table([{key: 'rule_id', label: '규칙'}, {key: 'severity', label: '규칙 수준', render: x => `<span class="muted nw">${LV[x.severity] || App.esc(x.severity)}</span>`},
      {key: 'status', label: '실행 결과', render: x => `<span class="tag ${RT[x.status] || 't-mute'}">${RS[x.status] || App.esc(x.status)}${x.status === 'PASS' ? '' : ` ${App.fmt(x.error_count)}건`}</span>`}, {key: 'description', label: '설명'},
      {key: 'sample', label: '예시 (관리자만)', render: x => x.sample.length ? `<code>${App.esc(JSON.stringify(x.sample.slice(0, 2)))}</code>` : ''}], d.results)}<ul class="ds-hints"><li>규칙 수준 = 위반이 생기면 어떻게 판정하는지(차단 → 실패, 경고, 정보). 실행 결과 = 이번 실행에서 실제로 나온 판정과 건수.</li></ul></div>
    <div class="panel"><h2>오류 삽입 fixture (Q01–Q08)</h2><div class="sub">pytest가 복제 DB에서 실행: 제약 거절 + 제약 우회 시 규칙 FAIL 확인</div>${App.table([{key: 'test_id', label: 'ID'}, {key: 'table_name', label: '테이블'}, {key: 'rule', label: '규칙'}, {key: 'mutation', label: '변형'}, {key: 'expected', label: '기대'}], d.fixtures)}</div>`;
  const b = document.getElementById('run');
  if (b) b.onclick = async () => { await App.api('/api/quality/run', {method: 'POST'}); location.reload(); };
}});
