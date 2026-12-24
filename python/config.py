# Device config handling


# import external modules
import os
import sys
import yaml
import json
import time
import socket
import urllib.request
from copy import deepcopy
from dataclasses import dataclass


# import local modules
thisdir = os.path.dirname(__file__)
topdir = os.path.abspath(os.path.join(thisdir, '..'))
sys.path.append(topdir)
from python.scan import find_wleds
import python.tools as tools


LOCALHOST = '127.0.0.1'
ALLHOST = '0.0.0.0'


@dataclass
class DeviceConfig(object):
    '''Configuration for a single device'''
    name: str = 'default-device'
    host: str = 'localhost'
    http_port: int = 80
    udp_port: int = 21324
    ddp_port: int = 4048

    def base(self):
        return "http://%s:%d" % (self.host, self.http_port)

    def udp_address(self):
        return (self.host, self.udp_port)

    def ddp_address(self):
        return (self.host, self.ddp_port)

    def format(self):
        '''Replace placeholders by real values'''
        if self.host=='localhost': self.host = LOCALHOST
        if self.host=='all': self.host = ALLHOST
        return self

    def check_valid(self):
        '''
        Check if the provided address is valid,
        i.e. that there is a WLED device listening on it.
        Returns a dict with status for each port.
        '''
        return tools.check_valid(self.host,
                http_port = self.http_port,
                udp_port = self.udp_port,
                ddp_port = self.ddp_port)


class Config(object):

    def __init__(self, config):
        '''Initializer from pre-loaded config dict'''

        # store raw configuration for later reference
        self.raw = config

        # parse it for easier use
        self.devices = {}
        for name, params in config["devices"].items():
            self.devices[name] = DeviceConfig(name=name, **params).format()

        # validity config (set to None until explicitly called)
        self.valid = None

    @classmethod
    def from_yaml(self, configfile, **kwargs):
        '''Initializer from config yaml file'''

        # read yaml file
        with open(configfile, 'r') as stream:
            config = yaml.safe_load(stream)
        return Config(config, **kwargs)

    @classmethod
    def from_scan(self, **kwargs):
        '''Initializer from network scan'''

        # make config from search
        raw_info = find_wleds()
        raw_info.sort(key=lambda t: t[2]["mac"])
        config = {}
        macs = set()
        for ip, port, info in raw_info:
            if info["mac"] in macs: continue
            macs.add(info["mac"])
            name = f'bulb{len(config) + 1}'
            config[name] = {
                'host': ip,
                'http_port': int(port),
                'udp_port': int(info["udpport"]),
                'ddp_port': int(info.get("ddpport", 4048))
            }
        config = {"devices": config}
        return Config(config, **kwargs)

    def check_valid(self):
        valid = {}
        for name, device_config in self.devices.items():
            valid[name] = device_config.check_valid()
        self.valid = deepcopy(valid)
        return valid
