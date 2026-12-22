# Device config handling


# import external modules
import os
import sys
import yaml
import json
import time
import socket
import urllib.request
from dataclasses import dataclass


# import local modules
thisdir = os.path.dirname(__file__)
topdir = os.path.abspath(os.path.join(thisdir, '..'))
sys.path.append(topdir)
from python.scan import find_wleds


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

    def get_info(self):
        '''Get info json over HTTP for testing'''
        api_path = '/json/info'
        endpoint = self.base() + api_path
        req = urllib.request.Request(endpoint, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as r: response = json.load(r)
        return response

    def send_frame(self):
        '''Send a small frame over UDP for testing'''

        # Settings for test frame
        pixels = [(0, 0, 0, 255)]
        protocol = 3
        timeout_seconds = 1 # must be integer

        # Make the packet to send
        packet = bytearray([protocol, timeout_seconds])
        for pixel in pixels:
            pixel = [max(0, min(255, int(v))) for v in pixel]
            packet += bytes(tuple(pixel))

        # Make UDP socket and Send packet
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(self.udp_address())
        sock.send(packet)
        sock.close()

    def check_valid(self):
        '''
        Check if the provided address is valid,
        i.e. that there is a WLED device listening on it.
        Returns a dict with status for each port.
        '''

        # Initialize result
        valid = {'http': -1, 'udp': -1, 'ddp': -1}

        # Send test frame over UDP
        # (do this first so get_info has to be called only once).
        self.send_frame()

        # Test http by making a small info request
        try:
            response = self.get_info()
            assert response["brand"].lower() == "wled"
            valid['http'] = 1
        except:
            valid['http'] = 0
            return valid

        # Also test UDP port using the same response from previous test
        try:
            assert int(response["udpport"]) == self.udp_port
            assert response["live"] and str(response["lm"])[:3].lower() == "udp"
            valid['udp'] = 1
        except:
            valid['udp'] = 0
            return valid

        return valid


class Config(object):

    def __init__(self, config, check_valid=True):
        '''Initializer from pre-loaded config dict'''

        # store raw configuration for later reference
        self.raw = config

        # parse it for easier use
        self.devices = {}
        for name, params in config["devices"].items():
            self.devices[name] = DeviceConfig(name=name, **params).format()

        # optional: validity check
        self.valid = None
        if check_valid: self.valid = self.check_valid()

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
        self.valid = valid
        return valid
