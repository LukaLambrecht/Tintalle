# Device config handling


import yaml
from dataclasses import dataclass


LOCALHOST = '127.0.0.1'
ALLHOST = '0.0.0.0'


@dataclass
class DeviceConfig(object):
    '''
    Configuration for a single device
    '''
    name: str = 'default-device'
    host: str = 'localhost'
    http_port: str = '80'
    udp_port: str = '21324'
    ddp_port: str = '4048'

    def format(self):
        if self.host=='localhost': self.host = LOCALHOST
        if self.host=='all': self.host = ALLHOST
        return self


class Config(object):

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
        self.devices = {}
        for name, params in config["devices"].items():
            self.devices[name] = DeviceConfig(name=name, **params).format()
