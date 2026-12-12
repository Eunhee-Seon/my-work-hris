App.page({title: '조직도 (기준일)', unit: '명 (PRIMARY 기준 distinct)', source: 'organization_versions · org_leadership · assignments', render: async (el, {asOf}) => {
  el.innerHTML = `<div class="panel"><form class="filters" id="f"><label>기준일<input type="date" name="as_of" value="${App.esc(asOf)}"></label><button class="primary">조회</button></form><div id="res"></div></div>`;
  const f = document.getElementById('f');
  async function load() {
    const d = await App.api('/api/org/chart?as_of=' + f.elements.as_of.value);
    document.getElementById('asofLabel').textContent = d.as_of;
    const node = n => `<li><span class="node"><b>${App.esc(n.org_name)}</b><span class="src">${App.esc(n.org_id)} · ${App.esc(n.org_type)}</span>
      <span>직속 ${n.direct_headcount} / 합계 ${n.total_headcount}</span>
      ${n.leader ? `<span>${App.esc(n.leader.role)}: <a href="employee.html?id=${App.esc(n.leader.employee_id)}&as_of=${App.esc(d.as_of)}">${App.esc(n.leader.name)}</a> <span class="src">since ${App.esc(n.leader.since)}</span></span>` : App.statusTag('UNKNOWN') + ' <span class="src">리더 미확인</span>'}
      ${n.concurrent.length ? `<span class="tag t-info">겸직 ${n.concurrent.map(c => App.esc(c.employee_id)).join(', ')}</span>` : ''}</span>
      ${n.children.length ? '<ul>' + n.children.map(node).join('') + '</ul>' : ''}</li>`;
    document.getElementById('res').innerHTML = `<div class="kpis"><div class="kpi"><b>${d.headcount_distinct}</b><span>전사 HC (사번 distinct)</span></div>
      <div class="kpi"><b>${d.sum_of_org_primary}</b><span>조직별 PRIMARY 합</span></div><div class="kpi"><b>${d.concurrent_assignments}</b><span>겸직 (인원 미가산)</span></div></div>
      <div class="note">${App.esc(d.note)}</div><div class="tree"><ul>${d.roots.map(node).join('')}</ul></div>`;
  }
  f.onsubmit = e => { e.preventDefault(); history.replaceState(null, '', '?as_of=' + f.elements.as_of.value); load(); };
  load();
}});
