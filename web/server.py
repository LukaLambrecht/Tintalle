# Web server for the Tintalle WLED controller
#
# A small HTTP server that serves a web page
# and exposes the player through a simple JSON API.
# The following types of requests are currently supported:
#
#   GET  /                 fetch the basic web page (/static/index.html)
#   GET  /static/<file>    fetch the css/js files used by the page
#   GET  /api/state        fetch full player state as JSON


# import external modules
import io
import os
import errno
import random
import sys
import json
import time
import fcntl
import socket
import tempfile
import threading
import webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

# optional: QR codes for connecting other devices
try: import segno
except ImportError: segno = None

# import local modules
thisdir = os.path.dirname(os.path.abspath(__file__))
topdir = os.path.abspath(os.path.join(thisdir, '..'))
sys.path.append(topdir)
from python.controller import Controller
from python.scenes import Scenes


STATIC_DIR = os.path.join(thisdir, 'static')
CONTENT_TYPES = {
    '.html': 'text/html; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.js': 'text/javascript; charset=utf-8',
    '.svg': 'image/svg+xml',
    '.png': 'image/png',
}


class TintalleWebApp(object):
    '''
    Holds the controller and scenes,
    and offers the actions the web page can trigger.
    '''

    def __init__(self, device_config, scene_configs):

        # set up the controller and scenes.
        # note: same setup as the CLI.
        self.controller = Controller.from_device_config(device_config)
        self.wled_names = list(self.controller.wleds.keys())
        _ = self.controller.check_valid()
        self.scenes = Scenes.from_yaml(scene_configs, wled_names=self.wled_names)
        self.scene_names = list(self.scenes.scenes.keys())

        # commands can arrive simultaneously from several browsers;
        # handle them one at a time
        self._command_lock = threading.Lock()

        # condition used to wake up the event streams as soon as something changes
        self._changed = threading.Condition()
        self.closing = False

        # remember the last error, so the page can show it
        self.last_error = None

        # address other devices can use to connect (set in run_server;
        # stays None if the server only listens on this machine)
        self.remote_url = None

    def _on_error(self, message):
        self.last_error = {'message': f'{message}', 'time': time.time()}
        self.notify()

    # ------------------------------------------------------------------ #
    # Change notification for the event streams
    # ------------------------------------------------------------------ #
    def notify(self):
        with self._changed:
            self._changed.notify_all()

    def wait_for_change(self, timeout):
        with self._changed:
            self._changed.wait(timeout)

    # ------------------------------------------------------------------ #
    # State
    # ------------------------------------------------------------------ #
    def snapshot(self):
        '''
        Current state as a JSON-serializable dict
        '''
        wled_info = []
        for wled_name, wled in self.controller.wleds.items():
            this_wled_info = {
                'name': wled_name,
                'host': wled.host,
                'http_port': wled.http_port,
                'udp_port': wled.udp_port,
                'ddp_port': wled.ddp_port,
                'valid': wled.valid
            }
            wled_info.append(this_wled_info)
        info = {
            'wleds': wled_info,
            'scenes': self.scene_names,
            'scene': None, # todo: current scene
            'error': None # todo: pass error message
        }
        return info

    # ------------------------------------------------------------------ #
    # Actions
    # ------------------------------------------------------------------ #

    # todo

    def close(self):
        self.closing = True
        self.notify()
        self.controller.close()


class TintalleRequestHandler(BaseHTTPRequestHandler):
    '''
    Translation layer between raw HTTP requests and the TintalleWebApp.
    Translates HTTP requests into TintalleWebApp calls.
    A new instance is created for every request (on its own thread).
    '''

    # set the TintalleWebApp instance this object is connected to
    app = None # set in run_server

    # keep the terminal quiet (default prints every request)
    def log_message(self, format, *args):
        pass

    # ------------------------------------------------------------------ #
    # Routing
    # ------------------------------------------------------------------ #
    def do_GET(self):
        '''
        Handle an incoming GET request
        '''
        # get the GET request URL.
        # note: the GET URL decides what type of response should be sent.
        url = urlparse(self.path)
        if url.path == '/':
            # send static index html (the base web page layout)
            self.send_static('index.html')
        elif url.path.startswith('/static/'):
            # send static helper files needed by the web page
            self.send_static(url.path[len('/static/'):])
        elif url.path == '/api/state':
            # send full state of the TintalleWebApp instance
            self.send_json(self.app.snapshot())
        elif url.path == '/api/events':
            # open a continuous stream
            # (this is used to send the TintalleWebApp state every fixed time interval
            # and/or every time the state changes)
            self.send_events()
        elif url.path == '/api/connect':
            # send URL for other devices to connect
            self.send_json({'url': self.app.remote_url, 'qr': segno is not None})
        elif url.path == '/api/qr.svg':
            # make and send QR code for other devices to connect
            if self.app.remote_url is None or segno is None: return self.send_error(404)
            buffer = io.BytesIO()
            segno.make(self.app.remote_url, micro=False).save(buffer, kind='svg',
                    border=2, dark='#000', light='#fff', omitsize=True, xmldecl=False)
            self.send_bytes(buffer.getvalue(), 'image/svg+xml')
        else:
            self.send_error(404)

    def do_POST(self):
        '''
        Handle an incoming POST request
        '''
        url = urlparse(self.path)
        if not url.path.startswith('/api/'): return self.send_error(404)
        name = url.path[len('/api/'):]
        if name == 'play': pass # todo
        else: self.send_json({'ok': False}, status=404)

    # ------------------------------------------------------------------ #
    # Response helpers
    # ------------------------------------------------------------------ #
    def read_json(self):
        length = int(self.headers.get('Content-Length') or 0)
        if length == 0: return {}
        try: return json.loads(self.rfile.read(length))
        except ValueError: return {}

    def send_json(self, data, status=200):
        body = json.dumps(data).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_bytes(self, body, content_type):
        self.send_response(200)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_static(self, name):
        # only serve plain files directly inside the static directory
        # (basename strips any '../' tricks)
        name = os.path.basename(name)
        path = os.path.join(STATIC_DIR, name)
        if not os.path.isfile(path): return self.send_error(404)
        with open(path, 'rb') as f: body = f.read()
        self.send_response(200)
        content_type = CONTENT_TYPES.get(os.path.splitext(name)[1], 'application/octet-stream')
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-cache') # always pick up edits
        self.end_headers()
        self.wfile.write(body)

    def send_events(self):
        '''
        Open a continuous data stream.
        Uses the "server-sent events" protocol: keep the response open and write a
        new piece once in a while; the browser side is configured to not wait
        for the response to finish, but to act on every new piece it recieves
        (flagged by newlines).
        In this case: write a 'data: <TintalleWebApp state>' message on every change.
        '''
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        last_signature = None
        try:
            while not self.app.closing:
                # make message to send
                data = self.app.snapshot()
                # send message
                self.wfile.write(f'data: {json.dumps(data)}\n\n'.encode('utf-8'))
                self.wfile.flush()
                # wait until something changed
                self.app.wait_for_change(timeout=10.0)
        except (BrokenPipeError, ConnectionResetError):
            pass # browser tab closed or reloaded


def get_lan_address():
    '''
    Best guess of this machine's address on the local network.
    '''
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(('10.255.255.255', 1))
            return s.getsockname()[0]
    except OSError:
        return None


def parse_host(host):
    '''
    Translate the user-friendly host aliases into addresses:
    - 'localhost': 127.0.0.1, the loopback connection inside this device only.
    - 'all': 0.0.0.0, all addresses of this device, including on the local network.
    Any other value is assumed to be an address already, and returned as is.
    '''
    aliases = {'localhost': '127.0.0.1', 'all': '0.0.0.0'}
    return aliases.get(host, host)


def create_server(host, port, auto_start=8765, auto_tries=100):
    '''
    Create the HTTP server, listening on the given host and port.
    The port can be a number (as int or str), or 'auto', which picks the first
    free port counting up from auto_start (at most auto_tries ports are tried).
    '''

    # case of a fixed port
    if port != 'auto':
        try: port = int(port)
        except ValueError: raise ValueError(f'Invalid port {port!r}: must be a number or "auto".')
        if not 0 <= port <= 65535: raise ValueError(f'Invalid port {port}: must be between 0 and 65535.')
        return ThreadingHTTPServer((host, port), TintalleRequestHandler)

    # case of automatic port
    for candidate in range(auto_start, auto_start + auto_tries):
        try:
            return ThreadingHTTPServer((host, candidate), TintalleRequestHandler)
        except OSError as exc:
            # if it's an unrelated error, still raise it
            if exc.errno != errno.EADDRINUSE: raise
            # else continue with the next port to try
            else: pass
    raise OSError(errno.EADDRINUSE,
            f'No free port found between {auto_start} and {auto_start + auto_tries - 1}.')


def get_remote_url(host, port):
    '''
    Address other devices can use, or None if the server only listens locally
    '''
    if host in ('127.0.0.1', 'localhost', '::1'): return None
    if host in ('0.0.0.0', ''): host = get_lan_address()
    if host is None: return None
    return f'http://{host}:{port}'


def get_lock_path():
    '''
    Path of the file that makes sure only one Tinuviel web server runs at a time.
    Preferably in the user's runtime directory (which is cleared on reboot),
    otherwise in the temporary directory (with the user id in the name,
    since that one is shared between users).
    '''
    directory = os.environ.get('XDG_RUNTIME_DIR') or tempfile.gettempdir()
    return os.path.join(directory, f'tintalle-web-{os.getuid()}.lock')


def claim_single_instance():
    '''
    Try to become the only running Tintalle web server.
    Returns:
    - (lock_file, None) if this process is now the only instance;
      keep lock_file open for as long as the server runs.
    - (None, port) if another instance is already running, on that port
      (port is None if it could not be read).
    How it works: the lock file is locked with flock, a lock that the
    operating system releases automatically when the process ends (even after
    a crash), so a file left over from an earlier run never blocks a new start.
    The running instance writes its port into the file, for others to read.
    '''
    lock_file = open(get_lock_path(), 'a+')
    try:
        fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return lock_file, None
    except BlockingIOError:
        pass # locked by another instance

    # read the port of the other instance
    # (retry for a few seconds, in case it is still starting up)
    for _ in range(50):
        lock_file.seek(0)
        content = lock_file.read().strip()
        if content.isdigit():
            lock_file.close()
            return None, int(content)
        time.sleep(0.1)
    lock_file.close()
    return None, None


def write_instance_port(lock_file, port):
    '''
    Write the port of this instance into the lock file
    '''
    lock_file.seek(0)
    lock_file.truncate()
    lock_file.write(str(port))
    lock_file.flush()


def has_display():
    '''
    Whether there is a graphical session to open a browser in.
    Without one (e.g. over ssh), python's webbrowser module falls back
    to text-mode browsers that would take over the terminal.
    '''
    return bool(os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'))


def run_server(host='localhost', port=8765, open_browser=True, **kwargs):
    '''
    Start the web interface and block until Ctrl+C.
    If Tintalle is already running, open its page in the browser instead.
    Input arguments:
    - host: 'localhost' (this device only), 'all' (also other devices
      on the local network), or an explicit address.
    - port: port number, or 'auto' to pick the first free one from 8765 upwards.
    - open_browser: whether to open the page in the default browser.
    '''

    # only one instance at a time: if another one is running,
    # just (re)open its page and stop here
    lock_file, running_port = claim_single_instance()
    if lock_file is None:
        if running_port is None:
            print('Tintalle seems to be running already, but its address could not be found.')
            return
        url = f'http://localhost:{running_port}'
        print(f'Tintalle is already running, at {url}')
        if open_browser and has_display():
            # note: not in a thread like below, since this process exits right away;
            #       the browser itself is started as an independent process.
            webbrowser.open(url)
        return

    # run the server; release the lock when done
    try: _run_server(lock_file, host=host, port=port, open_browser=open_browser, **kwargs)
    finally: lock_file.close()


def _run_server(lock_file, host='localhost', port=8765, open_browser=True,
                device_config=None, scene_configs=None):
    '''
    Internal part of run_server, once this process holds the single-instance lock
    '''

    # create the server first, so that a port problem
    # is reported before the player is started.
    host = parse_host(host)
    try:
        server = create_server(host, port)
    except ValueError as exc:
        print(f'ERROR: {exc}')
        return
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE: raise
        if port == 'auto': print(f'ERROR: {exc.strerror}')
        else: print(f'ERROR: port {port} is already in use (is Tintalle already running?).'
                    + ' Choose another one with --port, or use --port auto.')
        return
    server.daemon_threads = True # don't wait for open event streams on exit
    port = server.server_address[1] # the actual port, in case it was picked automatically
    write_instance_port(lock_file, port) # so a second start can find this one

    # initialize the player etc.
    app = TintalleWebApp(device_config, scene_configs)
    TintalleRequestHandler.app = app
    app.remote_url = get_remote_url(host, port)
    local_url = f'http://localhost:{port}'

    # print where to connect
    print('=== Tintalle web interface ===')
    print(f'Open {local_url} in a browser.')
    if app.remote_url is not None:
        print(f'From other devices on your network: {app.remote_url}')
        if segno is not None:
            print('or scan this code with your phone:')
            segno.make(app.remote_url, micro=False).terminal(compact=True)
        else:
            print('(install the "segno" package to show a QR code here)')
    else:
        print('(use --host all to allow connections from other devices)')
    print('Press Ctrl+C to quit.')

    # open the page in the default browser
    # notes:
    # - only with a graphical session, see has_display.
    # - in a thread, since some browsers only return once they are closed.
    if open_browser and has_display():
        threading.Thread(target=webbrowser.open, args=(local_url,), daemon=True).start()

    # run until interrupted
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        app.close()
        server.server_close()
