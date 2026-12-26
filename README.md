# Frame Dashboard

Turn your Samsung The Frame into a context-aware Home Assistant display without losing what makes The Frame special: the artwork.

Frame Dashboard is a custom Home Assistant integration that renders useful household information directly onto photographs or artwork and displays the result on a Samsung The Frame TV in Art Mode.

> **Compatibility:** Frame Dashboard has been tested on a limited number
> of Samsung The Frame models and firmware versions.
> Compatibility reports are welcome.

![Frame Dashboard showing weather, calendar events and household reminders over a landscape painting](docs/images/dashboard-example.jpg)

*Rendered using the included [example configuration](examples/dashboard.yaml) with Gudvangen (1839) by Thomas Fearnley.*

## Features

- Native Home Assistant integration — no separate server or container required.
- Local rendering of 3840 × 2160 images.
- Adaptive layouts for landscape and portrait images.
- Configurable backgrounds, typography, alignment and panel appearance.
- Fixed, random and sequential background image selection.
- Independent dashboard refresh and background rotation intervals.
- Optional event-driven updates based on entity states and attributes.
- Home Assistant Jinja templates for dynamic information.
- Calendar agendas and conditional content.
- Automatic hiding of empty sections.
- Local image previews without communicating with the TV.
- Native Home Assistant controls and runtime status sensors.
- Automatic publication while the TV is in Art Mode.
- Respect for manually selected artwork.
- Restoration of the original artwork.
- Automatic management of uploaded dashboard images, with safeguards
  against unintended artwork deletion.

## Design philosophy

Frame Dashboard is designed to complement artwork, not replace it with a
wall of information.

Useful information might include:

- Today's date and weather.
- Upcoming family calendar events.
- Household reminders.
- Finished laundry or dishwasher cycles.
- Waste collection reminders.
- Relevant weather changes.
- Energy-related recommendations provided by Home Assistant.

You decide what information is relevant to your household.

Frame Dashboard does not implement its own weather forecasting, energy
optimization or appliance monitoring. Instead, it presents information
from your existing Home Assistant integrations and templates.

### Adaptive layouts

Frame Dashboard automatically adapts its layout to the background
image. When an overlay would require excessive cropping or upscaling,
the artwork is displayed alongside the information panel instead.

![Frame Dashboard with an adaptive side panel](docs/images/dashboard-sidebar-example.jpg)

*The same example configuration with Mountainous Landscape with a Waterfall, Norway (1817) by Johan Christian Dahl.*

## How it works

1. Load a background image from the configured local image library.
2. Evaluate Home Assistant templates and calendar information.
3. Arrange the visible dashboard components.
4. Render a high-resolution JPEG.
5. Upload and select the image using the Samsung Art Mode API.

Before automatic rendering, Frame Dashboard checks whether the TV is
available and whether publication is appropriate.

Additional checks are performed before uploading and selecting artwork.

The integration does not intentionally wake the TV or switch it from
normal television viewing into Art Mode.

## Compatibility

Frame Dashboard requires a Samsung The Frame TV with a compatible,
network-accessible Art Mode API.

### Tested environment

| Device | Details |
| --- | --- |
| Samsung The Frame 55-inch (2026) | TQ55LS03HWUXXC |
| Art Mode API | 6.0.0.0 |
| Home Assistant | 2026.12.3 |
| Home Assistant hardware | Home Assistant Green |

Other models may work, but have not yet been verified.

When reporting compatibility, please include:

- TV model and model year.
- TV firmware version.
- Art Mode API version, if known.
- Home Assistant version.
- Whether preview generation, publication, automatic updates and artwork
  restoration work.

The integration uses the
[samsungtvws](https://github.com/xchwarze/samsung-tv-ws-api)
library to communicate with the TV.

## Installation

### HACS

Frame Dashboard can be installed through HACS as a custom repository.

1. Open HACS in Home Assistant.
2. Open the custom repositories dialog.
3. Add `https://github.com/appel1/ha-frame-dashboard` with category
   **Integration**.
4. Download Frame Dashboard.
5. Restart Home Assistant.

Frame Dashboard is not currently included in the default HACS repository list.

### Manual installation

1. Download and extract the source archive from the
   [releases page](https://github.com/appel1/ha-frame-dashboard/releases).
2. Copy the `custom_components/frame_dashboard` directory into your
   Home Assistant `config/custom_components` directory.
3. Restart Home Assistant.

The resulting directory structure should include:

```text
config/
└── custom_components/
    └── frame_dashboard/
        ├── __init__.py
        ├── manifest.json
        └── ...
```

## Getting started

### 1. Add the integration

In Home Assistant, navigate to:

**Settings → Devices & services → Add integration → Frame Dashboard**

Enter the IP address or hostname of your Samsung The Frame TV.

Make sure the TV is accessible from Home Assistant.

### 2. Add background images

Create the following directory:

```text
/media/frame_dashboard/
```

Add one or more JPEG or PNG images.

The background directory and whether to include subdirectories can be
configured through the integration options.

For best results, use high-resolution photographs or artwork.

### 3. Create a dashboard configuration

Create the following file:

```text
/config/frame_dashboard/dashboard.yaml
```

Start with a simple configuration:

```yaml
background:
  fit: adaptive

overlay:
  theme: adaptive
  position: auto

items:
  - type: heading
    text: "{{ now().strftime('%d %B') }}"
    subtitle: "{{ now().strftime('%A') }}"

  - type: divider

  - type: text
    text: "Welcome home"
```

Additional examples are available in the
[examples](examples/) directory.

See the [configuration reference](docs/configuration.md)
for available components and options.

### 4. Generate a preview

Run the following action in Home Assistant:

```yaml
action: frame_dashboard.preview
```

The generated image is saved to:

```text
/media/frame_dashboard_previews/preview.jpg
```

Preview generation does not require the TV to be available.

Dashboard YAML changes are picked up the next time an image is rendered.
A Home Assistant restart is not required for these changes.

Optional [update triggers](docs/configuration.md#update-triggers)
allow relevant entity changes to request updates between regular
refreshes. This is useful for media playback, appliance status and
other time-sensitive information.

### 5. Display the dashboard

Put the TV into Art Mode and use the integration's dashboard activation
switch to enable automatic updates.

Alternatively, publish a single dashboard image using:

```yaml
action: frame_dashboard.publish
```

## Dashboard controls

The integration exposes native Home Assistant entities for controlling
and monitoring the dashboard.

### Controls

| Control | Purpose |
| --- | --- |
| Enable dashboard | Enable or disable automatic publication |
| Image mode | Fixed, random or sequential image selection |
| Background image | Select the background for fixed image mode |
| Refresh interval | How often dashboard information is refreshed |
| Rotation interval | How often the background image changes |
| Refresh image library | Rescan the configured background directory |
| Refresh dashboard | Render and publish the dashboard immediately |
| Next image | Advance to another background |
| Generate preview | Render an image without contacting the TV |
| Restore artwork | Stop automatic updates and restore original artwork |

### Runtime information

The integration also exposes sensors for:

- Dashboard status.
- Current background image.
- Last successful update.
- Next scheduled update.
- Next scheduled background rotation.
- Last error.

Entity names may vary depending on your Home Assistant language and
entity configuration.

## Home Assistant actions

### frame_dashboard.preview

Generate a preview without communicating with the TV.

```yaml
action: frame_dashboard.preview
data:
  filename: "landscape.jpg"
```

### frame_dashboard.publish

Render and display the dashboard. The TV must already be in Art Mode.

```yaml
action: frame_dashboard.publish
data:
  filename: "landscape.jpg"
```

For both actions, `filename` is optional and is relative to the configured
background directory.

### frame_dashboard.restore

Disable automatic dashboard updates and restore the original artwork.

```yaml
action: frame_dashboard.restore
```

### frame_dashboard.acknowledge_pending_upload

Clear the persistent safety lock after an uncertain artwork upload.

This action requires administrator access when invoked by a Home
Assistant user.

Inspect the TV artwork library before using this action.

Alternatively, use the **Acknowledge uncertain upload** button
under Configuration on the Frame Dashboard device page.
The button is available only while an uncertain upload is pending
and requires an administrator user.

```yaml
action: frame_dashboard.acknowledge_pending_upload
```

This action does not delete artwork, claim ownership of unregistered
images or immediately publish a new dashboard. Automatic publication
may resume at the next scheduled update if enabled.

## Artwork management

Frame Dashboard is designed to coexist with the normal Art Mode
experience.

### Artwork ownership

The integration remembers the artwork displayed before taking over
the screen and persistently tracks the images it uploads.

Ownership verification uses both the artwork identifier and metadata
reported by the TV, including the image date, dimensions and content type.

Before deleting previously uploaded artwork, the integration verifies
that its metadata still matches the recorded metadata.

The integration protects the original artwork and the currently
displayed image during cleanup.

Images with missing or conflicting ownership metadata are not
automatically deleted.

### Manual artwork selection

Automatic updates respect manually selected artwork. If the integration
detects that unrelated artwork has been selected, automatic publication
is paused until explicitly resumed.

To resume automatic publication, turn the dashboard activation switch
off and on again, or explicitly publish the dashboard using the
Refresh dashboard control while automatic updates are enabled.

When the TV is unavailable or not in Art Mode, automatic publication
waits and retries later, subject to the upload safety checks.

### Upload safety

Frame Dashboard limits the number of tracked dashboard images to five.

If this limit is reached, the integration attempts safe cleanup before
allowing another upload. Publication is blocked if cleanup cannot free
sufficient space.

This is an integration safety limit, not a Samsung storage limit.

Before starting an upload, the integration persistently records that
an upload is pending. This marker is cleared when the uploaded image
has been verified and its ownership metadata has been saved.

If an upload has an uncertain outcome, further uploads are blocked,
including after a Home Assistant restart.

Inspect the TV artwork library and press **Acknowledge uncertain upload**
under Configuration on the Frame Dashboard device page, or use
`frame_dashboard.acknowledge_pending_upload` to clear the safety lock.

Unused or unregistered dashboard images may need to be removed manually.
The integration does not automatically claim ownership of these images.

### Integration reload and shutdown

During integration unload, new publication actions are rejected and
ongoing publication operations are allowed to finish.

An unload may therefore need to wait for an ongoing TV operation or
its connection timeout.

### API limitations

Artwork management depends on the behaviour of the Samsung Art Mode API.
Metadata verification reduces the risk of incorrect artwork ownership
but is not a cryptographic proof of image identity.

Unexpected API responses, interrupted uploads or connection failures
may leave unused dashboard images on the TV.

## Network requirements

Home Assistant must be able to communicate directly with the TV over
the local network.

The integration uses the Samsung Art Mode WebSocket API on TCP port 8002.
Image uploads may also require additional connections negotiated by
the TV.

If the TV and Home Assistant are on separate VLANs, routing and firewall
rules must allow the required communication.

Some Samsung TVs may behave differently when connections originate
outside their local subnet.

Do not expose the TV's Art Mode API directly to the internet.

## Troubleshooting

### The TV cannot be reached

- Verify the TV's IP address or hostname.
- Check network connectivity and firewall rules.
- Confirm that the TV supports the Art Mode API.
- Check whether the TV requires connection authorization.

### The dashboard is not updating

- Confirm that automatic updates are enabled.
- Make sure the TV is in Art Mode.
- Check the dashboard status and last error sensors.
- Check whether manually selected artwork has paused automatic updates.

### Publication is blocked after an uncertain upload

- Disable automatic dashboard updates while investigating.
- Inspect the TV artwork library for unused dashboard images.
- Remove unwanted images manually if necessary.
- As an administrator, press **Acknowledge uncertain upload** under
  Configuration, or run `frame_dashboard.acknowledge_pending_upload`.
- Enable automatic updates or explicitly publish the dashboard again.

### The preview cannot be generated

- Verify that the dashboard YAML file exists.
- Check the YAML syntax and Home Assistant templates.
- Verify that the background directory contains supported images.
- Check the Home Assistant logs.

### Enable debug logging

```yaml
logger:
  logs:
    custom_components.frame_dashboard: debug
    samsungtvws: debug
```

When reporting issues, remove personal information, network addresses
and authentication data from logs and configuration files.

## Current limitations

- Dashboard content is configured using YAML.
- Only one configured TV is currently supported.
- The displayed dashboard is a static image, not an interactive interface.
- Automatic updates depend on the availability and behaviour of the
  Samsung Art Mode API.

## Development

The project uses Python 3.14 for development.

Create a virtual environment and install the development dependencies:

```bash
python3.14 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

Run the tests:

```bash
python -m unittest discover -s tests -v
```

Run the linter:

```bash
ruff check .
```

Contributions, compatibility reports and bug reports are welcome.

## Security and privacy

- Use Frame Dashboard on a trusted local network. The integration
  communicates directly with the configured TV using the Samsung
  Art Mode API. Do not expose the TV's API ports to the internet.
- Treat the TV and its network responses as trusted. Artwork
  ownership checks are safeguards against accidental modification,
  not a cryptographic security boundary.
- Dashboard configuration and Home Assistant templates are trusted
  administrator-controlled configuration.
- Generated previews and artwork uploaded to the TV may contain
  personal information, including calendar events, household status,
  and other configured sensor values. Consider who can access your
  media directory and view artwork on the TV.
- Internal service calls without a user context may acknowledge
  uncertain uploads without an administrator user.
- Review logs before sharing them publicly. The Samsung communication
  library may log authentication tokens, network addresses, and API
  responses, particularly when verbose logging is enabled.

## License

Frame Dashboard is licensed under the MIT License. See [LICENSE](LICENSE) for details.

The bundled DejaVu fonts are distributed under their respective license.
See the [font license](custom_components/frame_dashboard/fonts/LICENSE.txt).

The bundled Material Symbols Outlined font and icon mappings are
Copyright 2026 Google LLC and distributed under the
[Apache License 2.0](custom_components/frame_dashboard/fonts/LICENSE-material-symbols.txt).

The font has been converted from a variable to a static TrueType font.
See the [source information](custom_components/frame_dashboard/fonts/MaterialSymbolsOutlined.source.txt)
for the upstream revision and conversion settings.

To regenerate the bundled Material Symbols assets, run:

    uv run --script tools/update_material_symbols.py

Third-party Python dependencies are subject to their own licenses.

### Example artwork

The dashboard examples use cropped reproductions of public domain
paintings made available under CC0:

- [Gudvangen](https://commons.wikimedia.org/wiki/File:Gudvangen_-_MET_DP-19487-001.jpg) (1839), Thomas Fearnley — The Metropolitan Museum of Art.
- [Mountainous Landscape with a Waterfall, Norway](https://commons.wikimedia.org/wiki/File:JC_Dahl,_Norsk_fjeldlandskab_med_et_vandfald,_1817,_KMS43,_Statens_Museum_for_Kunst.jpg) (1817), Johan Christian Dahl — Statens Museum for Kunst.

The source reproductions are available under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/).

## Disclaimer

Frame Dashboard is an independent community project and is not
affiliated with or endorsed by Samsung or Home Assistant.
