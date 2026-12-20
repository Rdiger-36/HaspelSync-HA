<p align="center">
  <img src="custom_components/haspelsync/icon.png" width="120" alt="HaspelSync icon" />
</p>

<h1 align="center">HaspelSync for Home Assistant</h1>

<p align="center">
  The Home Assistant integration for <a href="https://github.com/Rdiger-36/HaspelSync">HaspelSync</a>.<br/>
  Brings your Bambu Lab AMS slots, units and prints into Home Assistant, with a monitoring switch per printer.
</p>

<p align="center">
  <img src="https://img.shields.io/github/v/release/Rdiger-36/HaspelSync-HA?style=flat-square&label=version&color=blue" alt="version" />
  <img src="https://img.shields.io/badge/HACS-Custom-orange?style=flat-square&logo=home-assistant&logoColor=white" alt="HACS" />
  <img src="https://img.shields.io/badge/Home%20Assistant-compatible-41BDF5?style=flat-square&logo=home-assistant&logoColor=white" alt="Home Assistant" />
  <img src="https://img.shields.io/badge/license-GPL--3.0-green?style=flat-square" alt="license" />
  <img src="https://img.shields.io/badge/maintained-yes-brightgreen?style=flat-square" alt="maintained" />
</p>

<p align="center">
  <img src="https://img.shields.io/github/stars/Rdiger-36/HaspelSync-HA?style=flat-square&color=yellow" alt="stars" />
  <img src="https://img.shields.io/github/forks/Rdiger-36/HaspelSync-HA?style=flat-square&color=orange" alt="forks" />
  <img src="https://img.shields.io/github/issues/Rdiger-36/HaspelSync-HA?style=flat-square" alt="open issues" />
  <img src="https://img.shields.io/github/last-commit/Rdiger-36/HaspelSync-HA?style=flat-square&label=last%20commit" alt="last commit" />
</p>

---

> **Note:** This integration depends on a running [HaspelSync](https://github.com/Rdiger-36/HaspelSync) installation. Every state it shows comes from there.

## Features

* Toggle monitoring per printer directly from Home Assistant
* One sensor per AMS slot: filament, material, vendor, colour, remaining weight and the Spoolman link
* Humidity, temperature and drying state per AMS unit
* Print state, stage, progress, remaining time and expected end, plus connection sensors for the printer and for Spoolman
* A warning when the printer has no USB stick or SD card, or the sliced file cannot be read, since nothing is booked then
* Buttons to clear a finished print and to reconnect the printers
* Auto-detects all available printers from your backend
* Availability tracking: the entities show as unavailable if the backend is unreachable
* Multi-printer support: add multiple printers in one integration instance, and the same printer in several instances
* Fully translatable, English and German included

## Requirements

| Requirement | Description |
|---|---|
| [HaspelSync](https://github.com/Rdiger-36/HaspelSync) 1.3.0 or newer | The service this integration connects to, called the backend below. Known as bambulab-ams-spoolman-filamentstatus before 1.3.0. Older versions hand out neither API keys nor the tray details and the active slot this integration reads. 1.4.0 or newer adds the dryer state, the zones of the AMS 3H on an H3C, where a print's sliced file came from and the refill and external holder details; on an older backend those entities and attributes stay empty |
| An API key of that backend | The backend answers its API only to its Web UI and to callers carrying a key. Create one on the settings page of the backend, under **Network access** |
| [Spoolman](https://github.com/Donkie/Spoolman) | Filament management service |
| [HACS](https://hacs.xyz/) | Required for installation in Home Assistant |
| Home Assistant 2024.11 or newer | Older versions do not provide the config entry to the options flow, so editing the printer selection fails |

## Installation

To use this integration you need HACS. Copy the repository URL and add it as a custom repository in HACS. Then search for **HaspelSync** and install the integration.

```
https://github.com/Rdiger-36/HaspelSync-HA
```

## Updating from Bambu AMS Monitoring

This integration was called Bambu AMS Monitoring before version 1.2.0, and HaspelSync was called bambulab-ams-spoolman-filamentstatus before its 1.3.0. The rename changed the domain of the integration from `bambu_ams_monitoring` to `haspelsync`, and Home Assistant cannot move a configured integration from one domain to another, so the update is done by hand once:

1. Go to **Settings → Devices & Services**, open **Bambu AMS Monitoring** and delete every entry it has
2. In HACS, remove the Bambu AMS Monitoring repository and add this one as a custom repository, then install **HaspelSync**
3. If `custom_components/bambu_ams_monitoring` is still on disk afterwards, delete the folder and restart Home Assistant
4. Set up **HaspelSync** as described under Setup, with the same backend URL and printers

The entity IDs are built from the printer name and come out the same as before, `switch.ams_monitoring_<printer_name>` and `sensor.<printer>_print_state` for example, as long as the old entries were deleted first. Dashboards and automations keep working, and the recorder continues the history under the same IDs. The config entry itself, its API key and anything renamed by hand in the entity settings do not carry over.

## Setup

1. Go to **Settings → Devices & Services**
2. Click **Add Integration** and search for `HaspelSync`
3. Enter the base URL of your backend, for example:
   ```
   http://192.168.1.100:4000
   https://ams-server.example.com
   https://myserver.com/ams
   ```
4. Enter an API key of that backend. It is created on the backend settings page under **Network access**, starts with `ams_` and is shown only once, so copy it before closing the dialog
5. Select the printer(s) you want to monitor
6. Enjoy your toggle switch

## Configuration

After setup, you can edit the printer selection and the API key at any time:

1. Go to **Settings → Devices & Services**
2. Find **HaspelSync** and click **Configure**
3. Adjust your printer selection and save

The key field of that dialog starts empty and the stored key is never shown. Leave it empty to keep the key the integration already holds, and fill it in only to replace it, for example after the key was revoked in the backend. A key the backend rejects is not saved, so the form comes back with the error rather than leaving the integration with a key that cannot work.

## Entities

Every printer becomes one device, and every AMS unit a device of its own below it, the way ha-bambulab shows them. The slots of a unit sit on the unit, the external spool holders on the printer. All entities of a printer are polled together every 30 seconds, which is the pace the backend itself works at.

Per printer:

| Entity | Description |
|---|---|
| `switch.ams_monitoring_<printer_name>` | Enables or disables filament monitoring for this printer |
| `sensor.<printer>_print_state` | The G-code state, with job name, model title, layers and the grams per filament the print needs and has used so far as attributes. A filament split at an AMS refill is listed twice, before and after the switch, each with a `refill` block. `slice_source` says where the sliced file came from (`printer`, `cloud` or `upload`), `emptied_slots` the slots that ran empty during the print, and `holder_filaments` the filaments swapped by hand on the external holder with the spool named for each |
| `sensor.<printer>_active_slot` | The slot feeding the printing nozzle, with its filament as attributes. Empty while nothing is loaded |
| `sensor.<printer>_last_print` | How the last print ended, with its duration, what was booked on which spool and the printer's error as attributes. The error comes as the English log line and, under `error_details`, as Bambu Lab's sentence in the language of Home Assistant. `unbooked_reason` says why nothing was booked when no sliced file was read, and `ran_out` lists the spools an AMS refill ran empty while Spoolman still lists weight on them |
| `sensor.<printer>_print_progress` | The print progress in percent, derived from the layer count |
| `sensor.<printer>_print_stage` | What the printer is doing, for example heating the bed, while a print is active, with the stage number as an attribute |
| `sensor.<printer>_print_time_remaining` | Minutes the printer still expects to need |
| `sensor.<printer>_print_start` | When the backend first saw the print running |
| `sensor.<printer>_print_end` | The expected end, empty while paused |
| `sensor.<printer>_last_ams_update` | When the backend last processed AMS data of this printer |
| `sensor.<printer>_last_printer_message` | When the last MQTT message arrived, diagnostic |
| `sensor.<printer>_backend_version` | The backend version, with mode and Spoolman URL as attributes, diagnostic |
| `binary_sensor.<printer>_printer_connection` | Whether the backend holds the MQTT connection, with the exact state as an attribute |
| `binary_sensor.<printer>_spoolman_connection` | Whether the backend reaches Spoolman, diagnostic |
| `binary_sensor.<printer>_needs_attention` | On when any slot reports an error or waits for an action, with the slot list as attributes |
| `binary_sensor.<printer>_usb_stick_or_sd_card_missing` | On when the printer reports no storage. The sliced file is read from it, so only a cloud print, whose file comes from its cloud link, is booked without it |
| `binary_sensor.<printer>_sliced_file_missing` | On when the backend could not read the sliced file of the running job, with the reason as attributes: `kind` is `connection`, `cloudExpired`, `joined` (the print was already running when the backend connected) or `missing`, `reason` the printer's own answer. The file can then be uploaded in the backend Web UI |
| `button.<printer>_clear_print_result` | Clears a finished print at once instead of after its countdown. Refused while a print is active, which is reported in the language of Home Assistant |
| `button.<printer>_reconnect_printers` | Rebuilds the MQTT connections of every printer of the backend without a restart |

Per AMS unit, for example A, on the device of that unit:

| Entity | Description |
|---|---|
| `sensor.<printer>_ams_a_humidity` | Humidity in percent. On an AMS 3H, whose readings come per zone, the reading of its ordinary zone, with every zone as the `zones` attribute |
| `sensor.<printer>_ams_a_humidity_level` | The level 1 to 5 the AMS shows as drop icons, diagnostic |
| `sensor.<printer>_ams_a_temperature` | Temperature inside the unit |
| `binary_sensor.<printer>_ams_a_drying` | On while the unit is drying, with target temperature, duration, state and phase as attributes |
| `sensor.<printer>_ams_a_drying_remaining` | Minutes of drying left |
| `sensor.<printer>_ams_a_drying_status` | What the dryer is doing: off, checking, drying, cooling, stopping, error, heater out of control or testing, with `phase` (heating or dehumidify) as an attribute |

The last three exist only on a unit with a dryer, an AMS 2 Pro, an AMS HT or an AMS 3H. An AMS 3H, unit E of an H3C, also carries `sensor.<printer>_ams_e_drying_zone_humidity` and `sensor.<printer>_ams_e_drying_zone_temperature`, the readings of its two drying slots. An AMS Lite reports no readings at all, so it has none of these entities while its slots are still there.

Per AMS slot, for example A1 on the device of unit A, and for the external spool holder on the printer:

| Entity | Description |
|---|---|
| `sensor.<printer>_ams_a_slot_a1` | The filament in the slot, with everything known about it as attributes, see below |
| `sensor.<printer>_ams_a_slot_a1_remaining_weight` | Grams left, from Spoolman where the slot is linked |
| `sensor.<printer>_ams_a_slot_a1_remaining` | The same figure in percent |
| `binary_sensor.<printer>_ams_a_slot_a1_problem` | On when the backend reports an error for the slot or the spool is archived |
| `binary_sensor.<printer>_ams_a_slot_a1_action_required` | On when a spool has to be created, merged or assigned in the backend Web UI |
| `binary_sensor.<printer>_ams_a_slot_a1_linked_to_spoolman` | Whether the slot is linked by RFID tag or by a manual assignment, diagnostic |

The slot sensor carries the attributes ha-bambulab gives a tray under the same names where both have the value, so a card written for one reads the other:

| Attributes | Source |
|---|---|
| `active`, `empty`, `name`, `type`, `color`, `colors`, `filament_id`, `remain`, `tray_weight`, `tray_uuid` | What the AMS reports for the slot. Colours as `#RRGGBB` |
| `tag_uid`, `tray_diameter`, `nozzle_temp_min`, `nozzle_temp_max`, `bed_temp`, `dry_temp`, `dry_time`, `k_value` | The RFID tag and the printer's filament table. Empty where the printer reports nothing, `k_value` and `bed_temp` on most slots for example |
| `preset_name`, `preset_vendor`, `sub_brand` | The filament profile, learned by the backend from a sliced file |
| `remaining_weight`, `remaining_percentage`, `total_weight` | The figure the backend dashboard shows |
| `spool_id`, `spoolman_filament_id`, `spoolman_initial_weight`, `spoolman_filament_weight`, `spoolman_color`, `spoolman_colors` | The linked Spoolman spool |
| `connected_via_tag`, `connected_via_mapping`, `assigned_automatically`, `archived`, `action`, `error` | How the slot is linked and what the backend wants done with it |

Slots and AMS units appear as soon as the backend reports them, so a unit plugged in later brings its entities with it without a reload.

The switch reflects the actual monitoring state from the backend and updates automatically.

The same printer may be configured in more than one integration instance, and the same backend may be added more than once. Each instance creates its own switch, so the second one is named `switch.ams_monitoring_<printer_name>_2`. All switches of a printer control the same backend state and follow each other on the next update.

## Troubleshooting

**Config flow fails to load**
Make sure the backend is reachable at the URL you entered and responds at `/api/printers`.

**Home Assistant asks to re-authenticate the integration**
The backend answered with HTTP 401, which means it does not accept the API key any more: the key was revoked, or the backend was updated to 1.3.0 while this integration still held none. Create a key under **Network access** on the backend settings page and enter it in the dialog Home Assistant shows. Nothing else about the entry changes, and every entity keeps its history.

**The backend refuses the host name**
Backend 1.3.0 and newer answers only under its IP address, `localhost`, a `.local` name and the host names listed under **Allowed host names** on its settings page. Everything else is answered with HTTP 403, which the setup dialog reports as a refused host name and the log as a failed update. Add the name there, or enter the backend by its IP address.

**Entities show as unavailable**
Either the backend is not reachable, or it does not know the printer ID the entity was configured with. Check that the service is running and that the URL and port are correct:

```
curl -H "Authorization: Bearer ams_your_key" http://<backend>:4000/api/printers
```

The IDs in that answer are the ones the backend accepts. An ID left over from an earlier version of this integration is corrected automatically when the integration loads, so a reload of the integration is worth trying before anything else.

**Slot or AMS entities are missing**
The backend reports slots only after its first AMS update, and it reports environment readings only for an AMS that has them. Turn monitoring on, wait for one update interval, and check what the backend answers:

```
curl -H "Authorization: Bearer ams_your_key" http://<backend>:4000/api/spools/<printer-id>
```

**Changes after editing printers do not take effect**
The integration reloads automatically after saving. If not, restart Home Assistant manually.

## Related Projects

* [HaspelSync](https://github.com/Rdiger-36/HaspelSync): the service this integration depends on
* [Spoolman](https://github.com/Donkie/Spoolman): filament inventory management
