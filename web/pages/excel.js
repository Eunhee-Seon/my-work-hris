App.page({title: 'Excel 일괄 처리', crumb: ['데이터 및 시스템 관리', 'Excel 일괄 처리'], desc: '조직개편 Excel은 조직 관리 화면에서 업로드합니다. 직원 선택 추출은 임직원 관리에서 합니다', render: async (el, {me, asOf}) => {
  el.innerHTML = `${me.actions.includes('excel.export') ? `<div class="panel"><h2>내보내기</h2><div class="sub">인사 마스터 1행/사번 + 다대다 데이터는 별도 시트. 권한 없는 시트는 제외되고 README 시트에 기록. 수식 주입 방지, 다운로드 감사 기록</div>
    <form class="inline" id="ex"><label>기준일<input type="date" name="as_of" value="${App.esc(asOf)}"></label><label>상태<select name="status"><option value="ACTIVE">재직</option><option value="TERMINATED">퇴사</option><option value="ALL">전체</option></select></label>
    <label>국가<select name="country"><option value="">전체</option><option>KR</option><option>US</option></select></label><label>조직 (하위 포함)<input name="org_id" placeholder="예: HW"></label>
    <label>시트<input name="sheets" value="assignments,education,career,compensation,performance,patents,training" size="52"></label><button class="primary">다운로드</button></form></div>` : ''}
    ${me.actions.includes('excel.import') ? `<div class="panel"><h2>보상 변경 가져오기</h2><div class="sub">템플릿 → 업로드 (staging·검증) → 미리보기 (NEW/SAME/ERROR) → 확인 시 원자 반영. 오류 1행이라도 있으면 전체 중단, 동일 파일 재반영 금지, 빈 칸 = 변경 없음, 파일에 없는 직원은 변경 없음</div>
    <a href="/api/excel/templates/compensation">템플릿 다운로드</a> · <input type="file" id="file" accept=".xlsx"> <button id="up" class="primary">업로드·검증</button><div id="prev"></div></div>` : ''}`;
  const ex = document.getElementById('ex');
  if (ex) ex.onsubmit = e => { e.preventDefault(); location.href = '/api/excel/export?' + new URLSearchParams(App.form(ex)); };
  const up = document.getElementById('up');
  if (up) up.onclick = async () => {
    const file = document.getElementById('file').files[0]; if (!file) return;
    try { show(await App.api('/api/excel/imports', {method: 'POST', body: await file.arrayBuffer(), headers: {'X-Filename': file.name, 'Content-Type': 'application/octet-stream'}})); }
    catch (x) { document.getElementById('prev').innerHTML = `<div class="err">${App.esc(x.message)}</div>`; }
  };
  function show(b) {
    document.getElementById('prev').innerHTML = `<div class="sub">배치 ${App.esc(b.batch_id)} · ${App.statusTag(b.status)} · ${Object.entries(b.counts).map(([k, v]) => App.esc(k + ' ' + v)).join(' / ')}</div>`
      + App.table([{key: 'row_no', label: '행'}, {key: 'employee_id', label: '사번'}, {key: 'action', label: '구분', render: r => App.statusTag(r.action)}, {key: 'effective_date', label: '효력일'},
        {key: 'before', label: '변경 전 (Base / PBB)', render: r => r.preview && r.preview.before ? `${App.fmt(r.preview.before.annual_base)} / ${App.fmt(r.preview.before.annual_pbb_target)} ${App.esc(r.preview.before.currency)}` : ''},
        {key: 'after', label: '변경 후', render: r => r.preview && r.preview.after ? `${App.fmt(r.preview.after.annual_base)} / ${App.fmt(r.preview.after.annual_pbb_target)}` : ''}, {key: 'errors', label: '오류', render: r => App.esc(r.errors.join('; '))}], b.rows)
      + (b.status === 'VALIDATED' ? '<button id="commit" class="primary">확인 — 반영</button>' : '');
    const c = document.getElementById('commit');
    if (c) c.onclick = async () => { try { const r = await App.api(`/api/excel/imports/${b.batch_id}/commit`, {method: 'POST'}); document.getElementById('prev').innerHTML = `<div class="okmsg">반영 완료: ${r.applied}건</div>`; } catch (x) { alert(x.message); } };
  }
}});
