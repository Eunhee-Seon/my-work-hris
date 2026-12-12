/* 보상 관리: salary-adjustment rounds (draft -> 결재 -> 반영). Individual pay history lives on each Employee 360 보상 tab. */
App.page({title: '보상 관리', crumb: ['보상 관리'], desc: '연도별 연봉조정 (초안 → 결재 → 반영). 개인별 보상 이력은 인사기록카드 보상 탭에서 확인합니다',
  actions: me => me.actions.includes('comp.request') ? '<button class="primary" id="newRound">+ 연봉조정 시작</button>' : '',
  render: async (el, {me, today}) => {
    const E = App.esc, F = App.fmt;
    const rounds = await App.api('/api/comp/rounds');
    el.innerHTML = `<div class="panel"><div class="note">승인 전에는 실제 연봉이 바뀌지 않습니다. 승인되면 효력일 기준으로 직원별 신규 보상 이력이 생성되고 기존 이력은 종료됩니다(덮어쓰기 없음). 급여 계산·원천세·4대보험은 범위 밖입니다.</div>
      ${App.table([{key: 'name', label: '연봉조정', render: r => `<a href="round.html?id=${encodeURIComponent(r.round_id)}">${E(r.name)}</a>`}, {key: 'year', label: '연도'}, {key: 'effective_date', label: '효력일'},
        {key: 'review_year', label: '참고 평가연도', render: r => r.review_year ? E(r.review_year) : '최근 확정'}, {key: 'n_lines', label: '대상자', num: 1}, {key: 'n_changed', label: '변경 입력', num: 1},
        {key: 'budget_krw', label: '승인 예산(KRW)', num: 1}, {key: 'status', label: '상태', render: r => App.statusTag(r.status)}, {key: 'created_at', label: '작성', render: r => E(r.created_at.slice(0, 10))}], rounds, {empty: '연봉조정 없음 — 오른쪽 위 버튼으로 시작'})}</div>`;
    const nb = document.getElementById('newRound');
    if (nb) nb.onclick = async () => {
      const orgs = await App.orgList(today);
      App.modal({title: '연봉조정 시작', wide: true, okLabel: '대상자 불러오기', footNote: '대상자의 현재 연봉·최근 확정 평가를 기존 기록에서 불러옵니다 (재입력 없음)',
        body: `<div class="form">${App.fields([{name: 'name', label: '이름', required: true, value: `${+today.slice(0, 4) + 1} 정기 연봉조정`}, {name: 'year', label: '조정연도', type: 'number', required: true, value: +today.slice(0, 4) + 1},
          {name: 'effective_date', label: '효력일', type: 'date', required: true}, {name: 'review_year', label: '참고 평가연도', type: 'number', value: +today.slice(0, 4), hint: '이 연도의 확정 평가를 참고로 표시 (자동 반영 아님)'},
          {name: 'org_id', label: '대상 조직 (하위 포함)', type: 'select', options: orgs.map(o => [o.org_id, o.label || o.org_name]), blank: '전사'},
          {name: 'budget_krw', label: '승인 예산 (KRW, 연간 증가액)', type: 'number', min: 0}, {name: 'fx_usd_krw', label: '적용 환율 (USD→KRW)', type: 'number', min: 0, hint: '다통화 통합 합계에만 사용'},
          {name: 'fx_basis_date', label: '환율 기준일', type: 'date'}, {name: 'note', label: '메모', full: true}])}</div>`,
        onOk: async m => { const r = await App.api('/api/comp/rounds', {method: 'POST', body: App.read(m.body)}); location.href = 'round.html?id=' + encodeURIComponent(r.round_id); }});
    };
  }});
