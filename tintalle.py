# Main dispatcher


import argparse


if __name__=='__main__':

    # read command line args
    parser = argparse.ArgumentParser(description='Tintalle lights controller')
    parser.add_argument('-m', '--mode', default='cli', choices=['cli', 'web'],
                        help='Interface to start. Choose from "cli" or "web". Default: "cli".')
    parser.add_argument('--config', default='auto',
                        help='Device configuration')
    parser.add_argument('--scenes', default=None,
                        help='Set of preconfigured lighting scenes.')
    args = parser.parse_args()

    # start the requested interface
    # (imported here, so each mode only loads what it needs)
    if args.mode == 'web':
        raise Exception('Not yet implemented.')
        from web.server import run_server
        run_server(host=args.host, port=args.port)
    else:
        from cli.tintallecli import tintallecli_main
        tintallecli_main(device_config = args.config, scene_config=args.scenes)
