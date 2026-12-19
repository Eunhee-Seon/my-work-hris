/* 주간 Executive Report 이메일 (HR Lead): preview of a frozen run as each recipient would see it, recipients, schedule, dry-run log.
   No real sending: the transport is decided later and runs from a company server/cron. Mail bodies carry aggregates only. */
App.page({title: '주간 보고서 이메일', crumb: [['summary.html', 'People Analytics'], ['report.html', 'Executive Report'], '이메일'],
  desc: '보고서 스냅샷을 이메일로 보낼 때의 미리보기와 수신자·일정·발송 기록입니다. 지금은 발송 기록(dry-run)만 남기고 실제로 보내지 않습니다',
  render: async (el) => {
    const E = App.esc, D = App.ds;
    const [list, st] = await Promise.all([App.api('/api/reports/exec/runs'), App.api('/api/reports/exec/email/settings')]);
    let run = App.qs.get('run') || (list.runs[0] && list.runs[0].run_id);
    const active = st.recipients.filter(r => r.active);
    el.innerHTML = D.callout(`발송 방식: <b>${E(st.sender)}</b> — ${E(st.sender_note)}. 수신자마다 권한에 맞는 내용만 들어갑니다 (보상 분석 권한이 없거나 사용자 계정이 없는 주소에는 인건비 제외). 개인 이름·급여는 넣지 않습니다.`, 'info')
      + `<div class="ds-filterbar"><label class="grow">보고서<select id="run">${list.runs.map(r => `<option value="${E(r.run_id)}" ${r.run_id === run ? 'selected' : ''}>${E(r.as_of_date)} · ${E(r.run_id)}</option>`).join('') || '<option value="">보고서 없음 — Executive Report에서 먼저 만드세요</option>'}</select></label>
        <label>미리보기 대상<select id="who"><option value="">나 (현재 계정)</option>${active.map(r => `<option value="${r.recipient_id}">${E(r.display_name || r.email)}</option>`).join('')}</select></label>
        <div class="acts"><button class="primary" id="dry" ${run && active.length ? '' : 'disabled'}>발송 기록 남기기 (dry-run)</button></div></div>
      <div class="em-wrap"><div class="panel">${D.sec('이메일 미리보기', {sub: '보고서 스냅샷과 같은 수치'})}<iframe id="pv" title="이메일 미리보기" style="width:100%;height:820px;border:1px solid var(--ds-border);border-radius:8px;background:#F7F8FA"></iframe></div>
        <div><div class="panel">${D.sec('수신자', {sub: `활성 ${active.length}명`})}
            ${App.table([{key: 'who', label: '수신자', render: r => r.display_name ? `${E(r.display_name)} <span class="muted">계정</span>` : `${E(r.email)} <span class="muted">주소</span>`},
              {key: 'valid_from', label: '시작'}, {key: 'active', label: '상태', render: r => r.active ? '<span class="tag t-ok">활성</span>' : `<span class="tag t-mute">중지 ${E(r.valid_to || '')}</span>`},
              {key: 'x', label: '', render: r => r.active ? `<button class="sm ghost" data-off="${r.recipient_id}">중지</button>` : ''}], st.recipients, {empty: '수신자 없음'})}
            <form id="add" class="ds-filterbar" style="margin-top:12px"><label class="grow">계정 (PA 권한 보유자)<select name="user_id"><option value="">선택 안 함</option>${st.eligible_users.map(u => `<option value="${E(u.user_id)}">${E(u.display_name)}</option>`).join('')}</select></label>
              <label class="grow">또는 이메일 주소<input name="email" type="email" placeholder="name@company.example"></label><button class="primary">추가</button></form></div>
          <div class="panel">${D.sec('발송 일정')}
            <form id="sch" class="ds-filterbar"><label>요일<select name="weekday">${st.weekdays.map((w, i) => `<option value="${i}" ${st.schedule && st.schedule.weekday === i ? 'selected' : ''}>${w}요일</option>`).join('')}</select></label>
              <label>시각<input name="hhmm" value="${E((st.schedule && st.schedule.hhmm) || '08:30')}" pattern="[0-2][0-9]:[0-5][0-9]" style="width:80px"></label>
              <label>시간대<input name="tz" value="${E((st.schedule && st.schedule.tz) || 'Asia/Seoul')}" style="width:120px"></label>
              <label style="flex-direction:row;align-items:center;gap:6px"><input type="checkbox" name="enabled" ${st.schedule && st.schedule.enabled ? 'checked' : ''}>사용</label><button class="primary">저장</button></form>
            <div class="hint">${st.schedule ? `현재: 매주 ${st.weekdays[st.schedule.weekday]}요일 ${E(st.schedule.hhmm)} (${E(st.schedule.tz)}) · ${st.schedule.enabled ? '사용' : '사용 안 함'}` : '아직 일정 없음'}. 회사 서버의 예약 작업이 이 설정을 읽어 실행합니다 (조회 전용 데모에서는 실행되지 않음).</div></div>
          <div class="panel">${D.sec('이 보고서의 발송 기록')}<div id="log"></div><div class="hint">같은 보고서·같은 수신자에게는 한 번만 기록됩니다 (중복 발송 방지).</div></div></div></div>`;
    const pv = document.getElementById('pv');
    async function preview() {
      if (!run) { pv.srcdoc = '<p style="font-family:sans-serif;padding:16px">보고서가 없습니다.</p>'; return; }
      const who = document.getElementById('who').value;
      const r = await fetch(`/api/reports/exec/runs/${encodeURIComponent(run)}/email${who ? '?recipient_id=' + who : ''}`, {credentials: 'same-origin'});
      pv.srcdoc = await r.text();
      const lg = await App.api(`/api/reports/exec/runs/${encodeURIComponent(run)}/log`);
      document.getElementById('log').innerHTML = App.table([{key: 'recipient', label: '수신자'}, {key: 'status', label: '상태', render: x => `<span class="tag t-info">${E(x.status)}</span>`}, {key: 'sent_at', label: '기록 시각', render: x => E(x.sent_at.replace('T', ' ').slice(0, 19))}], lg, {empty: '기록 없음'});
    }
    document.getElementById('run').onchange = e => { run = e.target.value; history.replaceState(null, '', '?run=' + encodeURIComponent(run)); preview(); };
    document.getElementById('who').onchange = preview;
    document.getElementById('dry').onclick = async () => { const r = await App.api(`/api/reports/exec/runs/${encodeURIComponent(run)}/send?dry_run=1`, {method: 'POST'});
      App.toast(`dry-run 기록 ${r.logged}건${r.skipped_already_logged ? ` · 이미 기록된 ${r.skipped_already_logged}건 건너뜀` : ''}`); preview(); };
    document.getElementById('add').onsubmit = async e => { e.preventDefault(); const v = App.form(e.target);
      await App.api('/api/reports/exec/email/recipients', {method: 'POST', body: {user_id: v.user_id || null, email: v.email || null}}); location.reload(); };
    document.getElementById('sch').onsubmit = async e => { e.preventDefault(); const f = e.target;
      await App.api('/api/reports/exec/email/schedule', {method: 'PUT', body: {weekday: +f.weekday.value, hhmm: f.hhmm.value, tz: f.tz.value, enabled: f.enabled.checked}}); App.toast('저장했습니다'); location.reload(); };
    el.querySelectorAll('[data-off]').forEach(b => b.onclick = async () => { await App.api(`/api/reports/exec/email/recipients/${b.dataset.off}/deactivate`, {method: 'POST'}); location.reload(); });
    await preview();
  }});
