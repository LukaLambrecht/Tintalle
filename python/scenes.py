# Scene config handling


import yaml
from copy import deepcopy
from dataclasses import dataclass


class Scenes(object):

    def __init__(self, configfiles):
        '''
        Initializer from config yaml file
        '''

        # parse input file(s)
        if isinstance(configfiles, str): configfiles = [configfiles]

        # read yaml files
        self.files = configfiles
        self.raw = []
        for configfile in configfiles:
            with open(configfile, 'r') as stream:
                config = yaml.safe_load(stream)
            self.raw.append(config)

        # parse it for easier use
        self.scenes = {}
        for element in self.raw:
            for name, params in element["scenes"].items():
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
                    self.scenes[name][device] = settings

    def __str__(self):
        return str(list(self.scenes.keys()))
