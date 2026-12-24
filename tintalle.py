# Main dispatcher


import argparse


if __name__=='__main__':

    # read command line args
    parser = argparse.ArgumentParser(description='Tintalle lights controller')
    parser.add_argument('-m', '--mode', default='cli', choices=['cli', 'web'],
                        help='Interface to start. Choose from "cli" or "web". Default: "cli".')
    parser.add_argument('--host', default='localhost',
                        help='Address to listen on (web mode only).'
                        +' You can use "localhost" as an alias for 127.0.0.1:'
                        +' a virtual loopback connection inside this device'
                        +' (requires no network, remote connection disabled).'
                        +' You can also use "all" as an alias for 0.0.0.0:'
                        +' listen to all addresses, both the localhost and the'
                        +' current IP address on local network.'
                        +' Default: "localhost".')
    parser.add_argument('--port', default='auto',
                        help='Port to listen on (web mode only).'
                        +' You can use "auto" to pick a free port automatically.'
                        +' Default: "auto".')
    parser.add_argument('--no-browser', action='store_true',
                        help='Do not open the page in a browser automatically (web mode only).')
    parser.add_argument('-d', '--device_config', default='auto',
                        help='Device configuration yaml file (default: auto-detect devices).')
    parser.add_argument('-s', '--scene_configs', default=None, nargs='+',
                        help='Set of preconfigured lighting scenes (default: on/off built-ins).')
    args = parser.parse_args()

    # start the requested interface
    # (imported here, so each mode only loads what it needs)
    if args.mode == 'web':
        from web.server import run_server
        run_server(host=args.host, port=args.port, open_browser=not args.no_browser,
                   device_config = args.device_config,
                   scene_configs = args.scene_configs)
    else:
        from cli.tintallecli import tintallecli_main
        tintallecli_main(device_config = args.device_config,
                         scene_configs = args.scene_configs)
