App.page({title: '인사 전망 · 사전 대응', crumb: [['summary.html', 'People Analytics'], ['outlook.html', '전망·대응']],
  desc: 'HRIS 집계와 확정된 일정으로 계산한 13개 점검 항목 · 실제값, 확정 일정, 통계적 예측, 가정 시뮬레이션을 구분해 표시',
  render: async (el) => {
    const E = App.esc, F = App.fmt, D = App.ds, V = OutlookView;
    const o = await App.api('/api/analytics/outlook');
    const by = s => o.cards.filter(c => c.section === s);
    const va = o.validation;
    el.innerHTML = `${D.callout(`기준일 ${E(o.as_of)} · ${E(o.data_note)} · ${o.notes.map(E).join(' · ')}`, 'info')}
      ${D.callout(`${V.legend()}<br><span class="muted">${o.rules.map(E).join(' · ')}</span>`)}
      <div class="panel" id="ol-ai-box">${D.sec('AI 해석 (Google Gemini)', {sub: '카드의 집계값만 보냄 · 이름·사번 없음 · 숫자는 카드와 대조'})}
        ${o.ai_available ? `<button class="primary" id="ol-ai">AI 해석·대응 제안 받기</button> <span class="hint">수십 초 걸릴 수 있음 · 결과는 저장하지 않음</span><div id="ol-ai-out"></div>`
          : '<div class="hint">서버에 API 키가 없어 꺼져 있습니다. 아래 카드의 권장 대응은 규칙 기반 문구입니다.</div>'}</div>
      ${Object.keys(V.SEC).map(s => `${D.sec(V.SEC[s], {sub: `${by(s).length}개`})}<div class="ds-findings">${by(s).map(c => V.card(c)).join('') || D.empty('해당 항목 없음')}</div>`).join('')}
      <div class="panel">${D.sec('분석 불가 · 추가로 필요한 데이터', {sub: '데이터가 없으면 숫자를 만들지 않음'})}
        ${App.table([{key: 'card', label: '항목'}, {key: 'reason', label: '분석하지 않은 이유'}, {key: 'need', label: '필요한 데이터'}], o.gaps, {empty: '없음'})}</div>
      <div class="panel">${D.sec('예측 검증', {sub: '저장된 예측 vs 실제'})}
        ${D.stats([{label: '저장된 예측', value: F(va.logged), unit: '건'}, {label: '목표일이 지난 예측', value: F(va.due), unit: '건'},
          {label: '전사 추세 예측 평균 오차', value: va.mae_company && va.mae_company.TREND !== null && va.mae_company.TREND !== undefined ? F(va.mae_company.TREND, 1) : '—', unit: '명'},
          {label: '다음 검증 가능일', value: E(va.next_due || '—')}], {n: 4})}
        <div class="hint">${E(va.note)}${va.as_of_dates && va.as_of_dates.length ? ` · 예측 기준일: ${va.as_of_dates.map(E).join(', ')}` : ''}</div>
        ${va.rows.length ? App.table([{key: 'as_of', label: '예측 기준일'}, {key: 'scope', label: '범위'}, {key: 'horizon', label: '개월', num: 1}, {key: 'target_date', label: '목표일'},
          {key: 'method', label: '방법', render: r => r.method === 'TREND' ? '추세 (예측)' : '확정 일정만'}, {key: 'forecast', label: '예측', num: 1, d: 1},
          {key: 'actual', label: '실제', num: 1}, {key: 'error', label: '오차 (실제−예측)', num: 1, d: 1}, {key: 'in_range', label: '범위 안', render: r => r.in_range === null ? '—' : r.in_range ? '예' : '아니오'}], va.rows)
          : D.empty('아직 목표일이 지난 예측이 없음 — 주간 Executive Report를 만들 때마다 기록됨')}</div>`;
    const b = document.getElementById('ol-ai');
    if (b) b.onclick = async () => {
      const out = document.getElementById('ol-ai-out');
      b.disabled = true; out.innerHTML = D.empty('AI가 카드를 해석하는 중…');
      try {
        const r = await App.api('/api/analytics/outlook/ai', {method: 'POST', body: {}});
        const bad = x => x.length ? ` <span class="tag t-warn" title="카드 값에서 찾지 못한 숫자">수치 확인 필요: ${x.map(E).join(', ')}</span>` : '';
        out.innerHTML = `<div class="ins-out"><div class="ins-badge">AI 생성 · 검토 필요 · ${E(r.model)} · ${E(r.generated_at.slice(0, 16).replace('T', ' '))}</div>
          <p>${E(r.summary)}${bad(r.summary_unverified)}</p>${r.caveats.length ? `<ul class="notes">${r.caveats.map(x => `<li>${E(x)}</li>`).join('')}</ul>` : ''}</div>`;
        r.items.forEach(x => { const s = document.querySelector(`[data-ai="${CSS.escape(x.id)}"]`); if (!s) return;
          s.hidden = false; s.innerHTML = `<div class="ins-badge">AI 생성 · 검토 필요</div><div>${E(x.interpretation)}${bad(x.unverified_numbers)}</div>
            ${x.actions.length ? `<ul class="notes">${x.actions.map(a => `<li>${E(a)}</li>`).join('')}</ul>` : ''}`; });
      } catch (e) { out.innerHTML = D.callout(E(e.message), 'err'); }
      b.disabled = false;
    };
  }});
