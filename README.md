# Tintalle

Smart WLED controller.


### Introduction

Tintalle is a custom controller for smart coloured LED lights.
It finds WLED-compatible devices on the local wifi network
and configures them with user-built lighting scenes.

Tintalle comes both with a command line interface for hardcore users (currently underdeveloped, WIP),
and a graphical interface in the web browser for regular people.
The web interface allows multiple devices to connect to the same controller,
simply by flashing a QR code, so the controller can be operated from any device
connected to the same local network.


### Installation

Clone this repository in a location of your choice as follows:

```
git clone https://github.com/LukaLambrecht/Tintalle.git
```

Install the required packages in a python virtual environment as follows:

```
./install.sh
```


### How to run

For the most basic case, run as follows:

./tintalle.sh

Do `./tintalle.sh -h` to see a list of all options. In particular, you can choose between the command line and graphical web interfaces.


### Command line interface

Start Tintalle in the command line interface mode as follows:

```
./tintalle.sh
```

(or add `--mode cli` to be explicit).

You should see something like this:

<img src="docs/screenshots/tintalle_cli.png" width="1000"/>

The `set on` and `set off` commands switch all connected WLED devices between on and off, as follows (using an emulator here):

<img src="docs/screenshots/tintalle_cli_on.png" width="600"/>

<img src="docs/screenshots/tintalle_cli_off.png" width="600"/>


### Web interface

Start Tintalle in graphical (web) interface mode as follows:

```
./tintalle.sh --mode web
```

Notes:
- By default, only the device that runs Tintalle can connect to its server.
If you want the option to connect other devices, add the --host all option.
Note: this implies all users on your local network can connect to this Tintalle instance.
- By default, only the "on" and "off" configs are loaded.
To add more, use `--scene_configs <path to scene config yaml files>`.

The interface looks like this:

<img src="docs/screenshots/tintalle_web.png" width="1000"/>

The "sea" config chosen here lets the WLED bulbs transition smoothly between shades of blue and purple,
as shown here (using an emulator):

<img src="docs/screenshots/tintalle_web_sea.png" width="600"/>

Click the button in the upper right hand corner to show a QR code;
you can scan this QR code with your phone to connect to the same web server and control Tintalle from there.
For devices without a camera, you can enter the shown address manually in the address bar in you web browser.


### Device and scene configs

Tintalle works with two configuration files:
- Device config: list of WLED devices with their IP address and port number.
See [configs/devices](configs/devices) for examples.
This is optional, since one can also scan for all WLED compatible devices on the local network instead of providing an explicit configuration.
- Scene config(s): a configuration file describing how the WLED devices should behave (colours, transitions, brightness, etc).
See [configs/scenes](configs/scenes) for examples.
A default "on" and "off" configuration are added at startup automatically.

### Desktop icon

As an alternative to typing `./tintalle.sh <options>`, you can install a simple clickable Tintalle icon,
which will appear on the desktop and in the application menu.
To install this icon, run the following command:

```
./install-launcher.sh
```

Clicking the icon does the same as `./tintalle.sh --mode web --host all --scene_configs configs/scenes`:
it opens a terminal window (showing the address and QR code) and the web page.
Close the terminal window to stop Tintalle.
Only one instance of the web interface runs at a time: clicking the icon again (or running ./tintalle.sh --mode web again)
while Tintalle is running, simply reopens the existing page in the browser.
Use `./install-launcher.sh --remove` to remove the icon again, and rerun `./install-launcher.sh` in case you moved the Tintalle directory.


### Guidelines for remote access

Tintalle was originally meant to run in minimalistic environments, in particular a Raspberry Pi with a tiny touchscreen attached.

For setting up Tintalle (`./install.sh`, `./install-launcher.sh`), updating it (e.g. with `git pull`),
the easiest way is via wireless ssh access over a local network from a computer.

Once set up, no connection is needed and everything can be run with simple taps on the Pi's touchscreen.
