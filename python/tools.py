# Small shared utilities


# import external modules
import os
import sys
import yaml
import json
import time
import socket
import urllib.request


def get_http_info(http_address):
    '''Get info json over HTTP from a provided address'''
    api_path = '/json/info'
    endpoint = http_address + api_path
    req = urllib.request.Request(endpoint, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=3) as r: response = json.load(r)
    return response


def send_udp_frame(udp_address):
    '''Send a small frame over UDP to a provided address'''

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
    sock.connect(udp_address)
    sock.send(packet)
    sock.close()


def check_valid(host='127.0.0.1', http_port=8080, udp_port=21234, ddp_port=4048):
    '''
    Check if the provided address is valid,
    i.e. that there is a WLED device listening on it.
    Returns a dict with status for each port.
    '''

    # Set addresses
    http_address = "http://%s:%d" % (host, http_port)
    udp_address = (host, udp_port)
    ddp_address = (host, ddp_port)

    # Initialize result
    valid = {'http': -1, 'udp': -1, 'ddp': -1}

    # Send test frame over UDP
    # (do this first so get_info has to be called only once).
    send_udp_frame(udp_address)

    # Test http by making a small info request
    try:
        response = get_http_info(http_address)
        assert response["brand"].lower() == "wled"
        valid['http'] = 1
    except:
        valid['http'] = 0
        return valid

    # Also test UDP port using the same response from previous test
    try:
        assert int(response["udpport"]) == udp_port
        assert response["live"] and str(response["lm"])[:3].lower() == "udp"
        valid['udp'] = 1
    except:
        valid['udp'] = 0
        return valid

    # Return final result
    return valid
