// Tab Middle Close: middle-click a tab in the tab bar to close it.
// This file is the body of a script, not a whole one: owpp wraps it in its own function (strict mode, with a
// try/catch). It is not Python.
if (window.__owuiTabMiddleClose) return;
window.__owuiTabMiddleClose = true;

// The tab bar renders each tab as <div data-panel-tab="<id>"> that holds the <button role="tab"> and, for a tab
// that can be closed, a trailing <button type="button"> with an x icon. The main chat tab has no such button and no
// aria-keyshortcuts, so it is left alone. Clicking that real button runs the app's own closeTab(), so the
// "unsaved changes" and "stop this terminal" prompts still appear.
function closeButtonOf(tab) {
  var label = tab.querySelector('[role="tab"]');
  if (!label || !label.hasAttribute('aria-keyshortcuts')) return null;
  var last = tab.lastElementChild;
  return last && last.tagName === 'BUTTON' && last.type === 'button' && last.querySelector('svg') ? last : null;
}

function tabOf(event) {
  var target = event.target;
  return target instanceof Element ? target.closest('[data-panel-tab]') : null;
}

// A middle press would start autoscroll on Windows and Linux, and paste on X11. Stop that on a tab we handle.
document.addEventListener('mousedown', function (event) {
  if (event.button !== 1) return;
  var tab = tabOf(event);
  if (tab && closeButtonOf(tab)) event.preventDefault();
}, true);

// auxclick is the event a middle button release fires (click never fires for it).
document.addEventListener('auxclick', function (event) {
  if (event.button !== 1) return;
  var tab = tabOf(event);
  var button = tab && closeButtonOf(tab);
  if (!button) return;
  event.preventDefault();
  event.stopPropagation();
  button.click();
}, true);
