# Lighting configurations

Some references:
- [Overview page](https://kno.wled.ge/interfaces/json-api/)
- [Effects](https://kno.wled.ge/features/effects/)
- [Palettes](https://kno.wled.ge/features/palettes/)

Notes:
- When sending a new state, only explicitly listed fields are updated;
  other ones keep their previous value (and are not reset to some kind of baseline).

## Dynamic scenes

A scene can keep changing after it is set, by adding a `dynamic` block
to its `common` settings and/or to a device (a block in a device replaces
the one in `common`). The rest of the scene is sent once as the starting state.
The animation stops as soon as another scene is set. If that scene is only applied
to some of the devices (web interface), the animation continues on the other ones.

```yaml
dynamic:
  mode: transition      # optional; how the devices are driven (default: transition)
  colors:               # required; [r, g, b] or [r, g, b, w] colours to drift between
    - [10, 90, 10, 0]
    - [200, 170, 20, 20]
  step: [2, 5]          # required; seconds per step, random between min and max (or one number)
  fade: 0.5             # optional; fraction of each step spent fading, the rest holds (default: 1)
  blend: true           # optional; pick random mixes of two colours instead of only
                        #           the listed ones (default: true)
  bri: [110, 200]       # optional; random brightness per step, between min and max
                        #           (default: brightness not animated)
  sync: false           # optional; true: all devices with this same block change together,
                        #           false: each device changes on its own (default: false).
                        #           note: only devices set at the same time are in sync.
```

Modes:
- `transition`: every step, a new target colour is sent over HTTP together with a one-off
  transition time, and the device fades to it by itself.
  Good for slow changes (steps of about a second or more).
