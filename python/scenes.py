# Scene config handling


# import external modules
import os
import sys
import yaml
from copy import deepcopy
from dataclasses import dataclass

# import local modules
thisdir = os.path.dirname(__file__)
topdir = os.path.abspath(os.path.join(thisdir, '..'))
sys.path.append(topdir)
from python.animator import normalize_dynamic


default_scenes = {
  "scenes": {
    "on": {
      "common": {
        "on": True,
        "transition": 10,
        "bri": 230,
        "seg": {"fx": 0, "cct": 255, "col": [[0, 0, 0, 255]]}
      },
    },
    "off": {
      "common": {
        "on": False,
        "transition": 10
      },
    }
  }
}


class Scenes(object):

    def __init__(self, configs, add_defaults=True, wled_names=None,
                 check_valid=True, check_valid_action='raise'):
        '''
        Initializer from pre-loaded configuration(s)
        '''

        # parse input list
        if isinstance(configs, dict): configs = [configs]
        if configs is None: configs = []
        if add_defaults: configs.append(default_scenes)

        # parse it for easier use
        self.scenes = {}
        for config in configs:
            for name, params in config["scenes"].items():
                # note: in case of duplicate names, the last value is preserved;
                #       this is intentional behaviour (for now, maybe later raise or warn).
                self.scenes[name] = {}
                # find common settings
                common = params["common"]
                # find devices
                devices = ["all"]
                if "devices" in params.keys():
                    devices = list(params["devices"].keys())
                # loop over devices
                for device in devices:
                    settings = deepcopy(common)
                    if device!="all": settings.update(params["devices"][device])
                    # check the dynamic part (if any) and fill in its defaults.
                    # note: a "dynamic" block in a device replaces the one in common.
                    if "dynamic" in settings:
                        settings["dynamic"] = normalize_dynamic(settings["dynamic"],
                            where=f'Scene {name!r}, device {device!r}')
                    self.scenes[name][device] = settings

        # optional: replace "all" by real device names, if provided
        if wled_names is not None:
            for scene_name, scene in self.scenes.items():
                if 'all' in scene.keys():
                    settings = scene.pop('all')
                    for wled_name in wled_names:
                        scene[wled_name] = settings

        # optional: check if scenes are compatible with device names, if provided
        if wled_names is not None and check_valid:
            # note: make a copy (list), since scenes may be removed from
            #       self.scenes in the loop ('reject' option below)
            temp = list(self.scenes.items())
            for scene_name, scene in temp:
                scene_wled_names = list(scene.keys())
                invalid = [name for name in scene_wled_names if name not in wled_names]
                if len(invalid) > 0:
                    msg = f'Found invalid WLED names {invalid} in scene {scene_name}.'
                    if check_valid_action == 'raise': raise Exception(msg)
                    elif check_valid_action == 'warn': print(msg)
                    elif check_valid_action == 'reject':
                        print(msg)
                        self.scenes.pop(scene_name)
                    elif check_valid_action == 'pass': pass
                    else: raise Exception(f'Option check_valid_action = {check_valid_action} not recognized.')


    @classmethod
    def from_yaml(self, configfiles, **kwargs):
        '''Initializer from yaml file(s)'''

        # make sure configfiles is a list
        if isinstance(configfiles, str): configfiles = [configfiles]
        if configfiles is None: configfiles = []

        # handle the case of directories
        # (only go one level deep; maybe extend later)
        new_configfiles = []
        for configfile in configfiles:
            if os.path.isfile(configfile):
                new_configfiles.append(configfile)
            elif os.path.isdir(configfile):
                new_configfiles += [os.path.join(configfile, c) for c in os.listdir(configfile) if c.endswith('.yaml')]
        configfiles = new_configfiles

        # read yaml files
        configs = []
        for configfile in configfiles:
            with open(configfile, 'r') as stream:
                config = yaml.safe_load(stream)
            configs.append(config)

        # call main initializer
        return Scenes(configs, **kwargs)


    def __str__(self):
        return str(list(self.scenes.keys()))
