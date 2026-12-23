# Command line interface to the Tintalle light controller


# import external modules
import os
import sys
import random
import readline
from functools import partial

# import local modules
thisdir = os.path.dirname(__file__)
topdir = os.path.abspath(os.path.join(thisdir, '..'))
sys.path.append(topdir)
from python.scenes import Scenes
from python.controller import Controller


def set_scene(controller, scenes, scene_name=None):
    '''
    Set a specified scene on specified devices.
    If no scene is provided, it is requested in a prompt.
    '''

    # get scene
    if scene_name is None:
        # todo: improve prompt
        print(f'Give scene name. Choose from {scenes}')
        scene_name = input()
    try: scene = scenes.scenes[scene_name]
    except Exception as exc:
        print(f'Scene name "{scene_name}" not recognized.')
        return

    # set scene
    controller.set_scene(scene)

    
def tintallecli_main(device_config, scene_configs):
    '''
    Main CLI event loop
    '''

    # print welcome
    print('--- Welcome to Tintalle ---')

    # initialize the controller
    print('Building controller...')
    controller = Controller.from_device_config(device_config)
    wled_names = list(controller.wleds.keys())
    print('Found following device configuration:')
    print(controller)

    # initialize the scene definitions
    print('Building scenes...')
    scenes = Scenes.from_yaml(scene_configs, wled_names=wled_names)
    print('Found following scene configuration:')
    print(scenes)

    # patch: replace "all" by real device names
    # (move this into Scenes class later)
    for scene_name, scene in scenes.scenes.items():
        if 'all' in scene.keys():
            settings = scene.pop('all')
            for wled_name in controller.wleds.keys():
                scene[wled_name] = settings

    # define commands and their actions
    commands = {
        "set": (partial(set_scene, controller, scenes), "set [scene name]", "Set a scene"),
        "q": (None, "q", "Quit")
    }

    # print allowed commands
    print('Instructions:')
    for cmd, (func, disp, doc) in commands.items():
        print(f'  - "{disp}" -> {doc}')

    # enter waiting loop for new commands
    while (cmd := input("\r> ").strip()) != "q":
        # parsing
        cmd = cmd.strip()
        cmd = ' '.join(cmd.split())
        # strip modifiers
        basecmd = cmd
        kwargs = {}
        if ' ' in cmd:
            basecmd, modifiers = cmd.split(' ', 1)
            # switch
            if basecmd == 'set': kwargs["scene_name"] = modifiers
        # pick correct action to perform
        if basecmd in commands.keys():
            func, disp, doc = commands[basecmd]
            if func is None:
                print('Error: not yet implemented; skipping.')
                continue
            # execute chosen action
            func(**kwargs)
        else:
            print(f'Error: command "{cmd}" not recognized; skipping.')
            continue

    # close
    controller.close()
