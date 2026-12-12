App.page({title: 'Research (특허·논문·과제)', unit: '건', source: 'patents · patent_inventors · publications · research_projects', render: async (el) => {
  const s = await App.api('/api/research/summary');
  el.innerHTML = `<div class="kpis"><div class="kpi"><b>${s.patents_unique}</b><span>고유 특허</span></div>${Object.entries(s.patents_by_status).map(([k, v]) => `<div class="kpi"><b>${v}</b><span>${App.esc(k)}</span></div>`).join('')}
    <div class="kpi"><b>${s.inventor_participations}</b><span>발명자 참여 건</span></div><div class="kpi"><b>${s.unique_inventors}</b><span>고유 발명자</span></div>
    <div class="kpi"><b>${s.publications_unique}</b><span>고유 논문</span></div><div class="kpi"><b>${s.author_participations}</b><span>저자 참여 건</span></div></div><div class="note">${App.esc(s.note)}</div>
    <div class="grid2"><div class="panel"><h2>발명자 소속 그룹별 특허 (중복 가능)</h2>${App.table([{key: 'grp', label: '그룹'}, {key: 'patents_with_inventor', label: '특허', num: 1}], s.patents_by_inventor_group)}</div>
    <div class="panel"><h2>연구과제</h2>${App.table([{key: 'project_id', label: 'ID'}, {key: 'name', label: '과제'}, {key: 'status', label: '상태'}, {key: 'members', label: '현재 참여', num: 1}], s.projects)}</div></div>
    <div class="panel"><h2>특허 목록</h2>${App.table([{key: 'patent_id', label: 'ID'}, {key: 'title', label: '제목'}, {key: 'jurisdiction', label: '관할'}, {key: 'synthetic_reference', label: '가상 번호'}, {key: 'filed_date', label: '출원'}, {key: 'registered_date', label: '등록'}, {key: 'status', label: '상태'}, {key: 'inventors', label: '발명자 (순서)'}], s.patents)}</div>`;
}});
