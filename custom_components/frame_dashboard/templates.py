"""Evaluate Home Assistant templates in dashboard configuration."""

from copy import deepcopy

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.template import Template

TEMPLATE_FIELDS = (
    "text",
    "subtitle",
    "title",
    "icon",
    "value",
    "label",
    "label_icon",
)


@callback
def async_render_dashboard(
    hass: HomeAssistant,
    config: dict,
) -> dict:
    """Resolve dashboard templates using Home Assistant."""
    result = deepcopy(config)

    def render_text(value):
        if not isinstance(value, str):
            raise ValueError("Template fields must be strings")

        return Template(value, hass).async_render(
            parse_result=False
        ).strip()

    def evaluate_condition(value):
        if isinstance(value, bool):
            return value

        rendered = render_text(value).lower()

        if rendered in ("true", "on", "yes", "1"):
            return True

        if rendered in ("false", "off", "no", "0", ""):
            return False

        raise ValueError(
            f"Invalid condition result: {rendered!r}"
        )

    def render_items(items):
        resolved = []

        for item in items:
            if not isinstance(item, dict):
                raise ValueError("Component must be a mapping")

            condition = item.pop("condition", True)

            if not evaluate_condition(condition):
                continue

            for field in TEMPLATE_FIELDS:
                if field in item:
                    item[field] = render_text(item[field])

            if "items" in item:
                if item.get("type") == "row" and item.get("weights"):
                    children = item["items"]
                    weights = item["weights"]

                    if len(children) != len(weights):
                        raise ValueError(
                            "Row weights must match the number of items"
                        )

                    visible = []
                    visible_weights = []

                    for child, weight in zip(children, weights, strict=True):
                        rendered = render_items([child])

                        if rendered:
                            visible.extend(rendered)
                            visible_weights.append(weight)

                    item["items"] = visible
                    item["weights"] = visible_weights
                else:
                    item["items"] = render_items(item["items"])

            resolved.append(item)

        return resolved

    if not isinstance(result, dict):
        raise ValueError("Dashboard must be a mapping")

    result["items"] = render_items(result.get("items", []))

    return result
