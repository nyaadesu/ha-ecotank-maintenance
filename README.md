# EcoTank Maintenance for Home Assistant

Prints a colour test page on your inkjet printer once a week, so the ink
feeders and nozzles don't dry out from lack of use. Built for Epson EcoTank
printers, but works with any network printer that accepts JPEG, PDF or PWG Raster over
IPP (AirPrint/IPP Everywhere), including CUPS queues.

No add-ons, no CUPS server, no cloud: Home Assistant talks IPP directly to
the printer, and the test pages are generated at runtime with Pillow.

## Installation via HACS (custom repository)

> The GitHub repository must be **public** for HACS to install from it.

1. In Home Assistant, open **HACS**.
2. Open the **⋮** menu (top right) → **Custom repositories**.
3. Add `https://github.com/nyaadesu/ha-ecotank-maintenance` with type
   **Integration**, then click **Add**.
4. Find **EcoTank Maintenance** in HACS and click **Download/Install**.
5. **Restart Home Assistant.**
6. Go to **Settings → Devices & services → Add integration** and search for
   **EcoTank Maintenance**. Your printer may also be discovered
   automatically (it will appear as a discovered device to configure).

### Manual installation

Copy `custom_components/ecotank_maintenance/` into your HA config's
`custom_components/` folder, restart, and add the integration as above.

## Setup

- **Printer picker:** adding the integration browses your network for IPP
  printers for a few seconds — just pick yours from the list. HA may also
  discover it automatically and offer it under Devices & services. Give
  the printer a fixed IP (DHCP reservation) so it stays reachable.
- **Manual:** if nothing is found (or for a CUPS queue), choose "Enter
  address manually" and enter a name, the printer's IP/hostname, port
  `631`, and IPP
  path `/ipp/print`. For a CUPS queue, use the CUPS host and path
  `/printers/<queue-name>`; the PDF page is sent and CUPS converts it.
- Setup validates the printer over IPP and requires `image/jpeg`,
  `application/pdf` or `image/pwg-raster` support. Budget EcoTanks
  without AirPrint (e.g. ET-1810) accept only PWG Raster directly; the
  integration generates it, so no CUPS queue is needed for them either.

Leave the printer in standby with plain A4 loaded. Don't switch it off at
the wall — parking the head properly is part of keeping nozzles sealed.

## How the schedule works

Every day at the configured time, the integration checks when the test page
last printed *successfully*. If that's at least the configured interval
(default 7 days) ago — or never — it prints. So:

- HA or the printer being off on the day doesn't skip a week; it prints
  the next day instead.
- A failed print sends a persistent notification and retries the next day.
- **Print test page now** always prints and re-anchors the schedule, so
  your first manual print picks the weekday it lands on.

## Entities

One device per printer, with:

| Entity | What it does |
|---|---|
| Weekly test page (switch) | Enable/disable the scheduled print |
| Test page style (select) | Light / Standard / Full purge / Nozzle lines |
| Print time (time) | Time of day for the daily due-check |
| Print test page now (button) | Print immediately |
| Check printer (button) | IPP status check, result as a notification |
| Last printed (sensor) | Timestamp of the last successful print |
| Last result (sensor) | Outcome of the most recent print/check |

Page style, print time, interval in days, and enabled are also available
in the integration's **Configure** (options) dialog.

## Page styles

- **Light** — thin CMYK/RGB strips and fine lines; minimal ink, just keeps
  it moving.
- **Standard** — balanced bands, grey ramp, fine lines (~53% inked).
- **Full purge** — tall solid CMYK bands, a full-saturation rainbow sweep
  and a 12-hue patch grid (~82% inked). The default; let the sheet dry
  before stacking, and expect thin paper to cockle slightly.
- **Nozzle lines** — repeated fine line patterns; broken lines pinpoint
  missing nozzles without using much ink.

## Reading the sheet

Every band should be solid and even. If a colour is missing or streaky:
run the printer's **nozzle check** first, then **one** head cleaning, then
print the test page again. Repeated cleanings waste a lot of ink into the
waste pad — don't chain them.

## Troubleshooting

- **Printer not discovered:** it must be on the same network/VLAN as HA
  (mDNS doesn't cross VLANs without a reflector), and advertise JPEG, PDF or
  PWG Raster in its IPP `pdl`. Manual setup always works.
- **Cannot connect:** check the IP/port/path, that the printer is awake,
  and that no IP filter on the printer blocks Home Assistant.
- **Unsupported format:** the printer only accepts URF/PWG raster. Put a
  CUPS queue in front of it and add that instead.
- **Nothing prints at the scheduled time:** check the switch is on, the
  Last printed sensor, and the Last result sensor/notification for errors.

## Requirements

Home Assistant 2024.11 or newer. No extra Python packages (Pillow ships
with HA core).

## License

MIT. Not affiliated with Epson; EcoTank is a trademark of Seiko Epson
Corporation.
