App.page({title: 'Employee Directory', unit: '명 (사번 distinct)', source: 'employment_spells · assignments · work_location_history', render: async (el, {asOf}) => {
  const orgs = await App.api('/api/orgs?as_of=' + asOf);
  el.innerHTML = `<div class="panel"><form class="filters" id="f">
    <label>기준일<input type="date" name="as_of" value="${App.esc(asOf)}"></label>
    <label>재직상태<select name="status"><option value="ACTIVE">재직</option><option value="TERMINATED">퇴사</option><option value="ALL">전체</option></select></label>
    <label>국가<select name="country"><option value="">전체</option><option>KR</option><option>US</option></select></label>
    <label>조직(하위 포함)<select name="org_id"><option value="">전체</option>${orgs.map(o => `<option value="${App.esc(o.org_id)}">${App.esc(o.org_id + ' · ' + o.org_name)}</option>`).join('')}</select></label>
    <label>검색(사번/이름)<input name="q"></label><button class="primary">조회</button></form><div id="res"></div></div>`;
  const f = document.getElementById('f');
  for (const [k, v] of App.qs) if (f.elements[k]) f.elements[k].value = v;
  async function load(offset = 0) {
    const d = await App.api('/api/employees?' + new URLSearchParams({...App.form(f), limit: 100, offset}));
    document.getElementById('asofLabel').textContent = d.as_of;
    document.getElementById('res').innerHTML = `<div class="sub">${d.total}명 (겸직 중복 없음) · ${d.total ? offset + 1 : 0}–${Math.min(offset + 100, d.total)}
      ${offset > 0 ? '<button id="prev">이전</button>' : ''} ${offset + 100 < d.total ? '<button id="next">다음</button>' : ''}</div>` +
      App.table([{key: 'employee_id', label: '사번', render: r => `<a href="employee.html?id=${App.esc(r.employee_id)}&as_of=${App.esc(d.as_of)}">${App.esc(r.employee_id)}</a>`},
        {key: 'display_name', label: '이름'}, {key: 'emp_status', label: '상태', render: r => App.statusTag(r.on_leave ? 'ON_LEAVE' : r.emp_status)},
        {key: 'org_name', label: '소속'}, {key: 'group_code', label: '그룹'}, {key: 'job_title', label: '직무'}, {key: 'position', label: '직책'},
        {key: 'work_country', label: '국가'}, {key: 'office', label: '오피스'}, {key: 'hire_date', label: '입사일'}, {key: 'exit_date', label: '퇴사 효력일'}], d.rows);
    const pv = document.getElementById('prev'), nx = document.getElementById('next');
    if (pv) pv.onclick = () => load(offset - 100);
    if (nx) nx.onclick = () => load(offset + 100);
  }
  f.onsubmit = e => { e.preventDefault(); history.replaceState(null, '', '?' + new URLSearchParams(App.form(f))); load(); };
  load();
}});
