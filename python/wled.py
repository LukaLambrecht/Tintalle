# Base class for single device controller.


# import external modules
import os
import sys
import json
import socket
import time
import urllib.error
import urllib.request
from copy import deepcopy

# import local modules
thisdir = os.path.dirname(__file__)
topdir = os.path.abspath(os.path.join(thisdir, '..'))
sys.path.append(topdir)
from python.config import DeviceConfig
import python.tools as tools


class RequestError(object):
    '''
    Returned by Wled requests (instead of the JSON answer) when the request failed,
    e.g. because the device could not be reached.
    Check for it with isinstance(result, RequestError);
    str(result) gives a short description of what went wrong.
    '''

    def __init__(self, message):
        self.message = message

    def __str__(self):
        return self.message

    def __repr__(self):
        return f'RequestError({self.message!r})'


class Wled(object):
    '''
    Single WLED device controller.
    '''

    def __init__(self, host='localhost', http_port=80, udp_port=21324, ddp_port=4048):
        '''
        Initializer from address and ports.
        '''

        # Copy arguments
        self.host = host
        self.http_port = http_port
        self.udp_port = udp_port
        self.ddp_port = ddp_port

        # Set host and ports
        self.base = "http://%s:%d" % (host, http_port)
        self.udp_address = (host, udp_port)
        self.ddp_address = (host, ddp_port)

        # Set validity dict (None until explicitly called)
        self.valid = None

        # Create UDP socket.
        # Note: TCP sockets for HTTP requests (for regular commands)
        #       are created behind the scenes by the urllib library;
        #       the UDP socket is only used to send data packets over UDP,
        #       optimized for speed but lacking retries or confirmation.
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

        # Test the UDP socket.
        # Note: this doesn't actually open a connection,
        #       but remembers the address for later,
        #       and reports error such as invalid ports.
        self.sock.connect(self.udp_address)

    @classmethod
    def from_device_config(self, config):
        '''
        Initializer from a DeviceConfig object
        '''
        return Wled(host = config.host,
                    http_port = config.http_port,
                    udp_port = config.udp_port,
                    ddp_port = config.ddp_port)

    def close(self):
        '''Close the UDP socket of this Wled instance.'''
        self.sock.close()

    def __str__(self):
        http_valid, udp_valid, ddp_valid = '', '', ''
        valid_dict = {-1: ' (?)', 0: ' (INVALID)', 1: ' (OK)'}
        if self.valid is not None:
            http_valid = valid_dict.get(self.valid['http'], '?')
            udp_valid = valid_dict.get(self.valid['udp'], '?')
            ddp_valid = valid_dict.get(self.valid['ddp'], '?')
        msg = (f'Wled(address: {self.base}{http_valid},'
                + f' UDP address: {self.udp_address}{udp_valid},'
                + f' DDP address: {self.ddp_address}{ddp_valid})')
        return msg

    def check_valid(self):
        valid = tools.check_valid(self.host,
                  http_port = self.http_port,
                  udp_port = self.udp_port,
                  ddp_port = self.ddp_port)
        self.valid = deepcopy(valid)
        return valid

    def _request(self, api_path, payload=None):
        '''Internal helper function for sending requests to the device.'''

        # Parse payload from dictionary to a simple string
        data = json.dumps(payload).encode() if payload is not None else None

        # Make endpoint
        endpoint = self.base + api_path

        # Make the request
        req = urllib.request.Request(endpoint, data=data,
                                     headers={"Content-Type": "application/json"})
        # note: on failure, a RequestError is returned instead of the answer
        #       (see RequestError above), so callers can tell what went wrong.
        try:
            with urllib.request.urlopen(req, timeout=3) as r:
                return json.load(r)
        except urllib.error.URLError as exc:
            # device not reachable (or refused the connection)
            msg = f'URLError: could not connect to {self} ({exc.reason})'
            print(msg)
            return RequestError(f'could not connect ({exc.reason})')
        except TimeoutError:
            # connected, but no answer in time
            msg = f'TimeoutError: no answer from {self}'
            print(msg)
            return RequestError('no answer in time')
        except ValueError:
            # answer was not valid JSON
            msg = f'ValueError: invalid answer from {self}'
            print(msg)
            return RequestError('invalid answer')

    def info(self):
        return self._request("/json/info")

    def state(self):
        return self._request("/json/state")

    def set(self, **state):
        return self._request("/json/state", state)

    def send_frame(self, pixels, protocol='auto', timeout_seconds=2):
        """
        Send frame to device.
        Input arguments:
        - pixels: list of (r, g, b) or (r, g, b, w) or whatever the protocol requires.
          Each element in the list corresponds to one LED.
          The length of this list is supposed to be 1 for a simple bulb,
          but can be longer for strips (one element per LED in the strip).
        - protocol: protocol identifier.
          2 = DRGB, 3 = DRGBW.
          Use "auto" to automatically pick DRGB or DRGBW based on provided pixels.
        - timeout_seconds: how long WLED stays in realtime mode after last packet.
        The frame is sent as a sequence of bytes formatted as follows:
        - byte 0: protocol identifier (2 = DRGB, 3 = DRGBW).
        - byte 1: how long WLED stays in realtime mode after last packet.
        - rest: depends on protocol.
        """

        # Set protocol
        if protocol=="auto":
            if len(pixels[0])==3: protocol = 2
            elif len(pixels[0])==4: protocol = 3
            else: raise Exception('Pixel format not recognized.')

        # Make header
        packet = bytearray([protocol, timeout_seconds])

        # Add RGB(W) values for each LED
        for pixel in pixels:
            pixel = [max(0, min(255, int(v))) for v in pixel]
            packet += bytes(tuple(pixel))

        # Send packet
        self.sock.send(packet)

    def send_drgb_frame(self, pixels, **kwargs):
        """
        Send DRGB frame to device.
        Input arguments:
        - pixels: list of (r, g, b).
          Each element in the list corresponds to one LED.
          The length of this list is supposed to be 1 for a simple bulb,
          but can be longer for strips (one element per LED in the strip).
        - kwargs: passed on to self.send_frame.
        The DRGB protocol sends a byte sequence formatted as follows:
        - byte 0: protocol identifier (2 = DRGB).
        - byte 1: how long WLED stays in realtime mode after last packet.
        - bytes 2,3,4: RGB of LED 0.
        - bytes 5.6.7: RGB of LED 1.
        - etc.
        """
        if any([len(pixel)!=3 for pixel in pixels]):
            raise Exception('Unrecognized pixel format.')
        self.send_frame(pixels, protocol=2, **kwargs)

    def send_drgbw_frame(self, pixels, **kwargs):
        """
        Send DRGBW frame to device.
        Input arguments:
        - pixels: list of (r, g, b, w).
          Each element in the list corresponds to one LED.
          The length of this list is supposed to be 1 for a simple bulb,
          but can be longer for strips (one element per LED in the strip).
        - kwargs: passed on to self.send_frame.
        The DRGBW protocol sends a byte sequence formatted as follows:
        - byte 0: protocol identifier (3 = DRGB).
        - byte 1: how long WLED stays in realtime mode after last packet.
        - bytes 2,3,4,5: RGBW of LED 0.
        - bytes 6,7,8,9: RGBW of LED 1.
        - etc.
        """
        if any([len(pixel)!=4 for pixel in pixels]):
            raise Exception('Unrecognized pixel format.')
        self.send_frame(pixels, protocol=3, **kwargs)
