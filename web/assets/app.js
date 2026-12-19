/* NEXORA HRIS shared UI. Numbers come from the API only. All text escaped. Server enforces every permission; the UI only hides. */
const App = (() => {
  const esc = v => v === null || v === undefined ? '' : String(v).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const fmt = (v, d = 0) => v === null || v === undefined || v === '' ? '' : (typeof v === 'number' ? v.toLocaleString('ko-KR', {maximumFractionDigits: d}) : v);
  /* KRW display (screen only: data, sorting and Excel keep raw won). Missing → '—', real 0 → '0원'.
     full:  5억 5,000만원 · 7,400만원 · 9,000원      short (KPI/charts): 5.50억원 · 7,400만원 · 9,000원      sign: '+' on gains */
  const wonText = (v, {short = false, sign = false} = {}) => {
    if (v === null || v === undefined || v === '' || !Number.isFinite(+v)) return '—';
    const n = Math.round(+v), a = Math.abs(n), s = n < 0 ? '−' : sign && n > 0 ? '+' : '';
    if (a < 1e4) return `${s}${fmt(a)}원`;
    if (short && Math.round(a / 1e4) >= 1e4) return `${s}${(a / 1e8).toLocaleString('ko-KR', {minimumFractionDigits: 2, maximumFractionDigits: 2})}억원`;
    const man = Math.round(a / 1e4), eok = Math.floor(man / 1e4), rest = man % 1e4;
    return eok ? `${s}${fmt(eok)}억${rest ? ` ${fmt(rest)}만` : ''}원` : `${s}${fmt(rest)}만원`;
  };
  // HTML: hover shows the exact amount in won
  const won = (v, opts) => wonText(v, opts) === '—' ? '<span class="blank">—</span>'
    : `<span class="won" title="${esc(`${Math.round(+v) < 0 ? '−' : ''}${fmt(Math.abs(Math.round(+v)))}원`)}">${esc(wonText(v, opts))}</span>`;
  const qs = new URLSearchParams(location.search);
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];

  // ---------------------------------------------------------------- labels (KO default, EN for shell)
  const LANG = localStorage.getItem('nx_lang') === 'en' ? 'en' : 'ko';   // UI preference only, never personal data
  const KO = {
    status: {ACTIVE: '재직', ON_LEAVE: '휴직', TERMINATED: '퇴사', NOT_YET_HIRED: '입사 전', PENDING: '승인 대기', APPLIED: '반영 완료', REJECTED: '반려', FAILED: '실패',
      CANCELLED: '취소', REQUESTED: '신청', ISSUED: '발급', REVOKED: '취소됨', SUPERSEDED: '재발급됨', FINAL: '확정', SCHEDULED: '지급 예정', PAID: '지급 완료', REVIEW: '결재 중', IN_REVIEW: '검토 중', CALIBRATION: '조정',
      DRAFT: '작성 중', PUBLISHED: '게시', VALIDATED: '검증 통과', COMMITTED: '반영 완료', NEW: '신규', UPDATE: '수정', SAME: '동일', ERROR: '오류', UPLOADED: '업로드',
      APPROVED: '휴직 중', RETURNED: '복직', UNKNOWN: '미확인', KNOWN: '확인', PASS: '통과', FAIL: '실패', WARN: '경고', INFO: '정보',
      REGISTERED: '등록', ABANDONED: '포기', COMPLETED: '이수', ENROLLED: '수강 중', DROPPED: '중도 포기', OPEN: '진행', PAID: '지급'},
    req: {HIRE: '입사', TERMINATE: '퇴사', TRANSFER: '인사발령', LEAVE_START: '휴직', LEAVE_RETURN: '복직', COMP_CHANGE: '보상 변경', ORG_REORG: '조직개편', SALARY_ROUND: '연봉조정', TO_OPEN: 'TO 오픈'},
    degree: {Bachelor: '학사', Master: '석사', PhD: '박사'},
    exit: {Voluntary: '자발적 퇴사', Involuntary: '비자발적 퇴사', Contractual: '계약 만료', Other: '기타'},
    exitReason: {'Business needs': '경영상 사유', 'Personal reasons': '개인 사유', 'Career opportunity': '이직', Relocation: '거주지 이전', 'Role mismatch': '직무 부적합'},
    orgType: {EXEC: '경영', GROUP: '그룹', TEAM: '팀'},
    emp: {Regular: '정규직', Contract: '계약직', Intern: '인턴'},
    country: {KR: '한국', US: '미국'},
    patent: {PENDING: '출원', REGISTERED: '등록', ABANDONED: '포기'},
  };
  const L = (group, v) => (KO[group] && KO[group][v]) || v || '';
  const SHELL_EN = {'홈': 'Home', '임직원 관리': 'Employees', '조직 관리': 'Organization', '인사발령 관리': 'Transfers', '입퇴사 관리': 'Joiners & Leavers',
    '근태·휴직 관리': 'Attendance & Leave', '증명서 발급': 'Certificates', '채용 관리': 'Recruiting', '평가 관리': 'Performance', '보상 관리': 'Compensation',
    '특허·논문·연구성과': 'Research Output', '교육·역량 관리': 'Learning & Skills', 'People Analytics': 'People Analytics', 'Workforce Planning': 'Workforce Planning',
    'Excel 일괄 처리': 'Excel Import/Export', '데이터 검증': 'Data Quality', '감사 로그': 'Audit Log', '데이터 및 시스템 관리': 'Data & System',
    '인사 업무': 'Core HR', '인재·연구': 'Talent & R&D', '분석': 'Analytics', '로그아웃': 'Log out', '준비 중': 'soon'};
  const T = s => LANG === 'en' ? (SHELL_EN[s] || s) : s;

  // ---------------------------------------------------------------- API
  let onWrite = null;   // set by the parent window when this page runs inside the Employee 360 modal
  async function api(path, opts = {}) {
    const o = {credentials: 'same-origin', ...opts, headers: {'X-Requested-With': 'nexora', ...(opts.headers || {})}};
    if (o.body && typeof o.body === 'object' && !(o.body instanceof Blob) && !(o.body instanceof ArrayBuffer)) {
      o.body = JSON.stringify(o.body); o.headers['Content-Type'] = 'application/json';
    }
    const r = await fetch(path, o);
    if (r.status === 401) { location.href = '/login.html?next=' + encodeURIComponent(location.pathname + location.search); throw new Error('로그인이 필요합니다'); }
    const ct = r.headers.get('content-type') || '';
    const body = ct.includes('json') ? await r.json() : await r.blob();
    if (r.ok && o.method && o.method !== 'GET' && !path.startsWith('/api/auth/') && onWrite) { try { onWrite(); } catch (e) { /* ignore */ } }
    if (!r.ok) {
      let m = body && body.detail ? (typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)) : String(r.status);
      if (r.status === 403) m = '권한이 없습니다. ' + m.replace(/^permission '([^']+)' required$/, '(필요 권한: $1)');
      const e = new Error(m); e.status = r.status; throw e;
    }
    return body;
  }

  // ---------------------------------------------------------------- navigation (permission based; "soon" = not built yet)
  const NAV = [
    ['Workspace', [['index.html', '홈', null], ['workspace.html', 'HR Workspace', '@ws'], ['calendar.html', 'HR Calendar', null]]],
    ['Core HR', [['employees.html', '임직원 관리', 'directory'], ['org.html', '조직 관리', 'org'], ['corehr.html', '인사발령', 'corehr.request|corehr.approve'],
      ['lifecycle.html', '입퇴사 관리', 'corehr.request|corehr.approve'], ['leave.html', '근태 및 휴직', 'corehr.request'], ['certificates.html', '증명서 발급', 'cert.request|cert.review']]],
    ['Talent & Rewards', [['recruiting.html', '채용 관리', 'recruiting'], ['performance.html', '평가 관리', 'performance.view'], ['compensation.html', '보상 관리', 'comp.request|analytics.comp'],
      ['coming.html?m=learning', '교육 관리', 'directory', 'soon']]],
    ['Analytics', [['summary.html', 'People Analytics', 'analytics'], ['coming.html?m=wfp', 'Workforce Planning', 'analytics', 'soon']]],
    ['Administration', [['data.html', '데이터 관리', 'excel.export|excel.import|quality|audit.view'], ['settings.html', '시스템 설정', 'settings.edit|comp.request'], ['access.html', '권한 관리', 'access.manage']]],
  ];
  // pages grouped under one menu item get a tab strip (sub-navigation) instead of separate menu entries
  const SUBNAV = {
    pa: [['summary.html', '요약', 'analytics'], ['outlook.html', '전망·대응', 'analytics'], ['attrition.html', '퇴사 분석', 'analytics'], ['perfcomp.html', '평가·보상 분석', 'analytics.comp|performance.manage'], ['laborcost.html', '인건비', 'analytics.comp'], ['headcount.html', '인원 목표', 'analytics'], ['analytics.html', '상세 지표', 'analytics'], ['report.html', 'Executive Report', 'analytics']],
    rc: [['recruiting.html', '채용 TO 관리', 'recruiting'], ['recruit_channels.html', '채용 채널 및 비용', 'recruiting'], ['recruit_analytics.html', '채용 분석', 'recruiting']],
    pf: [['performance.html', '평가 목록', 'performance.view'], ['calibration.html', '캘리브레이션', 'performance.view']],
    cp: [['compensation.html', '연봉조정', 'comp.request|analytics.comp'], ['comptrack.html', '연도별 추적', 'analytics.comp']],
    data: [['excel.html', 'Excel 일괄 처리', 'excel.export|excel.import'], ['quality.html', '데이터 검증', 'quality'], ['audit.html', '감사 로그', 'audit.view']],
  };
  // home choice is a view, not a permission: HR Lead and executives share the Executive Dashboard; HR Lead reaches the HR Workspace from the menu
  const execHome = me => (me.roles || []).some(r => r.role === 'HR_LEAD' || r.role === 'EXEC_FINANCE');
  const can = (me, perm) => !perm || (perm === '@ws' ? execHome(me) && me.actions.includes('directory') : perm.split('|').some(p => me.actions.includes(p)));
  const ACTIVE_ALIAS = {'employee.html': 'employees.html', 'hire.html': 'lifecycle.html', 'analytics.html': 'summary.html', 'attrition.html': 'summary.html', 'perfcomp.html': 'summary.html', 'headcount.html': 'summary.html', 'laborcost.html': 'summary.html', 'report.html': 'summary.html', 'email.html': 'summary.html', 'outlook.html': 'summary.html',
    'excel.html': 'data.html', 'quality.html': 'data.html', 'audit.html': 'data.html', 'review.html': 'performance.html', 'calibration.html': 'performance.html', 'compchange.html': 'compensation.html', 'round.html': 'compensation.html', 'comptrack.html': 'compensation.html',
    'to.html': 'recruiting.html', 'recruit_channels.html': 'recruiting.html', 'recruit_analytics.html': 'recruiting.html'};

  let ME = null, META = null;
  // embed=1: the same page rendered inside the Employee 360 modal (no shell). Only honoured inside a same-origin frame.
  const EMBED = qs.get('embed') === '1' && window.parent !== window;
  async function page({title, crumb = [], desc = '', actions = null, render, asOfLabel = false}) {
    // Every app page opts into the design system (tests/test_asset_stamps.py). A page without data-ds is an old copy the browser
    // kept from before assets were served no-cache: with today's scripts it renders unstyled. Reload once so it revalidates.
    if (!document.body.hasAttribute('data-ds') && sessionStorage.getItem('nx_stale_reload') !== location.pathname) {
      sessionStorage.setItem('nx_stale_reload', location.pathname); location.reload(); return;
    }
    try { [ME, META] = await Promise.all([api('/api/me'), api('/api/meta')]); } catch (e) { return; }
    const me = ME, meta = META;
    if (EMBED) return embedPage({title, desc, actions, render, me, meta});
    let here = location.pathname.split('/').pop() || 'index.html';
    if (here === 'coming.html') here += '?m=' + (qs.get('m') || '');
    here = ACTIVE_ALIAS[here] || here;
    const nav = NAV.map(([h, items]) => {
      const links = items.filter(i => can(me, i[2])).map(i => `<a href="${i[0]}" class="${i[0] === here ? 'active' : ''}">${esc(T(i[1]))}${i[3] ? `<span class="soon">${esc(T('준비 중'))}</span>` : ''}</a>`).join('');
      return links ? `${h ? `<h6>${esc(T(h))}</h6>` : ''}${links}` : '';
    }).join('');
    const roleKo = {HR_LEAD: '인사팀장', HR_ADMIN: 'HR 관리자', HR_OPS: 'HR 운영', COMP_HR: '보상 담당', RECRUITER: '채용 담당', MANAGER: '조직장', EXEC_FINANCE: '경영진', EMPLOYEE: '임직원'};
    document.body.innerHTML = `<div class="shell"><nav class="side" id="sidenav" aria-label="주 메뉴"><div class="brand"><span class="mark">N</span><div><b>NEXORA HRIS</b><small>가상 데이터 데모</small></div></div>${nav}</nav>
      <main><div class="topbar"><button class="ds-burger" id="burger" aria-label="메뉴 열기" aria-expanded="false" aria-controls="sidenav"><span></span></button><div class="gsearch" role="search"><input id="gq" placeholder="직원 이름·사번·영문명, 조직 검색" autocomplete="off" aria-label="전역 검색"><div class="gresults" id="gr"></div></div>
      <span class="spacer"></span>${meta.seed_profile === 'synthetic_v2' ? `<span class="profile-badge" title="${esc(meta.source)}">Synthetic V2 데모 DB</span>` : ''}${meta.read_only ? '<span class="profile-badge" title="저장·변경은 로컬 환경에서만 동작합니다">조회 전용</span>' : ''}<span class="demo" title="100% 합성 데이터">DEMO</span>
      <button class="ghost sm" id="lang" title="Language">${LANG === 'en' ? '한국어' : 'EN'}</button>
      <div class="who"><b>${esc(me.display_name)}</b><br>${me.roles.map(r => esc(roleKo[r.role] || r.role)).join(' · ')}</div>
      <button class="sm" id="logout">${esc(T(meta.open_view ? '계정 전환' : '로그아웃'))}</button></div>
      <div class="content"><div class="crumb">${[['index.html', '홈'], ...crumb].map(c => Array.isArray(c) ? `<a href="${c[0]}">${esc(c[1])}</a>` : esc(c)).join(' / ')}</div>
      ${subnav(me, location.pathname.split('/').pop())}
      <div class="phead"><div><h1>${esc(title)}</h1>${desc ? `<div class="desc">${desc}</div>` : ''}</div><div class="acts" id="pacts"></div></div>
      <div id="content"></div></div></main></div><div class="toasts" id="toasts"></div>`;
    document.title = `${title} · NEXORA HRIS`;
    const bur = $('#burger'), setNav = on => { document.body.classList.toggle('nav-open', on); bur.setAttribute('aria-expanded', on); };
    bur.onclick = e => { e.stopPropagation(); setNav(!document.body.classList.contains('nav-open')); };
    document.addEventListener('click', e => { if (document.body.classList.contains('nav-open') && !e.target.closest('nav.side')) setNav(false); });
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && document.body.classList.contains('nav-open')) { setNav(false); bur.focus(); } });
    $('#logout').onclick = async () => { await api('/api/auth/logout', {method: 'POST'}); location.href = '/login.html'; };
    $('#lang').onclick = () => { localStorage.setItem('nx_lang', LANG === 'en' ? 'ko' : 'en'); location.reload(); };
    globalSearch(me);
    if (actions) $('#pacts').innerHTML = actions(me) || '';
    const el = $('#content');
    try { await render(el, {me, meta, asOf: qs.get('as_of') || meta.business_date, today: meta.business_date}); restoreScroll(); }
    catch (e) { el.innerHTML += errorState(e); }
  }
  async function embedPage({title, desc, actions, render, me, meta}) {
    document.body.classList.add('embed');
    document.body.innerHTML = `<div class="content"><div class="phead"><div><h1>${esc(title)}</h1>${desc ? `<div class="desc">${desc}</div>` : ''}</div><div class="acts" id="pacts"></div></div>
      <div id="content"></div></div><div class="toasts" id="toasts"></div>`;
    document.title = title;
    if (actions) $('#pacts').innerHTML = actions(me) || '';
    const el = $('#content');
    try { await render(el, {me, meta, asOf: qs.get('as_of') || meta.business_date, today: meta.business_date}); }
    catch (e) { el.innerHTML += errorState(e); }
    const head = $('.card-head');
    const setH = () => document.documentElement.style.setProperty('--head-h', (head ? head.offsetHeight : 0) + 'px');
    setH(); addEventListener('resize', setH);
    try { window.parent.App && window.parent.App._embedLoaded(location.href, document.title); } catch (e) { /* ignore */ }
  }
  if (EMBED) {
    // links stay inside the modal (one modal, no stacking); new-window links and downloads keep their target
    document.addEventListener('click', e => {
      const a = e.target.closest('a[href]');
      if (!a || a.target === '_blank' || e.defaultPrevented) return;
      const raw = a.getAttribute('href');
      if (raw.startsWith('#') || raw.startsWith('/api/')) return;
      const u = new URL(a.href, location.href);
      if (u.origin !== location.origin || !u.pathname.endsWith('.html')) return;
      e.preventDefault(); u.searchParams.set('embed', '1'); location.href = u.pathname.split('/').pop() + u.search;
    });
    document.addEventListener('keydown', e => {
      if (e.key === 'Escape' && !e.defaultPrevented && !document.querySelector('.modal-bg')) { try { window.parent.App.closeEmployee(); } catch (x) { /* ignore */ } }
    });
  }

  // ---------------------------------------------------------------- Employee 360 modal (list pages). Reuses employee.html in embed mode.
  let EMP = null;
  function openEmployee(id, {asOf = null, tab = null} = {}) {
    const u = new URLSearchParams({id, embed: '1'}); if (asOf) u.set('as_of', asOf); if (tab) u.set('tab', tab);
    if (EMP) { EMP.depth = 0; EMP.frame.src = 'employee.html?' + u; return; }       // never stack: replace the content
    const opener = document.activeElement;
    const bg = document.createElement('div'); bg.className = 'emp-modal-bg';
    bg.innerHTML = `<div class="emp-modal" role="dialog" aria-modal="true" aria-label="인사기록카드"><header>
      <button class="sm" data-back disabled aria-label="이전 화면">← 이전</button><span class="ttl" data-ttl>인사기록카드</span>
      <a class="btn sm" data-newwin target="_blank" rel="noopener" title="새 창에서 열기 (직접 URL)">새 창</a>
      <button class="sm" data-full aria-pressed="false" title="전체 화면">전체 화면</button><button class="sm" data-close aria-label="닫기 (Esc)">닫기 ✕</button></header>
      <iframe title="인사기록카드" src="employee.html?${u}"></iframe></div>`;
    document.body.appendChild(bg); document.body.style.overflow = 'hidden';
    EMP = {bg, frame: $('iframe', bg), opener, depth: 0, changed: false};
    $('[data-close]', bg).onclick = () => closeEmployee();
    bg.addEventListener('mousedown', e => { if (e.target === bg) closeEmployee(); });
    $('[data-full]', bg).onclick = e => { const m = $('.emp-modal', bg); m.classList.toggle('full'); e.currentTarget.setAttribute('aria-pressed', m.classList.contains('full')); };
    $('[data-back]', bg).onclick = () => { if (EMP.depth > 1) { EMP.depth -= 2; EMP.frame.contentWindow.history.back(); } };
    const keep = new URLSearchParams(location.search); keep.set('emp', id); history.replaceState(null, '', '?' + keep);
    setTimeout(() => $('[data-close]', bg).focus());
  }
  function _embedLoaded(href, title) {
    if (!EMP) return;
    EMP.depth += 1;
    const u = new URL(href); u.searchParams.delete('embed');
    $('[data-newwin]', EMP.bg).href = u.pathname.split('/').pop() + u.search;
    $('[data-ttl]', EMP.bg).innerHTML = `<b>${esc(title.split(' · ')[0])}</b>`;
    $('[data-back]', EMP.bg).disabled = EMP.depth <= 1;
    try { const w = EMP.frame.contentWindow; if (w.App) w.App._setOnWrite(() => { if (EMP) EMP.changed = true; }); } catch (e) { /* ignore */ }
  }
  function closeEmployee(force = false) {
    if (!EMP) return;
    let dirty = false;
    try { dirty = EMP.frame.contentWindow.App.hasUnsaved(); } catch (e) { /* ignore */ }
    if (!force && dirty && !confirm('저장하지 않은 입력이 있습니다. 닫을까요?')) return;
    const {bg, opener, changed} = EMP; EMP = null;
    bg.parentNode.removeChild(bg); document.body.style.overflow = '';
    const keep = new URLSearchParams(location.search); keep.delete('emp'); history.replaceState(null, '', keep.toString() ? '?' + keep : location.pathname);
    if (changed) { location.reload(); return; }          // list keeps its filters (URL) and scroll (sessionStorage)
    if (opener && opener.focus) opener.focus();
  }
  if (!EMBED) {
    document.addEventListener('click', e => {
      const a = e.target.closest('a[href]');
      if (!a || e.defaultPrevented || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || a.target === '_blank' || a.dataset.nomodal !== undefined) return;
      const href = a.getAttribute('href');
      if (!/^employee\.html\?/.test(href) || location.pathname.endsWith('/employee.html')) return;
      const u = new URLSearchParams(href.split('?')[1]);
      if (u.get('act')) return;                                   // action deep links open the full page
      e.preventDefault(); openEmployee(u.get('id'), {asOf: u.get('as_of'), tab: u.get('tab')});
    }, true);
    document.addEventListener('keydown', e => {
      if (!EMP) return;
      if (e.key === 'Escape' && !e.defaultPrevented) { e.preventDefault(); closeEmployee(); }
      if (e.key === 'Tab') {                                       // keep focus inside the dialog
        const f = $$('header button:not([disabled]), header a, iframe', EMP.bg);
        const i = f.indexOf(document.activeElement);
        if (i === -1 || (e.shiftKey && i === 0) || (!e.shiftKey && i === f.length - 1)) { e.preventDefault(); (e.shiftKey ? f[f.length - 1] : f[0]).focus(); }
      }
    });
    addEventListener('load', () => { const id = qs.get('emp'); if (id && !location.pathname.endsWith('/employee.html')) setTimeout(() => openEmployee(id), 300); });
  }

  // keep list pages' state (query string + scroll) so "back" from a detail screen returns to the same place. Non-sensitive UI state only.
  addEventListener('pagehide', () => { try { sessionStorage.setItem('nx_scroll:' + location.pathname + location.search, String(scrollY)); } catch (e) { /* ignore */ } });
  function restoreScroll() { const y = +(sessionStorage.getItem('nx_scroll:' + location.pathname + location.search) || 0); if (y) setTimeout(() => scrollTo(0, y), 60); }
  function back(fallback) { if (document.referrer && new URL(document.referrer).origin === location.origin && history.length > 1) history.back(); else location.href = fallback; }
  function subnav(me, file) {
    const g = Object.values(SUBNAV).find(items => items.some(i => i[0] === file));
    if (!g) return '';
    const items = g.filter(i => can(me, i[2]));
    return items.length > 1 ? `<div class="subnav" role="tablist">${items.map(i => `<a role="tab" href="${i[0]}" class="${i[0] === file ? 'on' : ''}">${esc(T(i[1]))}</a>`).join('')}</div>` : '';
  }
  const firstAllowed = (me, group) => (SUBNAV[group].find(i => can(me, i[2])) || [])[0];
  const errorState = e => e.status === 403 ? `<div class="errbox">${esc(e.message)}</div>` : `<div class="errbox">불러오지 못했습니다: ${esc(e.message)} <button class="sm" onclick="location.reload()">다시 시도</button></div>`;

  function globalSearch(me) {
    const inp = $('#gq'), box = $('#gr');
    let t = null, items = [], sel = -1;
    const draw = d => {
      items = [...d.employees.map(e => ({href: `employee.html?id=${encodeURIComponent(e.employee_id)}`, html: `<b>${esc(e.display_name)}</b><span class="sub">${esc(e.name_en || '')} · ${esc(e.employee_id)} · ${esc(e.org_name || '')} ${e.status && e.status !== 'ACTIVE' ? '· ' + esc(L('status', e.status)) : ''}</span>`})),
        ...d.orgs.map(o => ({href: `org.html?focus=${encodeURIComponent(o.org_id)}`, html: `<b>${esc(o.org_name)}</b><span class="sub">${esc(L('orgType', o.org_type))} 조직</span>`}))];
      box.innerHTML = (d.employees.length ? '<h6>임직원</h6>' : '') + items.slice(0, d.employees.length).map((x, i) => `<a href="${x.href}" data-i="${i}">${x.html}</a>`).join('')
        + (d.orgs.length ? '<h6>조직</h6>' : '') + items.slice(d.employees.length).map((x, i) => `<a href="${x.href}" data-i="${i + d.employees.length}">${x.html}</a>`).join('')
        + (!items.length ? '<div class="empty">검색 결과 없음</div>' : '');
      box.classList.add('open'); sel = -1;
    };
    inp.oninput = () => { clearTimeout(t); const q = inp.value.trim(); if (!q) { box.classList.remove('open'); return; }
      t = setTimeout(async () => { try { draw(await api('/api/search?q=' + encodeURIComponent(q))); } catch (e) { /* ignore */ } }, 180); };
    inp.onkeydown = e => {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); sel = Math.max(0, Math.min(items.length - 1, sel + (e.key === 'ArrowDown' ? 1 : -1))); $$('a', box).forEach((a, i) => a.classList.toggle('sel', i === sel)); }
      if (e.key === 'Enter' && items.length) location.href = items[Math.max(sel, 0)].href;
      if (e.key === 'Escape') box.classList.remove('open');
    };
    document.addEventListener('click', e => { if (!e.target.closest('.gsearch')) box.classList.remove('open'); });
  }

  // ---------------------------------------------------------------- simple table (legacy pages)
  // migrated pages: dates, IDs and location codes never wrap (legacy pages keep the old class list)
  const NW = /^(\d{4}-\d{2}(-\d{2})?([ T]\d{2}:\d{2})?|[A-Z]{2,4}[-_]?\d[\w-]*|[A-Z]{2}-[A-Za-z ]+)$/;
  // column options: render(r) | num (right, tabular) | won (KRW via won(); 'short' for the short form; sorting stays on the raw value)
  const cell = (c, r) => c.render ? c.render(r) : c.won ? won(r[c.key], {short: c.won === 'short'}) : esc(c.num ? fmt(r[c.key], c.d) : r[c.key]);
  const tdc = (c, r) => (c.num || c.won ? 'num' : '') + (document.body.dataset.ds && (c.nw || NW.test(String(r[c.key] ?? ''))) ? ' nw' : '');
  function table(cols, rows, {empty = '데이터 없음', onRow = null} = {}) {
    if (!rows || !rows.length) return `<div class="empty">${esc(empty)}</div>`;
    const th = cols.map(c => `<th class="${c.num || c.won ? 'num' : ''}">${esc(c.label ?? c.key)}</th>`).join('');
    const tb = rows.map((r, i) => `<tr${onRow ? ` class="click" data-row="${i}"` : ''}>` + cols.map(c => {
      const v = cell(c, r);
      return `<td class="${tdc(c, r)}">${v === '' || v === null || v === undefined ? '<span class="blank">—</span>' : v}</td>`;
    }).join('') + '</tr>').join('');
    return `<div class="tablewrap"><table><thead><tr>${th}</tr></thead><tbody>${tb}</tbody></table></div>`;
  }

  // ---------------------------------------------------------------- data grid: sort, select, columns, paging
  // keep the first n columns in view while scrolling sideways (offsets measured after render)
  function pin(el, n) {
    const head = $('thead tr', el); if (!head) return;
    const lefts = []; let x = 0;
    [...head.children].slice(0, n).forEach(th => { lefts.push(x); x += th.getBoundingClientRect().width; });
    $$('tr', el).forEach(tr => [...tr.children].slice(0, n).forEach((c, i) => { c.classList.add('fix'); c.classList.toggle('last', i === n - 1); c.style.left = lefts[i] + 'px'; }));
  }
  // ds options (migrated pages only; omitted = legacy output): dense, sticky = number of identity columns kept in view, cards = row -> mobile card html
  function grid(el, {columns, rows, key, selectable = false, onRow = null, pageSize = 50, sort = null, state = null, onState = null, empty = '조건에 맞는 데이터 없음', tools = '', dense = false, sticky = 0, cards = null}) {
    const st = {sort: sort || null, dir: 1, page: 0, size: pageSize, hidden: new Set(columns.filter(c => c.hidden).map(c => c.key)), sel: new Set(), ...(state || {})};
    if (state && state.hidden) st.hidden = new Set(state.hidden);
    function sorted() {
      if (!st.sort) return rows;
      const c = columns.find(x => x.key === st.sort); const get = c && c.sortValue ? c.sortValue : r => r[st.sort];
      return [...rows].sort((a, b) => { const x = get(a), y = get(b); if (x === y) return 0; if (x === null || x === undefined || x === '') return 1; if (y === null || y === undefined || y === '') return -1;
        return (typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y), 'ko')) * st.dir; });
    }
    function draw() {
      const vis = columns.filter(c => !st.hidden.has(c.key));
      const all = sorted(), pages = Math.max(1, Math.ceil(all.length / st.size)); st.page = Math.min(st.page, pages - 1);
      const view = all.slice(st.page * st.size, (st.page + 1) * st.size);
      const allSel = view.length && view.every(r => st.sel.has(r[key]));
      el.innerHTML = `<div class="tablebar"><span>총 <b>${fmt(all.length)}</b>건${selectable ? ` · 선택 <b>${st.sel.size}</b>` : ''}</span>${tools}
        <span class="right"><button class="sm" data-cols>열 선택</button><select data-size aria-label="페이지당 행">${[25, 50, 100].map(n => `<option ${n === st.size ? 'selected' : ''}>${n}</option>`).join('')}</select></span></div>
        ${all.length ? `<div class="tablewrap${dense ? ' ds-dense' : ''}${sticky ? ' ds-sticky' : ''}"><table><thead><tr>${selectable ? `<th class="fix" style="width:36px"><input type="checkbox" data-all ${allSel ? 'checked' : ''} aria-label="현재 페이지 전체 선택"></th>` : ''}
        ${vis.map(c => `<th class="sort ${c.num || c.won ? 'num' : ''}" data-k="${esc(c.key)}">${esc(c.label)}${st.sort === c.key ? `<span class="arr">${st.dir > 0 ? '▲' : '▼'}</span>` : ''}</th>`).join('')}</tr></thead>
        <tbody>${view.map(r => `<tr class="${onRow ? 'click' : ''} ${st.sel.has(r[key]) ? 'selrow' : ''}" data-id="${esc(r[key])}">${selectable ? `<td class="fix"><input type="checkbox" data-sel="${esc(r[key])}" ${st.sel.has(r[key]) ? 'checked' : ''} aria-label="선택"></td>` : ''}
        ${vis.map(c => { const v = cell(c, r); return `<td class="${tdc(c, r)}">${v === '' || v === null || v === undefined ? '<span class="blank">—</span>' : v}</td>`; }).join('')}</tr>`).join('')}</tbody></table></div>
        <div class="pager">${st.page * st.size + 1}–${Math.min((st.page + 1) * st.size, all.length)} / ${fmt(all.length)} <button class="sm" data-p="-1" ${st.page ? '' : 'disabled'}>이전</button><button class="sm" data-p="1" ${st.page < pages - 1 ? '' : 'disabled'}>다음</button></div>`
        : `<div class="empty">${esc(empty)}</div>`}${cards && all.length ? `<div class="ds-cards">${all.map(cards).join('')}</div>` : ''}`;
      if (cards) el.classList.add('has-cards');
      if (sticky) pin(el, sticky + (selectable ? 1 : 0));
      if (st.sort) { const th = $(`th[data-k="${CSS.escape(st.sort)}"]`, el); if (th) th.setAttribute('aria-sort', st.dir > 0 ? 'ascending' : 'descending'); }
      $$('th.sort', el).forEach(th => th.onclick = () => { const k = th.dataset.k; if (st.sort === k) st.dir = -st.dir; else { st.sort = k; st.dir = 1; } emit(); draw(); });
      $$('[data-p]', el).forEach(b => b.onclick = () => { st.page += +b.dataset.p; emit(); draw(); });
      $('[data-size]', el).onchange = e => { st.size = +e.target.value; st.page = 0; emit(); draw(); };
      $$('[data-sel]', el).forEach(c => c.onclick = e => { e.stopPropagation(); c.checked ? st.sel.add(c.dataset.sel) : st.sel.delete(c.dataset.sel); draw(); });
      const a = $('[data-all]', el); if (a) a.onclick = () => { view.forEach(r => a.checked ? st.sel.add(r[key]) : st.sel.delete(r[key])); draw(); };
      if (onRow) $$('tbody tr', el).forEach(tr => tr.onclick = e => { if (e.target.closest('input,button,a')) return; onRow(rows.find(r => String(r[key]) === tr.dataset.id), e); });
      $('[data-cols]', el).onclick = e => {
        e.stopPropagation(); const m = document.createElement('div'); m.className = 'colmenu';
        m.innerHTML = columns.map(c => `<label><input type="checkbox" data-c="${esc(c.key)}" ${st.hidden.has(c.key) ? '' : 'checked'} ${c.fixed ? 'disabled' : ''}>${esc(c.label)}</label>`).join('');
        const r = e.target.getBoundingClientRect(); m.style.top = (r.bottom + scrollY + 4) + 'px'; m.style.left = Math.max(8, r.right + scrollX - 200) + 'px'; document.body.appendChild(m);
        $$('[data-c]', m).forEach(x => x.onchange = () => { x.checked ? st.hidden.delete(x.dataset.c) : st.hidden.add(x.dataset.c); emit(); draw(); });
        setTimeout(() => document.addEventListener('click', function off(ev) { if (!m.contains(ev.target)) { m.remove(); document.removeEventListener('click', off); } }));
      };
    }
    const emit = () => onState && onState({sort: st.sort, dir: st.dir, page: st.page, size: st.size, hidden: [...st.hidden]});
    draw();
    return {selected: () => [...st.sel], clear: () => { st.sel.clear(); draw(); }, redraw: draw};
  }

  // ---------------------------------------------------------------- status tags
  const TONE = {ACTIVE: 't-ok', ON_LEAVE: 't-info', TERMINATED: 't-mute', PENDING: 't-warn', APPLIED: 't-ok', REJECTED: 't-mute', FAILED: 't-bad', REQUESTED: 't-warn',
    ISSUED: 't-ok', REVOKED: 't-bad', SUPERSEDED: 't-mute', FINAL: 't-ok', IN_REVIEW: 't-warn', CALIBRATION: 't-info', DRAFT: 't-mute', PUBLISHED: 't-ok',
    VALIDATED: 't-ok', COMMITTED: 't-ok', NEW: 't-info', UPDATE: 't-warn', SAME: 't-mute', ERROR: 't-bad', UNKNOWN: 't-warn', KNOWN: 't-ok', PASS: 't-ok',
    FAIL: 't-bad', WARN: 't-warn', INFO: 't-info', APPROVED: 't-info', RETURNED: 't-mute', REGISTERED: 't-ok', NOT_YET_HIRED: 't-mute', COMPLETED: 't-ok'};
  const tag = (v, map = {}) => `<span class="tag ${map[v] || 't-mute'}">${esc(v)}</span>`;
  const statusTag = v => v ? `<span class="tag ${TONE[v] || 't-mute'}">${esc(L('status', v))}</span>` : '';
  const dev = (obj, label = '검증 정보 (원천 ID)') => `<details class="dev"><summary>${esc(label)}</summary><div class="devbody">${esc(typeof obj === 'string' ? obj : JSON.stringify(obj, null, 1))}</div></details>`;

  // ---------------------------------------------------------------- forms, modal, toast
  const form = el => Object.fromEntries([...new FormData(el)].filter(([, v]) => v !== '').map(([k, v]) => [k, v]));
  function fields(specs, values = {}) {
    return specs.map(s => {
      const v = values[s.name] ?? s.value ?? '';
      const req = s.required ? ' <span class="req">*</span>' : '';
      let input;
      if (s.type === 'select') input = `<select name="${s.name}" ${s.required ? 'required' : ''}>${s.blank !== false ? `<option value="">${esc(s.blank || '선택')}</option>` : ''}${(s.options || []).map(o => { const [ov, ol] = Array.isArray(o) ? o : [o, o]; return `<option value="${esc(ov)}" ${String(ov) === String(v) ? 'selected' : ''}>${esc(ol)}</option>`; }).join('')}</select>`;
      else if (s.type === 'textarea') input = `<textarea name="${s.name}" rows="3" ${s.required ? 'required' : ''}>${esc(v)}</textarea>`;
      else if (s.type === 'employee' || s.type === 'org') input = `<div class="picker" data-picker="${s.type}" data-name="${s.name}" ${s.scope ? `data-scope="${esc(s.scope)}"` : ''}><input type="text" data-label placeholder="${s.type === 'employee' ? '이름·사번 검색' : '조직명 검색'}" value="${esc(s.display || '')}" autocomplete="off"><input type="hidden" name="${s.name}" value="${esc(v)}"><div class="opts"></div></div>`;
      else input = `<input name="${s.name}" type="${s.type || 'text'}" value="${esc(v)}" ${s.required ? 'required' : ''} ${s.min !== undefined ? `min="${s.min}"` : ''} ${s.placeholder ? `placeholder="${esc(s.placeholder)}"` : ''}>`;
      if (s.disabled) input = input.replace(/^<(input|select|textarea)/, '<$1 disabled');
      return `<label class="field ${s.full ? 'full' : ''}${s.span2 ? ' span2' : ''}" data-f="${s.name}"><span class="flabel">${esc(s.label)}${req}</span>${input}${s.hint ? `<span class="hint">${esc(s.hint)}</span>` : ''}<span class="ferr"></span></label>`;
    }).join('');
  }
  function read(container, {radios = false} = {}) {
    const out = {};
    $$('input[name],select[name],textarea[name]', container).forEach(i => {
      if (radios && i.type === 'radio') { if (i.checked) out[i.name] = i.value; else if (!(i.name in out)) out[i.name] = ''; return; }
      if (i.type === 'checkbox') out[i.name] = i.checked; else out[i.name] = i.value.trim(); });
    return out;
  }
  function checkRequired(container) {
    let ok = true;
    $$('[required]', container).forEach(i => { const f = i.closest('.field'); if (!i.value.trim()) { ok = false; f && f.classList.add('invalid'); f && ($('.ferr', f).textContent = '필수 입력'); } });
    $$('.picker', container).forEach(p => { const f = p.closest('.field'); if (f && f.querySelector('.req') && !$('input[type=hidden]', p).value) { ok = false; f.classList.add('invalid'); $('.ferr', f).textContent = '목록에서 선택'; } });
    return ok;
  }
  const clearErrors = c => $$('.field', c).forEach(f => { f.classList.remove('invalid'); const e = $('.ferr', f); if (e) e.textContent = ''; });

  function modal({title, body, wide = false, okLabel = '저장', onOk = null, cancelLabel = '취소', footNote = ''}) {
    const prev = document.activeElement;
    const bg = document.createElement('div'); bg.className = 'modal-bg';
    bg.innerHTML = `<div class="modal ${wide ? 'wide' : ''}" role="dialog" aria-modal="true" aria-label="${esc(title)}"><header><h2>${esc(title)}</h2><button class="ghost x" data-x aria-label="닫기">✕</button></header>
      <div class="body">${body}<div class="mmsg"></div></div><footer><span class="left">${footNote}</span><button data-x>${esc(cancelLabel)}</button>${onOk ? `<button class="primary" data-ok>${esc(okLabel)}</button>` : ''}</footer></div>`;
    document.body.appendChild(bg);
    let dirty = false; bg.addEventListener('input', () => { dirty = true; });
    bg._dirty = () => dirty && !!onOk;
    const close = (force = false) => { if (!force && dirty && onOk && !confirm('저장하지 않은 입력이 있습니다. 닫을까요?')) return; bg.remove(); prev && prev.focus && prev.focus(); };
    $$('[data-x]', bg).forEach(b => b.onclick = () => close());
    bg.addEventListener('keydown', e => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); } });
    const m = {el: bg, body: $('.body', bg), close, msg: (html) => { $('.mmsg', bg).innerHTML = html; }};
    if (onOk) $('[data-ok]', bg).onclick = async () => {
      const b = $('[data-ok]', bg); clearErrors(bg); m.msg('');
      if (!checkRequired(bg)) return;
      b.disabled = true; const t = b.textContent; b.textContent = '처리 중…';
      try { const done = await onOk(m); if (done !== false) close(true); }
      catch (e) { m.msg(`<div class="errbox">${esc(e.message)}</div>`); }
      finally { b.disabled = false; b.textContent = t; }
    };
    attachPickers(bg);
    setTimeout(() => { const f = $('input:not([type=hidden]),select,textarea', $('.body', bg)); (f || $('[data-x]', bg)).focus(); });
    return m;
  }
  function toast(msg, bad = false) {
    const t = document.createElement('div'); t.className = 'toast' + (bad ? ' bad' : ''); t.textContent = msg; t.setAttribute('role', 'status');
    ($('#toasts') || document.body).appendChild(t); setTimeout(() => t.remove(), 4200);
  }

  // ---------------------------------------------------------------- pickers (no typing of codes)
  let ORGS = null;
  async function orgList(asOf) { if (!ORGS || asOf) ORGS = await api('/api/orgs' + (asOf ? '?as_of=' + asOf : '')); return ORGS; }
  function attachPickers(root) {
    $$('.picker', root).forEach(p => {
      if (p.dataset.ready) return; p.dataset.ready = '1';
      const lab = $('[data-label]', p), hid = $('input[type=hidden]', p), box = $('.opts', p);
      let t = null, items = [];
      const show = list => { items = list; box.innerHTML = list.length ? list.map((x, i) => `<div data-i="${i}">${esc(x.label)}<small>${esc(x.sub || '')}</small></div>`).join('') : '<div class="muted">결과 없음</div>'; box.classList.add('open');
        $$('[data-i]', box).forEach(d => d.onmousedown = e => { e.preventDefault(); const x = items[+d.dataset.i]; hid.value = x.value; lab.value = x.label; box.classList.remove('open'); hid.dispatchEvent(new Event('change', {bubbles: true})); }); };
      lab.oninput = () => { hid.value = ''; clearTimeout(t); const q = lab.value.trim();
        t = setTimeout(async () => {
          if (p.dataset.picker === 'org') { const os = await orgList(); show(os.filter(o => !q || (o.org_name + ' ' + o.org_id).toLowerCase().includes(q.toLowerCase())).slice(0, 30).map(o => ({value: o.org_id, label: o.org_name, sub: L('orgType', o.org_type)}))); }
          else if (q) { const r = await api('/api/search?q=' + encodeURIComponent(q)); show(r.employees.map(e => ({value: e.employee_id, label: e.display_name, sub: `${e.employee_id} · ${e.org_name || ''}${e.status && e.status !== 'ACTIVE' ? ' · ' + L('status', e.status) : ''}`}))); }
        }, 150); };
      lab.onfocus = () => { if (p.dataset.picker === 'org') lab.oninput(); };
      lab.onblur = () => setTimeout(() => box.classList.remove('open'), 120);
    });
  }

  // ---------------------------------------------------------------- approval list (shared by 인사발령 / 입퇴사 / 조직 / 휴직)
  async function requests(el, {types = null, me, title = '결재함', onChange = null, statusDefault = 'PENDING'}) {
    el.innerHTML = `<div class="ph"><h2>${esc(title)}</h2><div class="acts"><select data-st aria-label="상태"><option value="PENDING">승인 대기</option><option value="">전체</option><option value="APPLIED">반영 완료</option><option value="REJECTED">반려</option><option value="FAILED">실패</option></select></div></div><div data-list></div>`;
    $('[data-st]', el).value = statusDefault;
    const canApprove = me.actions.includes('corehr.approve');
    async function load() {
      const st = $('[data-st]', el).value;
      let rows = await api('/api/corehr/requests' + (st ? '?status=' + st : ''));
      if (types) rows = rows.filter(r => types.includes(r.type));
      $('[data-list]', el).innerHTML = table([
        {key: 'type', label: '구분', render: r => esc(L('req', r.type))},
        {key: 'summary', label: '내용', render: r => `${r.employee_id ? `<a href="employee.html?id=${esc(r.employee_id)}">${esc(r.employee_name || r.employee_id)}</a> · ` : ''}${esc(r.summary)}${r.result_employee_id ? ` → <a href="employee.html?id=${esc(r.result_employee_id)}">인사기록카드</a>` : ''}${r.error ? `<div class="err">${esc(r.error)}</div>` : ''}`},
        {key: 'status', label: '상태', render: r => statusTag(r.status)},
        {key: 'requested_at', label: '요청', render: r => `${esc(r.requested_by.replace('U-', '').toLowerCase())}<br><span class="src">${esc((r.requested_at || '').slice(0, 16).replace('T', ' '))}</span>`},
        {key: 'decided_by', label: '결정', render: r => r.decided_by ? `${esc(r.decided_by.replace('U-', '').toLowerCase())}${r.decision_reason ? `<br><span class="src">${esc(r.decision_reason)}</span>` : ''}` : ''},
        {key: 'x', label: '', render: r => r.status === 'PENDING' ? (r.requested_by === me.user_id ? '<span class="src">본인 요청 — 다른 승인자 필요</span>' : canApprove || (['COMP_CHANGE', 'SALARY_ROUND'].includes(r.type) && me.actions.includes('comp.request')) ? `<button class="sm primary" data-a="1" data-id="${esc(r.request_id)}">승인·반영</button> <button class="sm" data-a="0" data-id="${esc(r.request_id)}">반려</button>` : '<span class="src">승인 권한 없음</span>') : ''},
      ], rows, {empty: st === 'PENDING' ? '대기 중인 요청이 없습니다' : '요청 없음'});
      $$('[data-a]', el).forEach(b => b.onclick = async () => {
        const approve = b.dataset.a === '1';
        if (approve) {
          if (!confirm('승인하면 바로 반영됩니다. 진행할까요?')) return;
          try { await api(`/api/corehr/requests/${b.dataset.id}/decision`, {method: 'POST', body: {approve: true}}); toast('승인·반영 완료'); }
          catch (e) { toast(e.message, true); }
          load(); onChange && onChange();
        } else {
          modal({title: '반려', body: `<div class="form">${fields([{name: 'reason', label: '반려 사유', type: 'textarea', required: true, full: true}])}</div>`, okLabel: '반려',
            onOk: async m => { await api(`/api/corehr/requests/${b.dataset.id}/decision`, {method: 'POST', body: {approve: false, reason: read(m.body).reason}}); toast('반려됨'); load(); onChange && onChange(); }});
        }
      });
    }
    $('[data-st]', el).onchange = load;
    await load();
    return {reload: load};
  }

  // ---------------------------------------------------------------- impact preview (dry run on the server, rolled back)
  const ACTION_KO = {HIRE: '입사 등록', TERMINATE: '고용 종료', CLOSE_ON_EXIT: '이력 구간 종료', TRANSFER: '발령 생성', COMP_CHANGE: '보상 이력 추가', LEAVE_START: '휴직 등록',
    LEAVE_RETURN: '복직 처리', ORG_CREATE: '조직 신설', ORG_VERSION: '조직 버전 변경', ORG_CLOSE: '조직 폐지', LEADER_START: '조직장 시작', LEADER_END: '조직장 종료',
    TO_OPEN: 'TO 오픈', REQ_OPEN: '채용 건 오픈', ROUND_APPLY: '연봉조정 반영'};
  const ENTITY_KO = {assignments: '소속·발령', org_leadership: '조직장(직책)', compensation_history: '보상', work_location_history: '근무지', employment_spells: '고용 구간',
    employees: '직원', organization_versions: '조직', organizations: '조직', leave_records: '휴직', to_groups: '채용 TO', requisitions: '채용 건', salary_rounds: '연봉조정'};
  function impactHtml(pv) {
    if (!pv.ok) return `<div class="errbox"><b>반영할 수 없습니다.</b> ${esc(pv.error)}</div>`;
    const who = c => { const r = c.after || c.before || {}; return [r.display_name || r.org_name || r.name_ko, r.employee_id && !r.display_name ? r.employee_id : '', r.effective_date || r.valid_from || r.hire_date].filter(Boolean).join(' · '); };
    const rows = pv.changes.map(c => ({what: ACTION_KO[c.action] || c.action, ent: ENTITY_KO[c.entity] || c.entity, id: c.entity_id,
      detail: c.after && c.after.valid_to !== undefined && Object.keys(c.after).length === 1 ? `종료일 ${c.after.valid_to} (기존 ${c.before && c.before.valid_to ? c.before.valid_to : '종료일 없음'})` : who(c)}));
    return `<div class="okmsg">검증 통과 — 승인 시 아래 변경이 한 번에 반영됩니다.</div>` + table([{key: 'what', label: '변경'}, {key: 'ent', label: '대상'}, {key: 'detail', label: '내용'}], rows)
      + dev(pv.changes, '변경 상세 (원천 레코드)');
  }


  // ---------------------------------------------------------------- design system v2 components (pages with <body data-ds="2">)
  // Values passed as html are inserted as-is (callers escape); labels are escaped here.
  const GRADES = ['S', 'A', 'B', 'C', 'D'];
  const DATA = ['#257DE0', '#F47230', '#00B894', '#6A4CE2', '#EE7FAC', '#008A17'];
  const pctOf = (n, t) => t ? Math.round(n / t * 1000) / 10 : 0;
  const ds = {
    grade: (g, {draft = false} = {}) => g ? `<span class="ds-grade ds-g-${esc(g)}${draft ? ' draft' : ''}" title="${draft ? '진행 중' : '확정'} 등급 ${esc(g)}">${esc(g)}</span>` : '<span class="blank">—</span>',
    gradeChange: (a, b) => `<span class="ds-gchange">${ds.grade(a)}<span aria-hidden="true">→</span><span class="sr">에서</span>${ds.grade(b)}</span>`,
    // items: [{label, n, grade?, color?}] — legend always carries label + count + share, colour is secondary
    dist(items, {total = null, label = '분포'} = {}) {
      const sum = total ?? items.reduce((a, i) => a + (i.n || 0), 0);
      const st = (i, k) => i.grade ? `--g:var(--ds-grade-${i.grade.toLowerCase()})` : `--c:${i.color || DATA[k % DATA.length]}`;
      return `<div class="ds-dist" role="img" aria-label="${esc(label)}: ${items.map(i => `${esc(i.label)} ${i.n || 0}`).join(', ')}">
        <div class="bar">${items.map((i, k) => i.n ? `<i style="flex:${i.n};${st(i, k)}" title="${esc(i.label)} ${fmt(i.n)} (${pctOf(i.n, sum)}%)"></i>` : '').join('')}</div>
        <div class="leg">${items.map((i, k) => `<span><i class="sw" style="${st(i, k)}"></i>${esc(i.label)} <b>${fmt(i.n || 0)}</b>${sum ? ` ${pctOf(i.n || 0, sum)}%` : ''}</span>`).join('')}</div></div>`;
    },
    gradeDist: (counts, opt) => ds.dist(GRADES.map(g => ({label: g, n: counts[g] || 0, grade: g})), {label: '등급 분포', ...opt}),
    meter: (pct, label = '') => { const p = Math.max(0, Math.min(100, +pct || 0)); return `<div class="ds-meter" role="meter" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${p}" aria-label="${esc(label)}"><i style="width:${p}%"></i></div>`; },
    // cards: [{label, value(html), unit?, sub(html)?, href?, meter?}]
    stats: (cards, {n = null} = {}) => `<div class="ds-stats" style="--n:${n || cards.length}">${cards.map(c => {
      const t = c.href ? 'a' : 'div';
      return `<${t} class="ds-stat"${c.href ? ` href="${esc(c.href)}"` : ''}><span>${esc(c.label)}</span><b>${c.value ?? '—'}${c.unit ? `<small>${esc(c.unit)}</small>` : ''}</b>${c.meter !== undefined && c.meter !== null ? ds.meter(c.meter, c.label) : ''}${c.sub ? `<em>${c.sub}</em>` : ''}</${t}>`; }).join('')}</div>`,
    sec: (title, {sub = '', acts = ''} = {}) => `<div class="ds-sec"><h2>${esc(title)}</h2>${sub ? `<small>${esc(sub)}</small>` : ''}${acts ? `<div class="acts">${acts}</div>` : ''}</div>`,
    callout: (html, tone = '') => `<div class="ds-callout ${tone}" role="${tone === 'err' ? 'alert' : 'note'}"><span>${html}</span></div>`,
    empty: t => `<div class="ds-empty">${esc(t)}</div>`,
    filterbar: (inner, acts = '') => `<div class="ds-filterbar" role="search">${inner}${acts ? `<div class="acts">${acts}</div>` : ''}</div>`,
    seg: (name, options, value) => `<div class="ds-seg" role="radiogroup">${options.map(o => { const [v, l] = Array.isArray(o) ? o : [o, o];
      return `<label><input type="radio" name="${esc(name)}" value="${esc(v)}" ${String(v) === String(value) ? 'checked' : ''}><span>${esc(l)}</span></label>`; }).join('')}</div>`,
    // options: [{value, label, sub?}]
    choices: (name, options, value, {cols = 2} = {}) => `<div class="ds-choices" role="radiogroup" style="--cols:${cols}">${options.map(o =>
      `<label class="ds-choice"><input type="radio" name="${esc(name)}" value="${esc(o.value)}" ${String(o.value) === String(value) ? 'checked' : ''}><span><b>${esc(o.label)}</b>${o.sub ? `<small>${esc(o.sub)}</small>` : ''}</span></label>`).join('')}</div>`,
    // N-column field grid; per-field hints move to one list under the grid so every control lines up
    fgrid: (specs, values = {}, {cols = 4} = {}) => { const h = specs.filter(s => s.hint);
      return `<div class="ds-fgrid" style="--cols:${cols}">${fields(specs, values)}</div>${h.length ? `<ul class="ds-hints">${h.map(s => `<li><b>${esc(s.label)}</b> · ${esc(s.hint)}</li>`).join('')}</ul>` : ''}`; },
    actbar: (right, left = '') => `<div class="ds-actbar">${left ? `<span class="left">${left}</span>` : ''}${right}</div>`,
    // items: [{act, label, disabled?, hint?}] — caller binds [data-act]
    menu: (label, items) => `<details class="ds-menu"><summary>${esc(label)}</summary><div role="menu">${items.map(i => `<button type="button" role="menuitem" data-act="${esc(i.act)}" ${i.disabled ? 'disabled' : ''}>${esc(i.label)}</button>${i.hint ? `<small>${esc(i.hint)}</small>` : ''}`).join('')}</div></details>`,
    DATA, GRADES,
  };
  document.addEventListener('click', e => $$('details.ds-menu[open]').forEach(d => { if (!d.contains(e.target) || e.target.closest('[role=menuitem]')) d.open = false; }));
  // HR Calendar group colours (calendar.html + home 주요 일정); label text always shown, colour is secondary
  const CAL_COLORS = {lifecycle: '#22252A', leave: '#245D99', recruiting: '#C99A06', review: '#6B4FA0', comp: '#176B4D',
    visa: '#B42318', research: '#8C929B', transfer: '#875500', org: '#A1467E', action: '#E0A800'};
  function chart(el, option) {
    if (!window.echarts) { el.innerHTML = '<div class="muted">차트 라이브러리 미로드 — 아래 표 참조</div>'; return; }
    const c = echarts.init(el); c.setOption({color: document.body.dataset.ds ? DATA : ['#22252A', '#C99A06', '#245D99', '#176B4D', '#B42318', '#8C929B'],
      textStyle: {fontFamily: 'Pretendard, Malgun Gothic, sans-serif'}, grid: {left: 8, right: 16, top: 28, bottom: 36, containLabel: true}, tooltip: {trigger: 'axis'}, ...option});
    addEventListener('resize', () => c.resize());
  }
  const initials = n => (n || '?').replace(/^가상직원\s*/, '').replace(/^Synthetic Employee\s*/, '').slice(-2);
  new MutationObserver(() => document.querySelectorAll('.kpi b:not(.long)').forEach(b => { if (b.textContent.trim().length > 7) b.classList.add('long'); }))
    .observe(document.documentElement, {childList: true, subtree: true});
  const hasUnsaved = () => $$('.modal-bg').some(b => b._dirty && b._dirty());
  return {openEmployee, closeEmployee, _embedLoaded, hasUnsaved, _setOnWrite: fn => { onWrite = fn; }, EMBED, firstAllowed, back, api, page, table, grid, esc, fmt, won, wonText, tag, statusTag, form, fields, read, modal, toast, attachPickers, orgList, requests, impactHtml, chart, ds, pin, execHome, CAL_COLORS, qs, L, KO, dev, $, $$, initials, errorState, T};
})();
window.App = App;   // same-origin Employee 360 modal: the framed card reaches the parent's App (const globals are not window properties)
