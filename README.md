# CozyLife & Home Assistant 

CozyLife Assistant integration is developed for controlling CozyLife devices using local net, officially 
maintained by the CozyLife Team.


## Supported Device Types

- RGBCW Light
- CW Light
- Switch & Plug


## Install

1. Copy `custom_components/hass_cozylife_local_pull` to Home Assistant's `custom_components` directory and restart Home Assistant.
2. Open **Settings → Devices & services → Add integration → CozyLife Local Pull** and enter the plug's LAN IP address. Enter one address per line for multiple devices.
3. Open the device in Home Assistant to use its switch and see live power (W), current (A), and voltage (V). Availability depends on which readings the plug supports over local TCP port 5555.

A plug that reports a lifetime energy counter also exposes a **Total energy** sensor in kWh. For other metered plugs, create an **Integral** helper in Home Assistant using the **Power** entity as its input, with the **k** metric prefix and **hours** as the time unit. The helper accumulates kWh from the time it is created.

The integration also accepts existing YAML configuration:

```yaml
hass_cozylife_local_pull:
  ip:
    - "192.168.1.99"
```

The [CozyLife Smart Plug integration](https://github.com/PyanSofyan/ha-cozylife-smartplug) documents the local meter data points. It also offers a cloud fallback through CozyLife account authorization.

### Feedback
* Please submit an issue
* Send an email with the subject of hass support to info@cozylife.app

### Troubleshoot 
* Check whether the internal network isolation of the router is enabled
* Check if the plugin is in the right place
* View the output log of the plugin
* It is currently the first version of the plugin, there may be problems that cannot be found


### TODO
- Sending broadcasts regularly has reached the ability to discover devices at any time
- Support sensor device

### PROGRESS
- None
