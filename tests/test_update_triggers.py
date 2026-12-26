"""Tests for dashboard update triggers."""

import sys
import types
import unittest
from pathlib import Path

from homeassistant.core import State

ROOT = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "frame_dashboard"
)

package = types.ModuleType("frame_dashboard")
package.__path__ = [str(ROOT)]
sys.modules.setdefault("frame_dashboard", package)

from frame_dashboard.update_triggers import (
    UpdateTrigger,
    parse_update_triggers,
)

ENTITY_ID = "media_player.sonos"


class UpdateTriggerTests(unittest.TestCase):
    def setUp(self):
        self.trigger = UpdateTrigger(
            entity_id=ENTITY_ID,
            attributes=("media_title", "media_artist"),
        )

    def test_state_change(self):
        old = State(ENTITY_ID, "playing")
        new = State(ENTITY_ID, "paused")

        self.assertTrue(self.trigger.matches(old, new))

    def test_title_change(self):
        old = State(
            ENTITY_ID, "playing", {"media_title": "First"}
        )
        new = State(
            ENTITY_ID, "playing", {"media_title": "Second"}
        )

        self.assertTrue(self.trigger.matches(old, new))

    def test_artist_change(self):
        old = State(
            ENTITY_ID, "playing", {"media_artist": "First"}
        )
        new = State(
            ENTITY_ID, "playing", {"media_artist": "Second"}
        )

        self.assertTrue(self.trigger.matches(old, new))

    def test_unrelated_attribute_change(self):
        old = State(
            ENTITY_ID, "playing", {"media_position": 10}
        )
        new = State(
            ENTITY_ID, "playing", {"media_position": 20}
        )

        self.assertFalse(self.trigger.matches(old, new))

    def test_unchanged_state(self):
        old = State(ENTITY_ID, "playing")
        new = State(ENTITY_ID, "playing")

        self.assertFalse(self.trigger.matches(old, new))

    def test_attribute_added(self):
        old = State(ENTITY_ID, "playing")
        new = State(
            ENTITY_ID, "playing", {"media_title": "First"}
        )

        self.assertTrue(self.trigger.matches(old, new))

    def test_attribute_removed(self):
        old = State(
            ENTITY_ID, "playing", {"media_title": "First"}
        )
        new = State(ENTITY_ID, "playing")

        self.assertTrue(self.trigger.matches(old, new))

    def test_entity_added(self):
        self.assertTrue(
            self.trigger.matches(None, State(ENTITY_ID, "idle"))
        )

    def test_entity_removed(self):
        self.assertTrue(
            self.trigger.matches(State(ENTITY_ID, "idle"), None)
        )

    def test_both_states_missing(self):
        self.assertFalse(self.trigger.matches(None, None))

    def test_attribute_only_trigger_ignores_state(self):
        trigger = UpdateTrigger(
            entity_id=ENTITY_ID,
            state=False,
            attributes=("media_title",),
        )

        old = State(ENTITY_ID, "playing")
        new = State(ENTITY_ID, "paused")

        self.assertFalse(trigger.matches(old, new))

    def test_attribute_only_trigger_matches_attribute(self):
        trigger = UpdateTrigger(
            entity_id=ENTITY_ID,
            state=False,
            attributes=("media_title",),
        )

        old = State(
            ENTITY_ID, "playing", {"media_title": "First"}
        )
        new = State(
            ENTITY_ID, "playing", {"media_title": "Second"}
        )

        self.assertTrue(trigger.matches(old, new))


class ParseUpdateTriggersTests(unittest.TestCase):
    def test_missing_configuration(self):
        self.assertEqual(parse_update_triggers({}), ())

    def test_empty_configuration(self):
        self.assertEqual(
            parse_update_triggers({"update_triggers": []}),
            (),
        )

    def test_default_state_trigger(self):
        result = parse_update_triggers({
            "update_triggers": [{"entity_id": ENTITY_ID}],
        })

        self.assertEqual(result, (UpdateTrigger(ENTITY_ID),))

    def test_attribute_only_trigger(self):
        result = parse_update_triggers({
            "update_triggers": [{
                "entity_id": ENTITY_ID,
                "state": False,
                "attributes": ["media_title"],
            }],
        })

        self.assertEqual(
            result,
            (UpdateTrigger(ENTITY_ID, False, ("media_title",)),),
        )

    def test_duplicate_attributes_are_removed(self):
        result = parse_update_triggers({
            "update_triggers": [{
                "entity_id": ENTITY_ID,
                "attributes": ["media_title", "media_title"],
            }],
        })

        self.assertEqual(result[0].attributes, ("media_title",))

    def test_multiple_triggers(self):
        result = parse_update_triggers({
            "update_triggers": [
                {"entity_id": ENTITY_ID},
                {"entity_id": "sensor.temperature"},
            ],
        })

        self.assertEqual(len(result), 2)

    def test_invalid_configuration(self):
        for config in (None, [], "invalid"):
            with (
                self.subTest(config=config),
                self.assertRaises(ValueError),
            ):
                parse_update_triggers(config)

    def test_invalid_trigger_list(self):
        for triggers in (None, {}, "invalid"):
            with (
                self.subTest(triggers=triggers),
                self.assertRaises(ValueError),
            ):
                parse_update_triggers({
                    "update_triggers": triggers,
                })

    def test_invalid_trigger_options(self):
        invalid = (
            None,
            {},
            {"entity_id": "invalid"},
            {"entity_id": 123},
            {"entity_id": ENTITY_ID, "state": "true"},
            {"entity_id": ENTITY_ID, "attributes": "media_title"},
            {"entity_id": ENTITY_ID, "attributes": [123]},
            {"entity_id": ENTITY_ID, "attributes": [""]},
            {"entity_id": ENTITY_ID, "attributes": [" "]},
            {"entity_id": ENTITY_ID, "state": False},
            {"entity_id": ENTITY_ID, "unknown": True},
        )

        for trigger in invalid:
            with (
                self.subTest(trigger=trigger),
                self.assertRaises(ValueError),
            ):
                parse_update_triggers({
                    "update_triggers": [trigger],
                })


if __name__ == "__main__":
    unittest.main()
