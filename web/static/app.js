// Tintalle web interface
//
// Notes:
// - The browser window keeps no state of its own; the full state
//   is contained in the python server. The server pushes the full state
//   on every change (and optionally once in a while), and the page re-renders
//   from that. This allows for multiple browser windows on different devices
//   to interact with the server without conflicts.
// - Interaction in the other direction (browser to server, e.g. picking a
//   scene) is sent via POST requests.
//
// What this page expects from the server (web/server.py):
//
//   GET /api/events   Server-Sent Events stream; every message is
//                     'data: <state as JSON>\n\n', with the state as below.
//   GET /api/state    (optional) the same state, once, as plain JSON.
//
//   The state is a JSON object of this form:
//     {
//       "wleds": [                          // all devices in the device config
//         {"name": "bulb1", "host": "127.0.0.1",
//          "http_port": 8080, "udp_port": 21324, "ddp_port": 4048,
//          "valid": {"http": 1, "udp": 0, "ddp": -1}},  // validity per port:
//         ...                               //   1 = valid, 0 = invalid, -1 = not tested;
//       ],                                  //   "valid": null (or left out) = none tested
//       "scenes": ["evening", "rgb", "on", "off"],  // available scene names
//       "scene": "evening",                 // last scene that was set, or null
//       "error": null,                      // or {"message": "...", "time": <unix time>}
//       "device_config": "config.yaml",     // where the devices came from ("scan" after a scan)
//       "busy": null                        // action that is running: "refresh", "load", "scan", or null
//     }
//
//   POST requests answer with status 200 and {"ok": true, "message": "<optional>"}
//   if they worked, or another status with {"ok": false, "error": "<why>"} if not.
//   The message or error is shown on the page for a few seconds.
//
//   POST /api/scene   body: {"name": "<scene name>"}
//   POST /api/refresh rerun the validity check of the current devices
//   POST /api/load    body: {"file": "<name from /api/device-configs>"}
//   POST /api/scan    find devices on the network and use those
//
//   GET /api/device-configs  {"files": ["a.yaml", ...], "current": "a.yaml"}
//   GET /api/connect  {"url": "http://..." or null, "qr": true/false}
//   GET /api/qr.svg   QR code image of that url

const $ = (id) => document.getElementById(id);

let lastErrorTime = null; // time of the last error that was shown
let sceneNames = null;    // scene names currently in the drop-down (to rebuild it only on change)

// ------------------------------------------------------------------ //
// Helpers
// ------------------------------------------------------------------ //

let toastTimer = null;
function toast(message) {
  // Display a short message for a limited amount of time.
  const el = $('toast');
  el.textContent = message;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 4000);
}

async function post(path, body = {}) {
  // Make a POST request to the server.
  // Shows the message or error from the server, if it sends one.
  // Returns whether it worked.
  try {
    const response = await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    let data = {};
    try { data = await response.json(); } catch (err) { /* no JSON in the answer */ }
    if (!response.ok) toast(data.error ? `Failed: ${data.error}` : 'Command failed');
    else if (data.message) toast(data.message);
    return response.ok;
  } catch (err) {
    toast('Could not reach Tintalle');
    return false;
  }
}

// Shortcut to make an element with a class and (optionally) text.
// Text is set with textContent (not innerHTML) so names can't inject markup.
function el(tag, className, text = null) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== null) element.textContent = text;
  return element;
}

// Light bulb icon, shown in front of every device.
const BULB_SVG = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 18h6M10 21h4"/><path d="M12 3a6 6 0 0 0-3.5 10.9c.6.4 1 1.1 1 1.9V16h5v-.2c0-.8.4-1.5 1-1.9A6 6 0 0 0 12 3z"/></svg>';

// Validity badges, shown after every port number.
// Keys are the values the server sends: 1 = valid, 0 = invalid, -1 = not tested.
const VALIDITY = {
  '1':  { cls: 'ok',      label: 'valid',      svg: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>' },
  '0':  { cls: 'bad',     label: 'invalid',    svg: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 7l10 10M17 7L7 17"/></svg>' },
  '-1': { cls: 'unknown', label: 'not tested', svg: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9.2 9a3 3 0 1 1 4 2.8c-.8.3-1.2 1-1.2 1.8v.4"/><path d="M12 17.5v.01"/></svg>' },
};

function makeBadge(value) {
  // Small round icon: green check, red X, or orange question mark.
  // Anything unexpected (or missing) is shown as "not tested".
  const info = VALIDITY[String(value)] ?? VALIDITY['-1'];
  const badge = el('span', `badge ${info.cls}`);
  badge.innerHTML = info.svg; // fixed icon, no data in here
  badge.title = info.label;
  badge.setAttribute('role', 'img');
  badge.setAttribute('aria-label', info.label);
  return badge;
}

function makeDevice(wled) {
  // Make one row in the device list: name, address, and ports with their validity.
  const li = el('li', 'item');
  const bulb = el('div', 'bulb');
  bulb.innerHTML = BULB_SVG; // fixed icon, no data in here
  const text = el('div', 'text');
  text.append(el('div', 'name', wled.name), el('div', 'host', wled.host));
  const ports = el('div', 'ports');
  const valid = wled.valid ?? {}; // null or missing: nothing tested
  for (const [label, key, validKey] of [['HTTP', 'http_port', 'http'], ['UDP', 'udp_port', 'udp'], ['DDP', 'ddp_port', 'ddp']]) {
    if (wled[key] == null) continue; // skip ports the server does not send
    const port = el('span', 'port', label);
    port.append(el('b', null, String(wled[key])), makeBadge(valid[validKey]));
    ports.append(port);
  }
  text.append(ports);
  li.append(bulb, text);
  return li;
}

// ------------------------------------------------------------------ //
// Rendering
// ------------------------------------------------------------------ //

function render(state) {
  // Main entry point for rendering the full page from a given state.
  renderDevices(state.wleds || [], state.device_config ?? null);
  renderActions(state.busy ?? null);
  renderScenes(state.scenes || [], state.scene ?? null, state.busy ?? null);

  // error notifications
  // (only errors that are new, or recent when the page is just opened)
  if (state.error && state.error.time !== lastErrorTime) {
    if (lastErrorTime !== null || Date.now() / 1000 - state.error.time < 10) toast(state.error.message);
    lastErrorTime = state.error.time;
  }
}

function renderDevices(wleds, source) {
  const list = $('device-list');
  list.replaceChildren();
  if (wleds.length === 0) list.append(el('li', 'hint', 'No devices found.'));
  for (const wled of wleds) list.append(makeDevice(wled));
  // number of devices, and where they came from
  let count = wleds.length === 1 ? '1 device' : `${wleds.length} devices`;
  if (source === 'scan') count += ' · from scan';
  else if (source) count += ` · ${source}`;
  $('device-count').textContent = count;
}

// Text on the button of the action that is running.
const BUSY_LABELS = { refresh: 'Checking…', load: 'Loading…', scan: 'Scanning…' };

function renderActions(busy) {
  // While an action runs (started from any browser), all three buttons
  // are disabled, and the one that runs shows what it is doing.
  for (const [id, action] of [['btn-refresh', 'refresh'], ['btn-load', 'load'], ['btn-scan', 'scan']]) {
    const button = $(id);
    button.disabled = busy !== null;
    button.classList.toggle('running', busy === action);
    button.textContent = busy === action ? BUSY_LABELS[action] : button.dataset.label;
  }
  $('device-list').classList.toggle('busy', busy !== null);
}

function renderScenes(scenes, current, busy) {
  const select = $('scene-select');

  // rebuild the options only when the list of scenes changes
  // (rebuilding while the drop-down is open would close it)
  const key = JSON.stringify(scenes);
  if (key !== sceneNames) {
    sceneNames = key;
    select.replaceChildren();
    // placeholder, shown as long as no scene has been set
    const placeholder = new Option('Choose a scene…', '');
    placeholder.disabled = true;
    select.append(placeholder);
    for (const name of scenes) select.append(new Option(name, name));
  }

  // show the scene that is currently set (the same in every browser window)
  select.value = current !== null && scenes.includes(current) ? current : '';
  // (also disabled while an action runs, e.g. a scan or setting a scene)
  select.disabled = scenes.length === 0 || busy !== null;

  const status = $('scene-status');
  status.replaceChildren();
  if (scenes.length === 0) status.textContent = 'No scenes available.';
  else if (busy === 'scene') status.textContent = 'Setting scene…';
  else if (current === null) status.textContent = 'No scene set yet.';
  else { status.append('Current scene: ', el('b', null, current)); }
}

// ------------------------------------------------------------------ //
// Live updates from the server
// ------------------------------------------------------------------ //

function connect() {
  const events = new EventSource('/api/events');
  events.onopen = () => { $('offline').hidden = true; };
  events.onerror = () => { $('offline').hidden = false; }; // EventSource reconnects by itself
  events.onmessage = (message) => render(JSON.parse(message.data));
}

// ------------------------------------------------------------------ //
// Scenes
// ------------------------------------------------------------------ //

// A scene is set as soon as it is picked in the drop-down.
// The drop-down then shows the new scene once the server confirms it
// (through the event stream), so every window stays in sync.
async function setScene(name) {
  if (!name) return;
  await post('/api/scene', { name });
}

// ------------------------------------------------------------------ //
// Device actions: refresh, load, scan
// ------------------------------------------------------------------ //

// The buttons are disabled right away on a click, so they can't be pressed twice;
// after that, the "busy" field of the server state decides (see renderActions).
// These requests only answer once the action is done, which can take some seconds.
function disableActions() {
  for (const id of ['btn-refresh', 'btn-load', 'btn-scan']) $(id).disabled = true;
}

function refreshDevices() {
  disableActions();
  post('/api/refresh');
}

function scanDevices() {
  disableActions();
  post('/api/scan');
}

// The list of config files is fetched each time the dialog opens,
// so files added in the meantime show up too.
async function openLoad() {
  const list = $('load-list');
  list.replaceChildren(el('p', 'hint', 'Loading…'));
  $('load-dialog').hidden = false;
  let info;
  try {
    info = await (await fetch('/api/device-configs')).json();
  } catch (err) {
    list.replaceChildren(el('p', 'hint', 'Could not reach Tintalle.'));
    return;
  }
  list.replaceChildren();
  if (info.files.length === 0) list.append(el('p', 'hint', 'No config files in configs/devices.'));
  for (const file of info.files) {
    const button = el('button', 'menu-btn', file);
    button.type = 'button';
    if (file === info.current) {
      button.classList.add('current');
      button.append(el('span', 'sub', 'loaded now'));
    }
    button.addEventListener('click', () => loadConfig(file));
    list.append(button);
  }
}

function closeLoad() { $('load-dialog').hidden = true; }

function loadConfig(file) {
  closeLoad();
  disableActions();
  post('/api/load', { file });
}

// ------------------------------------------------------------------ //
// Connecting other devices
// ------------------------------------------------------------------ //

// Ask the server whether other devices can connect, and if so,
// show the button that opens the QR code.
async function setupConnect() {
  try {
    const info = await (await fetch('/api/connect')).json();
    if (!info.url) return; // server only listens on this machine
    $('connect-url').textContent = info.url;
    if (info.qr) $('connect-qr').src = '/api/qr.svg';
    else $('connect-qr').hidden = true;
    $('btn-connect').hidden = false;
  } catch (err) { /* not essential, ignore */ }
}

function openConnect() { $('connect-dialog').hidden = false; }
function closeConnect() { $('connect-dialog').hidden = true; }

// ------------------------------------------------------------------ //
// Wiring
// ------------------------------------------------------------------ //

$('scene-select').addEventListener('change', (e) => setScene(e.target.value));

$('btn-refresh').addEventListener('click', refreshDevices);
$('btn-scan').addEventListener('click', scanDevices);
$('btn-load').addEventListener('click', openLoad);
$('load-cancel').addEventListener('click', closeLoad);
$('load-dialog').addEventListener('click', (e) => { if (e.target === e.currentTarget) closeLoad(); });

$('btn-connect').addEventListener('click', openConnect);
$('connect-close').addEventListener('click', closeConnect);
// clicking next to the dialog also closes it
$('connect-dialog').addEventListener('click', (e) => { if (e.target === e.currentTarget) closeConnect(); });

// Escape closes an open pop-up
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape') return;
  if (!$('connect-dialog').hidden) closeConnect();
  if (!$('load-dialog').hidden) closeLoad();
});

// ------------------------------------------------------------------ //
// One tab per browser
// ------------------------------------------------------------------ //

// When Tintalle is started again while it is already running, it opens a new
// tab. That new tab tells older Tintalle tabs in the same browser to close,
// so only one remains (same as in Tinuviel).
function setupSingleTab() {
  try {
    const channel = new BroadcastChannel('tintalle-tabs');
    channel.onmessage = (message) => { if (message.data === 'new-tab') window.close(); };
    channel.postMessage('new-tab'); // not received by this tab itself
  } catch (err) { /* very old browser, ignore */ }
}

setupSingleTab();
connect();
setupConnect();
