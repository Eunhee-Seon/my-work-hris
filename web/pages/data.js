/* 데이터 관리: entry point of the Administration > data group -> first sub-page the user may open (Excel / 검증 / 감사 로그). */
(async () => {
  try { const me = await App.api('/api/me'); location.replace(App.firstAllowed(me, 'data') || 'index.html'); }
  catch (e) { location.replace('login.html'); }
})();
