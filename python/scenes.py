# Scene config handling


import yaml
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
            self.scenes[name] = params

    def __str__(self):
        return str(list(self.scenes.keys()))
