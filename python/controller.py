# Controller class

# The controller holds a collection of devices
# and controls them jointly.


# import external modules
import os
import sys
from copy import deepcopy


# import local modules
thisdir = os.path.dirname(__file__)
topdir = os.path.abspath(os.path.join(thisdir, '..'))
sys.path.append(topdir)
from python.config import Config
from python.wled import Wled, RequestError
from python.animator import Animator


class Controller(object):

    def __init__(self, wleds=None):
        '''Initializer'''

        # dict of Wled objects
        self.wleds = wleds

        # validity dict (set to None until explicitly called)
        self.valid = None

        # animators running the dynamic part of the current scene(s).
        # note: there can be several, if scenes were set on different devices.
        self.animators = []

    @classmethod
    def from_device_config(self, config, **kwargs):
        '''
        Initialize a controller from a provided device config.
        '''

        # handle input config.
        # options are:
        # - pre-loaded Config object
        # - pre-loaded config-format dict
        # - path to a config-format yaml file
        # - "auto": scan for available devices
        if isinstance(config, Config): pass
        elif isinstance(config, dict): config = Config(config, **kwargs)
        elif isinstance(config, str):
            if config=="auto": config = Config.from_scan(**kwargs)
            else: config = Config.from_yaml(config, **kwargs)

        # make individual device controllers 
        wleds = {}
        for device_name, device_config in config.devices.items():
            wleds[device_name] = Wled.from_device_config(device_config)

        return Controller(wleds=wleds)

    def __str__(self):
        msg = f'Tintalle Controller with {len(self.wleds)} devices:'
        for name, wled in self.wleds.items():
            msg += f'\n  - {name}: {wled}'
        return msg

    def close(self, wleds='all'):
        '''
        Close wled sockets (and stop any running animation first)
        '''
        self.stop_animation()
        if wleds=='all': wleds = list(self.wleds.keys())
        for wled in wleds: self.wleds[wled].close()

    def check_valid(self):
        '''
        Check if provided WLED configurations are valid
        '''
        valid = {}
        for name, wled in self.wleds.items():
            valid[name] = wled.check_valid()
        self.valid = deepcopy(valid)
        return valid

    def stop_animation(self, devices=None):
        '''
        Stop the running animations, if any, on the given devices (default: all).
        Animations on other devices continue.
        Returns once no more animation commands will be sent to these devices.
        '''
        if devices is None:
            for animator in self.animators: animator.stop()
            self.animators = []
            return
        for animator in self.animators: animator.remove(devices)
        self.animators = [a for a in self.animators if len(a.names) > 0]

    def animated_devices(self):
        '''
        Names of the devices that are currently being animated
        '''
        return set().union(*(animator.names for animator in self.animators))

    def set_scene(self, scene, devices=None):
        '''
        Set a provided scene in selected wled devices.
        Devices that are not in the scene are left as they are.
        Optionally, provide a list of device names to restrict the scene to;
        all other devices are ignored completely (including their animations).
        If a device fails (e.g. it is unreachable), the others are still set,
        and an exception listing the failed devices is raised at the end.
        Any animation of the previous scene is stopped first (also for devices
        not in the new scene, unless excluded by the devices argument); if the new scene has a "dynamic" part, an animation
        is started for the devices that were set successfully.
        '''
        self.stop_animation(devices)
        failed = {}
        dynamics = {}
        start_delay = 0
        for wled_name, wled in self.wleds.items():
            if wled_name not in scene: continue
            if devices is not None and wled_name not in devices: continue
            # split off the dynamic part (not a WLED setting)
            this_wled_scene = deepcopy(scene[wled_name])
            dynamic = this_wled_scene.pop('dynamic', None)
            try: result = wled.set(**this_wled_scene)
            except Exception as exc:
                failed[wled_name] = exc
                continue
            # the request itself failed (e.g. device unreachable)
            if isinstance(result, RequestError): failed[wled_name] = result
            # the device answered, but reports an error (e.g. invalid settings)
            elif isinstance(result, dict) and 'error' in result:
                failed[wled_name] = f'device reported error {result["error"]}'
            if dynamic is not None and wled_name not in failed:
                dynamics[wled_name] = dynamic
                # let the initial transition of the scene finish before animating
                # (note: "transition" is in units of 100 ms)
                start_delay = max(start_delay, this_wled_scene.get('transition', 0) / 10)
        if len(dynamics) > 0:
            self.animators.append(
                Animator(self.wleds, dynamics, start_delay=start_delay).start())
        if len(failed) > 0:
            msg = ', '.join(f'{name} ({exc})' for name, exc in failed.items())
            raise Exception(f'Could not set scene on {msg}.')
