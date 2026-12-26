"""Configuration and matching of dashboard update triggers."""

from dataclasses import dataclass

from homeassistant.core import State, valid_entity_id


@dataclass(frozen=True)
class UpdateTrigger:
    """Describe which entity changes trigger an update."""

    entity_id: str
    state: bool = True
    attributes: tuple[str, ...] = ()

    def matches(
        self,
        old_state: State | None,
        new_state: State | None,
    ) -> bool:
        """Return whether a relevant entity change occurred."""
        if old_state is None or new_state is None:
            return old_state is not new_state

        if self.state and old_state.state != new_state.state:
            return True

        return any(
            old_state.attributes.get(attribute)
            != new_state.attributes.get(attribute)
            for attribute in self.attributes
        )


def parse_update_triggers(
    config: dict,
) -> tuple[UpdateTrigger, ...]:
    """Parse dashboard update trigger configuration."""
    if not isinstance(config, dict):
        raise ValueError("Dashboard must be a mapping")

    triggers = config.get("update_triggers", [])

    if not isinstance(triggers, list):
        raise ValueError("update_triggers must be a list")

    result = []

    for trigger in triggers:
        if not isinstance(trigger, dict):
            raise ValueError("Update trigger must be a mapping")

        unknown = trigger.keys() - {
            "entity_id",
            "state",
            "attributes",
        }

        if unknown:
            raise ValueError(
                f"Unknown update trigger options: {sorted(unknown)}"
            )

        entity_id = trigger.get("entity_id")

        if not isinstance(entity_id, str) or not valid_entity_id(
            entity_id
        ):
            raise ValueError("Invalid update trigger entity_id")

        state = trigger.get("state", True)
        attributes = trigger.get("attributes", [])

        if not isinstance(state, bool):
            raise ValueError("Update trigger state must be a boolean")

        if not isinstance(attributes, list) or any(
            not isinstance(attribute, str) or not attribute.strip()
            for attribute in attributes
        ):
            raise ValueError(
                "Update trigger attributes must be a list of strings"
            )

        if not state and not attributes:
            raise ValueError(
                "Update trigger must watch state or attributes"
            )

        result.append(
            UpdateTrigger(
                entity_id=entity_id,
                state=state,
                attributes=tuple(dict.fromkeys(attributes)),
            )
        )

    return tuple(result)
