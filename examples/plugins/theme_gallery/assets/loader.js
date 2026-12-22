// Theme Gallery, in Open-WebUI's own page: applies the theme picked in the gallery artifact.
// Only an id crosses over from the artifact. What it stands for comes from this plugin's route.
if (window.__owuiThemeGallery) return;
window.__owuiThemeGallery = true;

var CFG = __CONFIG__;
var TIMEOUT = 45000;
var busy = false;
var last = null; // the theme applied last in this tab, for Undo

// The page sits in a wrapper frame (ArtifactFrame.svelte) whose srcdoc has the page's address, and
// that address is a token that names the artifact. Any other sandboxed page can post here too.
function fromGallery(source) {
  var frames = document.querySelectorAll('iframe[srcdoc]');
  for (var i = 0; i < frames.length; i++) {
    var wrapper = frames[i].contentWindow;
    if (!wrapper || !source || source === wrapper || source.parent !== wrapper) continue;
    var token = /\/api\/v1\/artifacts\/view\/[\w-]+\.([\w-]+)\.[\w-]+\//.exec(frames[i].srcdoc);
    if (!token) return false;
    try {
      return JSON.parse(atob(token[1].replace(/-/g, '+').replace(/_/g, '/'))).artifact === CFG.artifact;
    } catch (e) {
      return false;
    }
  }
  return false;
}

// Theme Designer Pro's designer, out of sight, does the work: the same handshake as its chat cards.
function designer(theme, action) {
  return new Promise(function (resolve, reject) {
    var frame = document.createElement('iframe');
    frame.setAttribute('aria-hidden', 'true');
    frame.tabIndex = -1;
    frame.style.cssText = 'position:absolute;width:1px;height:1px;left:-9999px;top:0;border:0;opacity:0';
    var timer = setTimeout(function () {
      finish(new Error('Theme Designer Pro did not answer. Try again.'));
    }, TIMEOUT);
    function finish(error) {
      clearTimeout(timer);
      window.removeEventListener('message', onMessage);
      frame.remove();
      if (error) reject(error);
      else resolve();
    }
    function onMessage(e) {
      var m = e.data;
      if (e.source !== frame.contentWindow || !m || m.tdpChatTheme !== theme.sha) return;
      if (m.status === 'ready')
        frame.contentWindow.postMessage(
          { tdpChatTheme: theme.sha, action: action, theme: theme.theme },
          location.origin
        );
      else if (m.status === 'error') finish(new Error(m.message || 'The theme could not be applied.'));
      else finish();
    }
    window.addEventListener('message', onMessage);
    // A function that is off, or personal themes turned off, answers with a page that says so.
    frame.addEventListener('load', function () {
      try {
        var doc = frame.contentDocument;
        if (!doc || doc.getElementById('theme-designer-container')) return;
        var text = ((doc.body && doc.body.innerText) || '').trim().replace(/^\{"error":\s*"|"\}$/g, '');
        finish(new Error(text && text.length < 300 ? text : 'Theme Designer Pro could not open.'));
      } catch (err) {}
    });
    frame.src = theme.designer;
    document.body.appendChild(frame);
  });
}

async function run(request) {
  if (request.action === 'undo') {
    if (!last) throw new Error('There is nothing to undo in this tab.');
    await designer(last, 'undo');
    last = null;
    return;
  }
  var response = await fetch(CFG.api + '/themes/' + encodeURIComponent(String(request.theme)));
  var body = await response.json().catch(function () { return null; });
  if (!response.ok) throw new Error((body && body.detail) || 'The theme could not be loaded.');
  await designer(body, 'apply');
  last = body;
}

window.addEventListener('message', function (e) {
  var request = e.data && e.data.themeGallery;
  if (!request || (request.action !== 'apply' && request.action !== 'undo') || !fromGallery(e.source)) return;
  function reply(error) {
    // The page has no origin to name. The reply holds nothing private.
    try { e.source.postMessage({ themeGalleryReply: { id: request.id, error: error || null } }, '*'); } catch (x) {}
  }
  if (busy) return reply('Another theme is being applied.');
  busy = true;
  run(request)
    .then(function () { reply(); }, function (error) { reply(error.message || String(error)); })
    .then(function () { busy = false; });
});
