# Dashboard configuration

Dashboard content is configured in:

`/config/frame_dashboard/dashboard.yaml`

The configuration consists of three main sections, with optional
event-driven update triggers:

```yaml
background:
  fit: adaptive

overlay:
  theme: adaptive

items:
  - type: heading
    text: "Welcome home"
```

## Background options

| Option | Default | Description |
| --- | --- | --- |
| `fit` | `adaptive` | Adaptive layout or full-screen `cover` |
| `max_upscale` | `2.0` | Maximum enlargement factor used by adaptive layout |
| `max_crop` | `0.10` | Cropping threshold used when selecting an adaptive layout |

Adaptive layout attempts to preserve the background image and may place
information beside it instead of overlaying it.

Cover mode fills the entire screen and may crop the background.

## Overlay options

| Option | Default | Description |
| --- | --- | --- |
| `position` | `auto` | Information panel position |
| `theme` | `adaptive` | Adaptive, dark or light appearance |
| `opacity` | `0.85` | Panel opacity, between 0 and 1 |
| `font_scale` | `1.0` | Relative typography scale |

Supported positions:

- `auto`
- `top_left`
- `top_right`
- `bottom_left`
- `bottom_right`

Supported themes:

- `adaptive`
- `dark`
- `light`

Position and opacity primarily affect overlaid information panels.

## Update triggers

By default, dashboard information is refreshed at the configured refresh
interval. Optional update triggers allow relevant Home Assistant entity
changes to request an earlier update.

Configure `update_triggers` at the top level of the dashboard YAML,
alongside `background`, `overlay` and `items`.

```yaml
update_triggers:
  - entity_id: media_player.living_room
    state: true
    attributes:
      - media_title
      - media_artist
      - media_album_name

  - entity_id: sensor.dishwasher_status

  - entity_id: alarm_control_panel.home
```

| Property | Default | Description |
| --- | --- | --- |
| `entity_id` | Required | Home Assistant entity to monitor |
| `state` | `true` | Request an update when the entity state changes |
| `attributes` | `[]` | List of entity attributes to monitor |

Set `state: false` to monitor only the specified attributes.
At least one attribute must then be specified.

Unlisted attribute changes are ignored. Entity creation and removal
also request an update.

### Update behavior

- Changes occurring within a two-second window are grouped together.
- Triggered automatic updates are subject to a minimum interval of
  15 seconds while the dashboard is active.
- A minimum retry interval of 60 seconds applies between publication
  attempts when the dashboard is not active.
- Triggered updates use the existing automatic publication safeguards.
- The regular refresh interval remains in effect and is measured from
  the most recent publication attempt.
- Background rotation continues according to its configured interval.
- Identical rendered images do not require another upload.

Choose entities and attributes that affect visible dashboard content.
Avoid frequently changing values such as media playback position or
instantaneous power measurements unless necessary.

### Configuration changes

Trigger configuration is checked during regular scheduler checks,
normally every 30 seconds. Home Assistant does not need to be restarted
when triggers are added, changed or removed.

Invalid trigger configuration is logged and the previous valid
subscriptions are retained.

Omit `update_triggers` or use an empty list to disable event-driven
updates.

## Components

Components are listed under `items` in the order they should appear.

### Heading

A prominent heading with an optional subtitle displayed above it.

```yaml
- type: heading
  text: "23 December"
  subtitle: "WEDNESDAY · WEEK 52"
```

### Text

A plain text component.

```yaml
- type: text
  text: "Welcome home"
```

### Icon text

Text accompanied by an icon.

```yaml
- type: icon_text
  icon: local_laundry_service
  text: "Laundry is finished"
```

### Icon

A standalone icon without accompanying text.

```yaml
- type: icon
  icon: calendar_today
  align: center
```

This component can be combined with other components in a row,
for example to display an icon in a separate calendar column.

### Metric

A prominent value with optional icons and a secondary label.

```yaml
- type: metric
  icon: cloud
  value: "4°"
  label_icon: home
  label: "21.5°"
  align: right
```

| Property | Required | Description |
| --- | --- | --- |
| `value` | Yes | Main value |
| `icon` | No | Main icon |
| `label` | No | Secondary text |
| `label_icon` | No | Smaller icon accompanying the label |
| `align` | No | Component alignment |

The label icon is hidden when the label is empty.

### Notice

A message with optional supporting information.

```yaml
- type: notice
  icon: partly_cloudy_day
  text: "Rain expected to stop"
  subtitle: "Around 10 AM"
```

### Section

Group related components under a heading.

```yaml
- type: section
  title: Reminders
  items:
    - type: icon_text
      icon: delete
      text: "Put the bins out tonight"

    - type: icon_text
      icon: check_circle
      text: "Dishwasher is finished"
```

Sections without visible content are automatically hidden.

### Row

Arrange components horizontally.

```yaml
- type: row
  weights: [65, 35]
  items:
    - type: heading
      text: "23 December"
      subtitle: "WEDNESDAY"

    - type: metric
      icon: cloud
      value: "4°"
      align: right
```

Weights define relative column widths. If omitted, columns receive equal
weight.

Components may stack vertically when they cannot fit into their
allocated columns.

### Divider

A horizontal separator.

```yaml
- type: divider
```

Unnecessary leading, trailing and consecutive dividers are removed.

### Spacer

Add vertical spacing.

```yaml
- type: spacer
  size: medium
```

Supported sizes are `small`, `medium` and `large`.

### Agenda

Display upcoming events from Home Assistant calendars.

```yaml
- type: agenda
  title: Today
  calendars:
    - calendar.family
  days: 1
  max_items: 5
  hide_completed: true
  more_label: "+{count} more events"
```

| Property | Description |
| --- | --- |
| `title` | Section heading. Defaults to `Calendar`. |
| `calendars` | List of Home Assistant calendar entities |
| `days` | Number of days to include, from 1 to 7. Defaults to `1`. |
| `day_offset` | Number of days to look ahead, from 0 to 7. Defaults to `0`. |
| `max_items` | Maximum number of displayed events, from 1 to 30. Defaults to `5`. |
| `hide_completed` | Hide events that have already ended. Defaults to `true`. |
| `all_day_label` | Optional label for all-day events. Single-day agendas display a calendar icon by default. Multi-day agendas default to `All day`. |
| `more_label` | Message for additional events. Defaults to `+{count} more events`. |
| `icon` | Icon used for events converted into messages. Defaults to `calendar_today`. |
| `messages` | Mapping of event summaries to custom messages |

Events from multiple calendars can be combined.

Calendar events can also be converted into contextual reminders:

```yaml
- type: agenda
  title: Waste collection
  calendars:
    - calendar.waste_collection
  day_offset: 1
  days: 1
  condition: "{{ now().hour >= 16 }}"
  icon: delete
  messages:
    "Recycling collection": "Put the recycling bin out tonight"
```

Replace the example calendar entities and event summaries with those
used by your Home Assistant installation.

Agenda components require Home Assistant and are not intended for
standalone rendering.

## Alignment

The heading, text, icon, icon text, metric and notice components support:

```yaml
align: left
```

Available values are `left`, `center` and `right`.

Alignment preserves the relative positioning of icons and text.

## Home Assistant templates

The following component properties support Jinja templates:

- `text`
- `subtitle`
- `title`
- `icon`
- `value`
- `label`
- `label_icon`

Example:

```yaml
- type: metric
  icon: device_thermostat
  value: "{{ states('sensor.outdoor_temperature') }}°"
```

Templates are evaluated by Home Assistant before rendering.

## Conditional content

Use `condition` to display information only when it is relevant.

```yaml
- type: icon_text
  icon: check_circle
  text: "Dishwasher is finished"
  condition: "{{ is_state('sensor.dishwasher_status', 'finished') }}"
```

Conditions can also be applied to sections and rows.

Use availability checks when referencing sensors that may be unavailable:

```yaml
- type: metric
  icon: device_thermostat
  condition: "{{ has_value('sensor.outdoor_temperature') }}"
  value: "{{ states('sensor.outdoor_temperature') }}°"
```

## Available icons

Frame Dashboard uses Google's Material Symbols Outlined icon library,
with more than 4,300 named icons bundled locally.

Browse the [Material Symbols icon catalog](https://fonts.google.com/icons)
and use the icon name with underscores, such as `partly_cloudy_day`.

No internet connection is required to render icons.

The following table contains examples of available icons.

| Category | Icons |
| --- | --- |
| Weather | `sunny`, `dark_mode`, `cloud`, `partly_cloudy_day`, `rainy`, `foggy`, `thunderstorm`, `weather_snowy`, `air` |
| Home | `home`, `door_open`, `device_thermostat` |
| Household | `local_laundry_service`, `delete`, `delete_forever`, `check_circle` |
| Media | `music_note` |
| Energy | `bolt`, `battery_charging_full` |
| Time | `schedule`, `calendar_today` |

Unknown icon names are rendered using the `help_outline` icon.

These are built-in Frame Dashboard icons, not arbitrary Material Design
Icons or Home Assistant frontend icons.

## Examples

- [Static dashboard](../examples/dashboard.yaml)
- [Home Assistant dashboard](../examples/dashboard-ha.yaml)

The static example can be used without Home Assistant. The Home Assistant
example demonstrates templates, conditional content and calendar agendas.

Replace example entity identifiers with entities from your own
installation.

## Content overflow

Frame Dashboard measures all visible components before rendering.

If the content exceeds the available vertical space, the renderer
automatically reduces the layout scale in steps of 10%, down to a
minimum scale of 0.65. If the configured `font_scale` is already
below 0.65, it is not reduced further.

If the content still does not fit, rendering fails with an error.
Components are not silently removed or truncated.

During an automatic update, the previously displayed artwork remains
unchanged if rendering fails.

To reduce the amount of displayed content:

- Limit calendar agendas using `max_items`.
- Use conditions to hide less relevant information.
- Keep text and reminders concise.
- Adjust `font_scale` where appropriate.

This behavior applies to both overlay and sidebar layouts.
