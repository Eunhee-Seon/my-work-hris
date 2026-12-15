/* 인사발령 관리: 발령 등록(직원·조직 검색 선택, 영향 미리보기) + 결재함(모든 인사 요청) */
App.page({title: '인사발령 관리', crumb: ['인사발령 관리'], desc: '발령은 효력일 기준으로 기존 발령을 종료하고 새 발령을 만듭니다 (이력 덮어쓰기 없음)',
  actions: me => me.actions.includes('corehr.request') ? '<button class="primary" id="newT">+ 인사발령 등록</button>' : '',
  render: async (el, {me}) => {
    const lk = await App.api('/api/lookups');
    el.innerHTML = '<div class="panel" id="inbox"></div><div class="panel"><h2>조직장 변경 · 조직개편</h2><div class="hint">조직장 교체와 조직 신설·폐지·명칭 변경은 <a href="org.html">조직 관리</a>에서 요청합니다. 조직장 본인을 다른 조직으로 발령하려면 먼저 조직장 교체를 요청하세요.</div></div>';
    const inbox = await App.requests(document.getElementById('inbox'), {me, title: '결재함 — 인사 요청 전체'});
    const open = () => {
      const m = App.modal({title: '인사발령 등록', wide: true, okLabel: '결재 요청', footNote: '승인 후 반영',
        body: `<div class="form">${App.fields([{name: 'employee_id', label: '대상 직원', type: 'employee', required: true}, {name: 'effective_date', label: '발령 효력일', type: 'date', required: true},
          {name: 'to_org_id', label: '발령 조직', type: 'org', required: true, hint: '신설·개편 조직으로의 발령은 조직개편이 승인된 뒤, 개편 효력일 이후 날짜로만 등록됩니다 (개편 신청서에 인원 배치를 함께 넣어도 됩니다)'}, {name: 'job_title', label: '직무 (변경 시)', type: 'select', options: lk.job_titles, blank: '현재 직무 유지'}])}</div>
          <div style="margin-top:12px"><button type="button" class="sm" data-pv>영향 미리보기</button></div><div data-impact></div>`,
        onOk: async m => { const p = App.read(m.body); const pv = await App.api('/api/corehr/preview', {method: 'POST', body: {type: 'TRANSFER', payload: p}});
          m.body.querySelector('[data-impact]').innerHTML = App.impactHtml(pv); if (!pv.ok) return false;
          await App.api('/api/corehr/requests', {method: 'POST', body: {type: 'TRANSFER', payload: p}}); App.toast('결재 요청했습니다'); inbox.reload(); }});
      m.body.querySelector('[data-pv]').onclick = async () => { try { m.body.querySelector('[data-impact]').innerHTML = App.impactHtml(await App.api('/api/corehr/preview', {method: 'POST', body: {type: 'TRANSFER', payload: App.read(m.body)}})); } catch (e) { m.body.querySelector('[data-impact]').innerHTML = `<div class="errbox">${App.esc(e.message)}</div>`; } };
    };
    const nb = document.getElementById('newT'); if (nb) nb.onclick = open;
    if (App.qs.get('new') && nb) open();
  }});
