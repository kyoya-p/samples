// 🤖[AI 生成 (Claude)] ChromeDoodle ページロック用の先行リスナー (document_start で実行)。
// ページ側スクリプトより先に window のキャプチャ段階へ登録し、ChromeDoodle 表示中のイベントを content.js のロック処理へ渡す。
// 非表示中は handler が null のため何もしない。
(function () {
  if (window.__CHROME_DOODLE_EARLY_LOCK__) return;
  const TYPES = ['keydown', 'keyup', 'keypress',
    'mousedown', 'mouseup', 'mousemove', 'mouseover', 'mouseout', 'mouseenter', 'mouseleave',
    'click', 'dblclick', 'auxclick', 'contextmenu',
    'pointerdown', 'pointerup', 'pointermove', 'pointercancel', 'pointerover', 'pointerout', 'pointerenter', 'pointerleave',
    'pointerrawupdate', 'gotpointercapture', 'lostpointercapture',
    'wheel', 'mousewheel', 'touchstart', 'touchmove', 'touchend', 'touchcancel',
    'dragstart', 'drag', 'dragend', 'dragenter', 'dragleave', 'dragover', 'drop',
    'beforeinput', 'input', 'change', 'compositionstart', 'compositionupdate', 'compositionend',
    'selectstart', 'selectionchange', 'focusin', 'focusout', 'focus', 'blur',
    'paste', 'copy', 'cut'];
  const state = { types: TYPES, handler: null };
  window.__CHROME_DOODLE_EARLY_LOCK__ = state;
  for (const type of TYPES) {
    window.addEventListener(type, e => { if (state.handler) state.handler(e); }, { capture: true, passive: false });
  }
})();
