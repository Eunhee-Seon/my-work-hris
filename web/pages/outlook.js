App.page({title: '인사 전망 · 사전 대응', crumb: [['summary.html', 'People Analytics'], ['outlook.html', '전망·대응']],
  desc: 'HRIS 집계와 확정된 일정으로 정리한 인력 전망 · 결론을 먼저, 근거와 가정은 각 항목 아래에 접어 둠',
  render: async (el) => {
    const E = App.esc, F = App.fmt, D = App.ds, V = OutlookView;
    const o = await App.api('/api/analytics/outlook');
    const by = s => o.cards.filter(c => c.section === s);
    const va = o.validation;
    const SUB = {PRIORITY: '90일 안에 일어나고 영향이 큰 항목', PREPARE: '점검 기준에 해당하지만 시간 여유가 있거나 영향이 작은 항목', LONG_TERM: '점검 기준에 해당하지 않는 추세·구조 정보'};
    el.innerHTML = `<div class="panel">${D.sec('핵심 인사 이슈', {sub: `기준일 ${E(o.as_of)} · ${E(o.data_note)} · 긴급 → 주의 순서`})}
        ${V.issues(o, {full: true})}
        <details class="ol-how"><summary>읽는 방법 · 분류 기준</summary>
          <p>${V.legend()}</p><ul class="notes">${o.rules.map(r => `<li>${E(r)}</li>`).join('')}${o.notes.map(r => `<li>${E(r)}</li>`).join('')}</ul></details></div>
      <div class="panel" id="ol-ai-box">${D.sec('AI 해석 (Google Gemini)', {sub: '항목의 집계값만 보냄 · 이름·사번 없음 · 숫자는 항목 값과 대조'})}
        ${o.ai_available ? `<button class="primary" id="ol-ai">AI 해석·대응 제안 받기</button> <span class="hint">수십 초 걸릴 수 있음 · 결과는 저장하지 않음</span><div id="ol-ai-out"></div>`
          : '<div class="hint">서버에 API 키가 없어 꺼져 있습니다. 아래 문장은 모두 규칙 기반으로 만든 것입니다.</div>'}</div>
      ${Object.keys(V.SEC).map(s => by(s).length ? `${D.sec(`${V.LEVEL[s][0]} · ${V.SEC[s]}`, {sub: `${by(s).length}개 · ${SUB[s]}`})}<div class="ds-findings">${by(s).map(c => V.card(c)).join('')}</div>` : '').join('')}
      <div class="panel" id="ol-gaps">${D.sec('분석하지 않은 항목 · 추가로 필요한 데이터', {sub: '데이터가 없으면 숫자를 만들지 않음'})}
        ${App.table([{key: 'card', label: '항목'}, {key: 'reason', label: '분석하지 않은 이유'}, {key: 'need', label: '필요한 데이터'}], o.gaps, {empty: '없음'})}</div>
      <div class="panel">${D.sec('예측 검증', {sub: '저장해 둔 예측과 실제 인원 비교'})}
        ${D.stats([{label: '저장된 예측', value: F(va.logged), unit: '건'}, {label: '목표일이 지난 예측', value: F(va.due), unit: '건'},
          {label: '전사 추세 예측의 평균 오차', value: va.mae_company && va.mae_company.TREND !== null && va.mae_company.TREND !== undefined ? F(va.mae_company.TREND, 1) : '—', unit: '명'},
          {label: '다음 검증 가능일', value: E(va.next_due || '—')}], {n: 4})}
        <div class="hint">${E(va.note)}${va.as_of_dates && va.as_of_dates.length ? ` · 예측 기준일: ${va.as_of_dates.map(E).join(', ')}` : ''}</div>
        ${va.rows.length ? App.table([{key: 'as_of', label: '예측 기준일'}, {key: 'scope', label: '범위'}, {key: 'horizon', label: '개월', num: 1}, {key: 'target_date', label: '목표일'},
          {key: 'method', label: '방법', render: r => r.method === 'TREND' ? '최근 흐름 지속 (예측)' : '확정 일정만'}, {key: 'forecast', label: '예측 인원', num: 1, render: r => F(Math.round(r.forecast))},
          {key: 'actual', label: '실제 인원', num: 1}, {key: 'error', label: '차이 (실제−예측)', num: 1, d: 1}, {key: 'in_range', label: '예측 범위 안', render: r => r.in_range === null ? '—' : r.in_range ? '예' : '아니오'}], va.rows)
          : D.empty('아직 목표일이 지난 예측이 없음 — 주간 Executive Report를 만들 때마다 기록됨')}</div>`;
    if (location.hash) { const t = document.querySelector(location.hash); if (t) t.scrollIntoView(); }
    const b = document.getElementById('ol-ai');
    if (b) b.onclick = async () => {
      const out = document.getElementById('ol-ai-out');
      b.disabled = true; out.innerHTML = D.empty('AI가 항목을 해석하는 중…');
      try {
        const r = await App.api('/api/analytics/outlook/ai', {method: 'POST', body: {}});
        const bad = x => x.length ? ` <span class="tag t-warn" title="항목 값에서 찾지 못한 숫자">수치 확인 필요: ${x.map(E).join(', ')}</span>` : '';
        out.innerHTML = `<div class="ins-out"><div class="ins-badge">AI 생성 · 검토 필요 · ${E(r.model)} · ${E(r.generated_at.slice(0, 16).replace('T', ' '))}</div>
          <p>${E(r.summary)}${bad(r.summary_unverified)}</p>${r.caveats.length ? `<ul class="notes">${r.caveats.map(x => `<li>${E(x)}</li>`).join('')}</ul>` : ''}</div>`;
        r.items.forEach(x => { const s = document.querySelector(`[data-ai="${CSS.escape(x.id)}"]`); if (!s) return;
          s.hidden = false; s.innerHTML = `<div class="ins-badge">AI 해석 · 검토 필요</div><div>${E(x.interpretation)}${bad(x.unverified_numbers)}</div>
            ${x.actions.length ? `<ul class="notes">${x.actions.map(a => `<li>${E(a)}</li>`).join('')}</ul>` : ''}`; });
      } catch (e) { out.innerHTML = D.callout(E(e.message), 'err'); }
      b.disabled = false;
    };
  }});
