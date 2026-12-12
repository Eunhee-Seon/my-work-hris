App.page({title: '데이터 검증', crumb: ['데이터 및 시스템 관리', '데이터 검증'], desc: '품질 규칙 결과와 SQL 대조. 규칙 코드·원천 정보는 이 화면에서만 표시합니다', render: async (el, {me}) => {
  const d = await App.api('/api/quality/latest');
  const r = d.run || {};
  el.innerHTML = `<div class="panel"><h2>최근 실행 ${App.esc(r.run_id)}</h2><div class="sub">기준일 ${App.esc(r.as_of_date)} · 규칙셋 ${App.esc(r.ruleset_version)} · 실행 ${App.esc(r.ran_at)}
    ${me.actions.includes('corehr.approve') ? ' <button id="run">지금 재실행</button>' : ''}</div>
    ${App.table([{key: 'rule_id', label: '규칙'}, {key: 'severity', label: '심각도'}, {key: 'status', label: '결과', render: x => App.statusTag(x.status)}, {key: 'error_count', label: '건수', num: 1}, {key: 'description', label: '설명'},
      {key: 'sample', label: '예시 (관리자만)', render: x => x.sample.length ? `<code>${App.esc(JSON.stringify(x.sample.slice(0, 2)))}</code>` : ''}], d.results)}</div>
    <div class="panel"><h2>오류 삽입 fixture (Q01–Q08)</h2><div class="sub">pytest가 복제 DB에서 실행: 제약 거절 + 제약 우회 시 규칙 FAIL 확인</div>${App.table([{key: 'test_id', label: 'ID'}, {key: 'table_name', label: '테이블'}, {key: 'rule', label: '규칙'}, {key: 'mutation', label: '변형'}, {key: 'expected', label: '기대'}], d.fixtures)}</div>`;
  const b = document.getElementById('run');
  if (b) b.onclick = async () => { await App.api('/api/quality/run', {method: 'POST'}); location.reload(); };
}});
