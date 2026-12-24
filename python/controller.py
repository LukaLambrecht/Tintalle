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


class Controller(object):

    def __init__(self, wleds=None):
        '''Initializer'''

        # dict of Wled objects
        self.wleds = wleds

        # validity dict (set to None until explicitly called)
        self.valid = None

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
        Close wled sockets
        '''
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

    def set_scene(self, scene):
        '''
        Set a provided scene in selected wled devices.
        Devices that are not in the scene are left as they are.
        If a device fails (e.g. it is unreachable), the others are still set,
        and an exception listing the failed devices is raised at the end.
        '''
        failed = {}
        for wled_name, wled in self.wleds.items():
            if wled_name not in scene: continue
            this_wled_scene = scene[wled_name]
            try: result = wled.set(**this_wled_scene)
            except Exception as exc:
                failed[wled_name] = exc
                continue
            # the request itself failed (e.g. device unreachable)
            if isinstance(result, RequestError): failed[wled_name] = result
            # the device answered, but reports an error (e.g. invalid settings)
            elif isinstance(result, dict) and 'error' in result:
                failed[wled_name] = f'device reported error {result["error"]}'
        if len(failed) > 0:
            msg = ', '.join(f'{name} ({exc})' for name, exc in failed.items())
            raise Exception(f'Could not set scene on {msg}.')
