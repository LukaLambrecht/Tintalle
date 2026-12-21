# Scene config handling


import yaml
from copy import deepcopy
from dataclasses import dataclass


class Scenes(object):

    def __init__(self, configfile):
        '''
        Initializer from config yaml file
        '''

        # read yaml file
        self.file = configfile
        with open(configfile, 'r') as stream:
            config = yaml.safe_load(stream)
        self.raw = config

        # parse it for easier use
        self.scenes = {}
        for name, params in config["scenes"].items():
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
                self.scenes[name][device] = settings

    def __str__(self):
        return str(list(self.scenes.keys()))
