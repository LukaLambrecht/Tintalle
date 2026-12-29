# Animated (dynamic) scenes

# A scene can contain a "dynamic" block (in its common settings and/or per device),
# describing how the colours of the devices keep changing after the scene is set.
# Example:
#
#   dynamic:
#     mode: transition        # how frames reach the devices (see MODES below)
#     colors:                 # RGB(W) colours to drift between
#       - [20, 110, 20, 0]
#       - [130, 190, 40, 0]
#     step: [4, 10]           # seconds per step: random between min and max
#     fade: 1.0               # fraction of each step spent fading (rest: hold)
#     blend: true             # pick random mixes of two colours, not only listed ones
#     bri: [100, 200]         # optional: random brightness per step
#     sync: false             # true: all devices with this block change together
#
# Structure:
# - normalize_dynamic: validates a dynamic block and fills in defaults
#   (called when the scenes are loaded, so mistakes show up early).
# - ColorPicker: picks the next colour / brightness for a device or group.
# - Animation: base class for one way of driving devices (one per mode);
#   subclasses register themselves in MODES with @register_mode.
# - Animator: what the controller holds; splits the devices of a scene
#   over the modes they use and starts / stops the corresponding animations.
#
# Extending with faster animations (e.g. UDP realtime frames):
# add an Animation subclass with @register_mode('realtime'),
# list its extra options in its OPTIONS dict (with defaults or REQUIRED),
# and implement start() / stop() / remove(), e.g. with a single thread that computes
# interpolated colours at a fixed frame rate and sends them
# with Wled.send_frame; ColorPicker can be reused for the targets.


# import external modules
import json
import time
import random
import threading
from copy import deepcopy


# registry of animation modes: mode name -> Animation subclass
MODES = {}

def register_mode(name):
    '''Class decorator that makes an Animation subclass available as a mode.'''
    def decorator(cls):
        cls.mode = name
        MODES[name] = cls
        return cls
    return decorator


# marker for options without a default
REQUIRED = object()

# options shared by all modes, with their defaults
COMMON_OPTIONS = {
    'mode': 'transition',
    'colors': REQUIRED,
    'step': REQUIRED,
    'blend': True,
    'bri': None,
    'sync': False,
}


def _range(value, name, lo, hi, where):
    '''Parse a number or [min, max] pair into a [min, max] list within [lo, hi].'''
    if isinstance(value, (int, float)) and not isinstance(value, bool): value = [value, value]
    if (not isinstance(value, (list, tuple)) or len(value) != 2
        or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value)):
        raise ValueError(f'{where}: "{name}" must be a number or a [min, max] pair, got {value!r}.')
    vmin, vmax = value
    if vmin > vmax or vmin < lo or vmax > hi:
        raise ValueError(f'{where}: "{name}" must satisfy {lo} <= min <= max <= {hi}, got {value!r}.')
    return [vmin, vmax]


def normalize_dynamic(dynamic, where='dynamic'):
    '''
    Validate a dynamic block and return a copy with defaults filled in.
    Raises a ValueError (mentioning `where`) on invalid settings.
    '''
    if not isinstance(dynamic, dict):
        raise ValueError(f'{where}: expected a mapping, got {dynamic!r}.')

    # find the mode and the options it accepts
    mode = dynamic.get('mode', COMMON_OPTIONS['mode'])
    if mode not in MODES:
        raise ValueError(f'{where}: unknown mode {mode!r}; available: {sorted(MODES)}.')
    options = {**COMMON_OPTIONS, **MODES[mode].OPTIONS}
    unknown = [key for key in dynamic if key not in options]
    if len(unknown) > 0:
        raise ValueError(f'{where}: unknown option(s) {unknown} for mode {mode!r}.')
    missing = [key for key, default in options.items()
               if default is REQUIRED and key not in dynamic]
    if len(missing) > 0:
        raise ValueError(f'{where}: missing option(s) {missing}.')

    # fill in defaults
    result = {key: deepcopy(dynamic.get(key, default)) for key, default in options.items()}
    result['mode'] = mode

    # check the common options
    colors = result['colors']
    if (not isinstance(colors, list) or len(colors) == 0
        or not all(isinstance(c, (list, tuple)) and len(c) in (3, 4)
                   and all(isinstance(v, int) and 0 <= v <= 255 for v in c) for c in colors)):
        raise ValueError(f'{where}: "colors" must be a non-empty list of'
                         + f' [r, g, b] or [r, g, b, w] lists with values 0-255.')
    # note: all colours are padded to RGBW, so they can be mixed with each other
    result['colors'] = [list(c) + [0] * (4 - len(c)) for c in colors]
    result['step'] = _range(result['step'], 'step', 0.1, 3600, where)
    if result['bri'] is not None: result['bri'] = _range(result['bri'], 'bri', 0, 255, where)
    result['blend'] = bool(result['blend'])
    result['sync'] = bool(result['sync'])

    # let the mode check its own options
    MODES[mode].check_options(result, where)
    return result


class ColorPicker(object):
    '''Picks successive target colours (and brightnesses) from a dynamic block.'''

    def __init__(self, dynamic, rng=None):
        self.dynamic = dynamic
        self.rng = rng if rng is not None else random.Random()
        self.last = None

    def color(self):
        '''Next RGBW colour (different from the previous one if possible).'''
        colors = self.dynamic['colors']
        if len(colors) == 1: color = colors[0]
        elif self.dynamic['blend']:
            a, b = self.rng.sample(colors, 2)
            p = self.rng.random()
            color = [round(x + (y - x) * p) for x, y in zip(a, b)]
        else:
            choices = [c for c in colors if c != self.last] or colors
            color = self.rng.choice(choices)
        self.last = color
        return list(color)

    def bri(self):
        '''Next brightness, or None if the brightness is not animated.'''
        if self.dynamic['bri'] is None: return None
        return round(self.rng.uniform(*self.dynamic['bri']))

    def step(self):
        '''Duration of the next step in seconds.'''
        return self.rng.uniform(*self.dynamic['step'])


class Animation(object):
    '''
    Base class for driving a set of devices in one mode.
    Subclasses implement start(), stop() and remove(); stop() and remove()
    must only return once no more commands will be sent to the devices
    involved (so a scene set afterwards is not overwritten).
    '''

    # mode-specific options and their defaults (REQUIRED: no default)
    OPTIONS = {}

    def __init__(self, wleds, dynamics, start_delay=0):
        '''
        - wleds: dict of device name -> Wled object.
        - dynamics: dict of device name -> normalized dynamic block (same keys as wleds).
        - start_delay: seconds to wait before the first change
          (e.g. to let the initial transition of the scene finish).
        '''
        self.wleds = wleds
        self.dynamics = dynamics
        self.start_delay = start_delay

    @classmethod
    def check_options(cls, dynamic, where):
        '''Check (and possibly convert) the mode-specific options in place.'''
        pass

    def groups(self):
        '''
        Split the devices into groups that change together:
        devices with sync enabled and identical settings form one group,
        all other devices are a group on their own.
        Returns a list of (device names, dynamic block).
        '''
        groups = {}
        for name, dynamic in self.dynamics.items():
            if dynamic['sync']: key = json.dumps(dynamic, sort_keys=True)
            else: key = name
            groups.setdefault(key, ([], dynamic))[0].append(name)
        return list(groups.values())

    def start(self): raise NotImplementedError()
    def stop(self): raise NotImplementedError()

    def remove(self, names):
        '''Stop animating the given devices, while the other ones continue.'''
        raise NotImplementedError()


@register_mode('transition')
class TransitionAnimation(Animation):
    '''
    Sends a new target colour every step over HTTP, together with a
    one-off transition time ("tt"), and lets the device fade to it.
    Cheap and smooth for slow changes (steps of about a second or more).
    Each group runs in its own thread, so a slow or unreachable device
    does not hold up the others.
    '''

    OPTIONS = {
        'fade': 1.0,
    }

    # maximum time to wait for the threads in stop();
    # longer than the HTTP timeout, so a request that is still underway finishes first
    STOP_TIMEOUT = 4

    @classmethod
    def check_options(cls, dynamic, where):
        fade = dynamic['fade']
        if (not isinstance(fade, (int, float)) or isinstance(fade, bool)
            or not 0 <= fade <= 1):
            raise ValueError(f'{where}: "fade" must be a number between 0 and 1, got {fade!r}.')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._stop = threading.Event()
        self._threads = []
        # devices taken out by remove(), and a lock per device
        # that is held while a command is being sent to it
        self._removed = set()
        self._locks = {name: threading.Lock() for name in self.wleds}

    def start(self):
        for names, dynamic in self.groups():
            thread = threading.Thread(target=self._run_group, args=(names, dynamic), daemon=True)
            self._threads.append(thread)
            thread.start()

    def stop(self):
        self._stop.set()
        deadline = time.monotonic() + self.STOP_TIMEOUT
        for thread in self._threads:
            thread.join(timeout=max(0, deadline - time.monotonic()))
        self._threads = []

    def remove(self, names):
        names = [name for name in names if name in self.wleds]
        self._removed.update(names)
        # wait for requests that are still underway
        # (any later ones are skipped, see _send)
        for name in names:
            with self._locks[name]: pass

    def _run_group(self, names, dynamic):
        picker = ColorPicker(dynamic)
        # devices that change on their own also start at different moments
        delay = self.start_delay
        if not dynamic['sync']: delay += picker.rng.uniform(0, dynamic['step'][0])
        if self._stop.wait(delay): return
        while not self._removed.issuperset(names):
            step = picker.step()
            state = {'seg': {'col': [picker.color()]},
                     'tt': round(step * dynamic['fade'] * 10)} # in units of 100 ms
            bri = picker.bri()
            if bri is not None: state['bri'] = bri
            for name in names:
                if self._stop.is_set(): return
                self._send(name, state)
            if self._stop.wait(step): return

    def _send(self, name, state):
        # note: failures are not fatal; the device is tried again next step
        #       (unreachable devices are already reported by Wled._request).
        with self._locks[name]:
            if name in self._removed: return
            try: self.wleds[name].set(**state)
            except Exception as exc: print(f'Animation: could not update {name} ({exc}).')


class Animator(object):
    '''
    Runs the dynamic part of a scene: one Animation per mode in use.
    '''

    def __init__(self, wleds, dynamics, start_delay=0):
        '''
        - wleds: dict of device name -> Wled object (at least the animated ones).
        - dynamics: dict of device name -> normalized dynamic block.
        - start_delay: seconds to wait before the first change.
        '''
        # names of the devices that are being animated
        self.names = set(dynamics)

        by_mode = {}
        for name, dynamic in dynamics.items():
            by_mode.setdefault(dynamic['mode'], {})[name] = dynamic
        self.animations = [MODES[mode]({name: wleds[name] for name in mode_dynamics},
                                       mode_dynamics, start_delay=start_delay)
                           for mode, mode_dynamics in by_mode.items()]

    def start(self):
        for animation in self.animations: animation.start()
        return self

    def stop(self):
        for animation in self.animations: animation.stop()

    def remove(self, names):
        '''Stop animating the given devices, while the other ones continue.'''
        for animation in self.animations: animation.remove(names)
        self.names -= set(names)
