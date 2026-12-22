# Scan for devices on the local network


import os
import sys
import yaml
import json
import time
import socket
import ipaddress
import urllib.request
from zeroconf import Zeroconf, ServiceBrowser
from concurrent.futures import ThreadPoolExecutor, as_completed


### helper functions


def find_local_network(prefix=24):
    '''Find the local network this device is on'''
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # make a test connection to get the ip address
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
    finally:
        s.close()
    return ipaddress.ip_network(f"{ip}/{prefix}", strict=False)


def probe(ip, port, connect_timeout=0.5, http_timeout=1.5):
    '''Probe a given port on a given ip address'''

    # first try a very quick connection without HTTP traffic,
    # to rule out non-existing addresses or closed ports.
    try:
        with socket.create_connection((ip, port), timeout=connect_timeout):
            pass
    except OSError: return None

    # try HTTP connection querying the /json/info endpoint
    try:
        url = f"http://{ip}:{port}/json/info"
        with urllib.request.urlopen(url, timeout=http_timeout) as r:
            info = json.load(r)
    except (OSError, ValueError): return None

    # check if the device is a WLED
    if isinstance(info, dict) and info.get("brand") == "WLED": return info
    return None


### finders


def find_wleds_mdns():
    '''
    Scan for WLED devices on the local network using mDNS
    '''
    # Stub; to complete with real hardware (doesn't work with emulator)
    zc = Zeroconf()
    browser = ServiceBrowser(zc, "_http._tcp.local.", None)
    time.sleep(2)
    zc.close()


def find_wleds_http(max_workers = 64):
    '''
    Scan for WLED devices on the local network via HTTP pings
    '''
    
    # find local network and its connected hosts
    network = find_local_network()
    hosts = network.hosts()

    # set targets to scan
    # note: use (found hosts, port 80) for real devices,
    # and (localhost, port 8000 - 8100) for the emulator
    targets = [(str(host), 80) for host in hosts]
    targets += [('127.0.0.1', port) for port in range(8000, 8100)]

    # run the probes in parallel
    found = []
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        jobs = {ex.submit(probe, ip, port): (ip, port) for ip, port in targets}
        for job in as_completed(jobs):
            info = job.result()
            if info is not None:
                ip, port = jobs[job]
                found.append((ip, port, info))
    return found


def find_wleds():
    '''
    Scan for WLED devices on the local network
    '''

    # this is a stub, for now just calls the http scan
    return find_wleds_http()
