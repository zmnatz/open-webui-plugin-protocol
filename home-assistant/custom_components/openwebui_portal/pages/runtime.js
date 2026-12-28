(() => {
  const listeners = [];
  let states = {}, updated = 0;

  const words = value => {
    const text = String(value);
    if (/^\d{4}-\d\d-\d\d[T ]\d\d:\d\d/.test(text)) {
      const date = new Date(text);
      if (!isNaN(date)) return date.toLocaleString([], { weekday: 'short', hour: 'numeric', minute: '2-digit' });
    }
    if (!/^[a-z][a-z_-]*$/.test(text)) return text;
    const spaced = text.replace(/[_-]/g, ' ');
    return spaced[0].toUpperCase() + spaced.slice(1);
  };

  function render() {
    for (const element of document.querySelectorAll('[data-entity]')) {
      const item = states[element.dataset.entity];
      const attribute = element.dataset.attribute;
      const value = !item ? 'unavailable' : attribute ? item.attributes[attribute] ?? '' : item.state;
      element.dataset.state = value;
      // Elements with children are containers styled through data-state.
      if (!element.childElementCount) {
        const text = item && !attribute ? item.text : words(value);
        if (element.textContent !== text) element.textContent = text;
      }
    }
    for (const listener of listeners) listener(states);
  }

  function age() {
    const stale = updated && Date.now() - updated > 200000;
    let badge = document.getElementById('ha-stale');
    if (stale && !badge) {
      badge = document.createElement('div');
      badge.id = 'ha-stale';
      badge.style.cssText = 'position:fixed;bottom:0;left:0;right:0;z-index:2147483647;padding:8px;' +
        'background:#b3261e;color:#fff;text-align:center;font:600 20px system-ui,sans-serif';
      document.body.append(badge);
    }
    if (!stale) badge?.remove();
    else badge.textContent = 'Not live. Last update ' +
      new Date(updated).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  }

  function receive(data) {
    if (!data?.states) return;
    for (const item of Object.values(data.states)) if (item) item.text = item.text ?? words(item.state);
    states = data.states;
    // The display's own clock may be wrong, so correct by the server's age once.
    updated = first ? Date.parse(data.updated) || Date.now() : Date.now();
    first = false;
    if (document.readyState !== 'loading') { render(); age(); }
  }
  let first = true;

  window.ha = {
    get states() { return states; },
    words,
    onUpdate(listener) {
      listeners.push(listener);
      if (Object.keys(states).length && document.readyState !== 'loading') listener(states);
    }
  };
  if (window.portal) portal.ondata = receive;
  addEventListener('DOMContentLoaded', () => { if (updated) { render(); age(); } });
  setInterval(age, 10000);
})();
