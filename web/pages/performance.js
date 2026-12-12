App.page({title: 'Performance', unit: '건', source: 'performance_reviews · performance_goals', render: async (el, {me}) => {
  el.innerHTML = `<div class="panel"><form class="filters" id="f"><label>연도<select name="year">${[2026, 2025, 2024, 2023, 2022].map(y => `<option>${y}</option>`).join('')}</select></label><button class="primary">조회</button></form>
    <div class="note">상태 전환 DRAFT → IN_REVIEW → CALIBRATION → FINAL. FINAL 이후 잠금 (정정은 사유와 함께 새 revision). 평가로 급여를 자동 결정하지 않음</div><div id="res"></div></div>`;
  const f = document.getElementById('f'), mg = me.actions.includes('performance.manage');
  const NEXT = {DRAFT: 'IN_REVIEW', IN_REVIEW: 'CALIBRATION', CALIBRATION: 'FINAL'};
  async function load() {
    const rows = await App.api('/api/performance/reviews?year=' + f.elements.year.value);
    const cnt = {}; rows.forEach(r => cnt[r.status] = (cnt[r.status] || 0) + 1);
    document.getElementById('res').innerHTML = `<div class="sub">${rows.length}건 (권한 범위) · ${Object.entries(cnt).map(([k, v]) => App.esc(k + ' ' + v)).join(' / ')}</div>` + App.table([
      {key: 'review_id', label: 'ID'}, {key: 'employee_id', label: '사번', render: r => `<a href="employee.html?id=${App.esc(r.employee_id)}">${App.esc(r.employee_id)}</a>`}, {key: 'status', label: '상태', render: r => App.statusTag(r.status)},
      {key: 'final_grade', label: '등급'}, {key: 'finalized_date', label: '확정일'}, {key: 'revision_no', label: '정정', num: 1},
      {key: 'x', label: '', render: r => !mg ? '' : r.status === 'FINAL' ? `<button data-c="${App.esc(r.review_id)}">정정</button>` : `<button data-t="${App.esc(r.review_id)}" data-s="${App.esc(r.status)}">→ ${App.esc(NEXT[r.status])}</button>`}], rows);
    document.querySelectorAll('[data-t]').forEach(b => b.onclick = async () => {
      const to = NEXT[b.dataset.s], body = {to};
      if (to === 'FINAL') { body.final_grade = prompt('확정 등급 S/A/B/C/D'); if (!body.final_grade) return; }
      try { await App.api(`/api/performance/reviews/${b.dataset.t}/transition`, {method: 'POST', body}); } catch (x) { alert(x.message); }
      load();
    });
    document.querySelectorAll('[data-c]').forEach(b => b.onclick = async () => {
      const g = prompt('정정 등급 S/A/B/C/D'); const reason = g && prompt('정정 사유'); if (!reason) return;
      try { await App.api(`/api/performance/reviews/${b.dataset.c}/correction`, {method: 'POST', body: {final_grade: g, reason}}); } catch (x) { alert(x.message); }
      load();
    });
  }
  f.onsubmit = e => { e.preventDefault(); load(); };
  load();
}});
