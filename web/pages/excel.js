App.page({title: 'Excel 일괄 처리', crumb: ['데이터 및 시스템 관리', 'Excel 일괄 처리'], desc: '조직개편 Excel은 조직 관리 화면에서 업로드합니다. 직원 선택 추출은 임직원 관리에서 합니다', render: async (el, {me, asOf}) => {
  const SH = [['assignments', '발령·겸직'], ['education', '학력'], ['career', '경력'], ['compensation', '보상 이력'], ['performance', '평가'], ['patents', '특허'], ['training', '교육']];
  el.innerHTML = `<div class="xl-grid">${me.actions.includes('excel.export') ? `<div class="panel xl-card"><div class="xl-h"><span class="xl-ic">↓</span><div><h3>내보내기</h3><div class="hint">인사 마스터(1행/사번) + 선택한 시트</div></div></div>
    <form id="ex" class="xl-form">
      <div class="xl-row"><label>기준일<input type="date" name="as_of" value="${App.esc(asOf)}"></label>
        <label>상태<select name="status"><option value="ACTIVE">재직</option><option value="TERMINATED">퇴사</option><option value="ALL">전체</option></select></label>
        <label>국가<select name="country"><option value="">전체</option><option>KR</option><option>US</option></select></label>
        <label>조직 (하위 포함)<input name="org_id" placeholder="조직 코드 · 예: HW"></label></div>
      <div class="xl-l">포함할 시트</div>
      <div class="xl-chips">${SH.map(([k, n]) => `<label class="xl-chip"><input type="checkbox" data-sheet="${k}" checked><span>${n}</span></label>`).join('')}</div>
      <ul class="xl-notes"><li>권한 없는 시트는 자동 제외되고 README 시트에 기록됩니다</li><li>수식 주입 방지 · 다운로드는 감사 로그에 남습니다</li></ul>
      <div class="xl-act"><button class="primary">Excel 다운로드</button></div></form></div>` : ''}
    ${me.actions.includes('excel.import') ? `<div class="panel xl-card"><div class="xl-h"><span class="xl-ic">↑</span><div><h3>보상 변경 가져오기</h3><div class="hint">검증을 통과한 파일만 한 번에 반영</div></div></div>
    <ol class="xl-steps"><li><b>템플릿</b><a href="/api/excel/templates/compensation">내려받기</a></li><li><b>업로드·검증</b><span>staging</span></li><li><b>미리보기</b><span>NEW · SAME · ERROR</span></li><li><b>반영</b><span>확인 시 일괄</span></li></ol>
    <label class="xl-drop"><input type="file" id="file" accept=".xlsx"><span id="fname">.xlsx 파일 선택</span></label>
    <ul class="xl-notes"><li>오류가 1행이라도 있으면 전체 중단 · 같은 파일 재반영 불가</li><li>빈 칸 = 변경 없음 · 파일에 없는 직원은 변경 없음</li></ul>
    <div class="xl-act"><button id="up" class="primary">업로드·검증</button></div></div>` : ''}</div>
    <div id="prev"></div>`;
  const ex = document.getElementById('ex');
  if (ex) ex.onsubmit = e => { e.preventDefault(); const f = App.form(ex); delete f.sheet;
    const sheets = [...ex.querySelectorAll('[data-sheet]:checked')].map(i => i.dataset.sheet).join(',');
    location.href = '/api/excel/export?' + new URLSearchParams({...f, sheets}); };
  const fi = document.getElementById('file');
  if (fi) fi.onchange = () => { document.getElementById('fname').textContent = fi.files[0] ? fi.files[0].name : '.xlsx 파일 선택'; };
  const up = document.getElementById('up');
  if (up) up.onclick = async () => {
    const file = document.getElementById('file').files[0]; if (!file) return;
    try { show(await App.api('/api/excel/imports', {method: 'POST', body: await file.arrayBuffer(), headers: {'X-Filename': file.name, 'Content-Type': 'application/octet-stream'}})); }
    catch (x) { document.getElementById('prev').innerHTML = `<div class="err">${App.esc(x.message)}</div>`; }
  };
  function show(b) {
    document.getElementById('prev').innerHTML = `<div class="panel"><h3>미리보기</h3><div class="sub">배치 ${App.esc(b.batch_id)} · ${App.statusTag(b.status)} · ${Object.entries(b.counts).map(([k, v]) => App.esc(k + ' ' + v)).join(' / ')}</div>`
      + App.table([{key: 'row_no', label: '행'}, {key: 'employee_id', label: '사번'}, {key: 'action', label: '구분', render: r => App.statusTag(r.action)}, {key: 'effective_date', label: '효력일'},
        {key: 'before', label: '변경 전 (Base / PBB)', render: r => r.preview && r.preview.before ? `${App.fmt(r.preview.before.annual_base)} / ${App.fmt(r.preview.before.annual_pbb_target)} ${App.esc(r.preview.before.currency)}` : ''},
        {key: 'after', label: '변경 후', render: r => r.preview && r.preview.after ? `${App.fmt(r.preview.after.annual_base)} / ${App.fmt(r.preview.after.annual_pbb_target)}` : ''}, {key: 'errors', label: '오류', render: r => App.esc(r.errors.join('; '))}], b.rows)
      + (b.status === 'VALIDATED' ? '<div class="xl-act"><button id="commit" class="primary">확인 — 반영</button></div>' : '') + '</div>';
    const c = document.getElementById('commit');
    if (c) c.onclick = async () => { try { const r = await App.api(`/api/excel/imports/${b.batch_id}/commit`, {method: 'POST'}); document.getElementById('prev').innerHTML = `<div class="okmsg">반영 완료: ${r.applied}건</div>`; } catch (x) { alert(x.message); } };
  }
}});
