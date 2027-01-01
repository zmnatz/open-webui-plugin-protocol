// Shared by index.html and widget.html: the cards, and asking Open-WebUI's page to apply one.
(() => {
  const app = parent.parent; // the page sits in a wrapper frame inside the app
  const waiting = new Map();
  let sequence = 0;
  let busy = false;

  addEventListener('message', (event) => {
    const reply = event.source === app && event.data?.themeGalleryReply;
    const done = reply && waiting.get(reply.id);
    if (!done) return;
    waiting.delete(reply.id);
    done(reply.error);
  });

  const ask = (action, theme) =>
    new Promise((resolve, reject) => {
      const id = ++sequence;
      // Longer than the app page's own limit; without its script, nothing answers at all.
      const timer = setTimeout(() => {
        waiting.delete(id);
        reject(new Error('No answer. Reload Open WebUI, then try again.'));
      }, 70000);
      waiting.set(id, (error) => {
        clearTimeout(timer);
        error ? reject(new Error(error)) : resolve();
      });
      app.postMessage({ themeGallery: { id, action, theme } }, '*');
    });

  const say = (text, undo) => {
    document.getElementById('status').textContent = text;
    document.getElementById('undo').hidden = !undo;
    document.body.classList.toggle('talking', !!text);
  };

  const mark = (attribute, card) => {
    for (const other of document.querySelectorAll(`.card[${attribute}]`)) other.removeAttribute(attribute);
    card?.setAttribute(attribute, 'true');
  };

  const run = async (action, theme, card) => {
    if (busy) return;
    busy = true;
    mark('aria-busy', card);
    say(action === 'undo' ? 'Undoing…' : `Applying ${theme.name}…`);
    try {
      await ask(action, theme?.id);
      mark('aria-current', card);
      say(action === 'undo' ? 'Your previous theme is back' : theme.name, action !== 'undo');
    } catch (error) {
      say(error.message);
    }
    mark('aria-busy', null);
    busy = false;
  };

  // A small drawing of Open WebUI in the theme's colors, as Theme Designer Pro makes its grays
  // and accents from a hue, a chroma and a lightness.
  const paint = (theme, preview) => {
    const dark = document.documentElement.dataset.theme === 'dark';
    const { h, c, l } = theme[dark ? 'dark' : 'light'];
    const gray = (lightness) =>
      `oklch(${Math.min(0.98, Math.max(0, lightness + (l - 20) / 100))} ${c / 1000} ${h})`;
    const chroma = c ? Math.min(0.18, Math.max(0.06, c / 250)) : 0;
    const accent = (shift) => `oklch(${dark ? 0.74 : 0.56} ${chroma} ${(h + shift + 360) % 360})`;
    const colors = {
      page: gray(dark ? 0.2 : 0.98),
      side: gray(dark ? 0.16 : 0.94),
      line: gray(dark ? 0.32 : 0.85),
      accent: accent(0),
      accent2: accent(40),
    };
    for (const [name, value] of Object.entries(colors)) preview.style.setProperty(`--${name}`, value);
  };

  // Theme Designer Pro's own picture of the theme in this mode, over the drawing. Without one, or
  // when it does not load, the drawing stays.
  const picture = (theme, preview) => {
    const { card } = theme[document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light'];
    const shown = preview.querySelector('img');
    if ((shown?.src ?? '') === (card ?? '')) return;
    shown?.remove();
    if (!card) return;
    const image = Object.assign(document.createElement('img'), { alt: '', loading: 'lazy', referrerPolicy: 'no-referrer' });
    image.addEventListener('error', () => image.remove());
    image.src = card;
    preview.append(image);
  };

  let cards = [];
  const paintAll = () =>
    cards.forEach(({ theme, preview }) => {
      paint(theme, preview);
      picture(theme, preview);
    });

  const show = (themes) => {
    const current = document.querySelector('.card[aria-current]')?.dataset.id;
    cards = themes.map((theme) => {
      const card = document.createElement('button');
      card.type = 'button';
      card.className = 'card';
      card.title = theme.description;
      card.dataset.id = theme.id;
      if (theme.id === current) card.setAttribute('aria-current', 'true');
      const preview = document.createElement('div');
      preview.className = theme.animated ? 'preview animated' : 'preview';
      for (const part of ['side', 'bubble', 'text', 'text', 'input'])
        preview.append(Object.assign(document.createElement('i'), { className: part }));
      const name = document.createElement('span');
      name.textContent = theme.name;
      card.append(preview, name);
      card.addEventListener('click', () => run('apply', theme, card));
      return { theme, card, preview };
    });
    paintAll();
    document.getElementById('gallery').replaceChildren(...cards.map(({ card }) => card));
    dispatchEvent(new Event('gallery:shown'));
  };

  // The function saves these after each sync (plugin_artifact_state).
  openwebui.watch('themes', (themes) => themes && show(themes));
  openwebui.watch('error', (error) => error && !cards.length && say(error));
  addEventListener('openwebui:contextchange', paintAll);
  document.getElementById('undo').addEventListener('click', () => run('undo'));

  window.gallery = {
    filter(matches) {
      for (const { theme, card } of cards) card.hidden = !matches(theme);
    },
  };
})();
