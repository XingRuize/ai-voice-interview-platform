/** Browser entry point. This is the only front-end module with startup effects. */

import {adminLogin} from './admin/controller.mjs';
import {checkHealth} from './core/ui.mjs';
import {createDemoSession, home} from './interview/controller.mjs';
import {app, serviceBadge} from './state.mjs';


export function startApplication() {
  document.querySelector('#brandButton').onclick = home;
  document.querySelector('#adminEntry').onclick = adminLogin;
  if (location.protocol === 'file:') {
    serviceBadge.textContent = '打开方式不正确';
    serviceBadge.className = 'status-pill bad';
    app.innerHTML = '<section class="completion"><div class="completion-mark">!</div><h1>请从启动程序进入平台</h1><p>不要直接双击 public/index.html。请双击“一键启动语音访谈.bat”，然后使用浏览器打开 http://127.0.0.1:8765。</p></section>';
    return;
  }
  checkHealth();
  const params = new URLSearchParams(location.search);
  if (params.get('demo') === '1') createDemoSession();
  else home();
}


if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', startApplication, {once: true});
} else {
  startApplication();
}
