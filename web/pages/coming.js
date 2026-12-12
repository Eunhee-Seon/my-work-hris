/* Menus not built yet: say so plainly and point to where the data is today (no fake screens). */
(() => {
  const M = {comp: ['보상 관리', '보상 이력·PBB·Stock Option은 현재 <a href="employees.html">인사기록카드</a>의 보상 탭에서 조회·변경 요청합니다. 일괄 변경은 <a href="excel.html">Excel 일괄 처리</a>의 보상 업로드를 사용합니다. 직군·국가별 비교 화면은 V2-2 범위입니다.'],
    learning: ['교육·역량 관리', '교육 이력·자격은 <a href="employees.html">인사기록카드</a>의 교육·자격 탭에서 등록·수정합니다. 보유 기술 매트릭스와 과정 관리 화면은 V2-2 범위입니다.'],
    wfp: ['Workforce Planning', '현재 채용 목표·확정 일정·기대 인원 전망은 <a href="analytics.html">People Analytics</a>의 전망 탭에서 확인합니다(가정 명시). 시나리오 편집 화면은 V2-2 범위입니다.']};
  const [t, body] = M[App.qs.get('m')] || ['준비 중', '이 메뉴는 아직 구현되지 않았습니다.'];
  App.page({title: t, crumb: [t], render: async el => { el.innerHTML = `<div class="panel"><span class="tag t-warn">준비 중</span><p>${body}</p></div>`; }});
})();
