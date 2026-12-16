import unittest

from companion import snapshot


class FakeJoystick:
    def __init__(self, hat=(0, 0), buttons=(False, True), axes=(-0.75, 0.25)):
        self.hat = hat
        self.buttons = buttons
        self.axes = axes

    def get_numaxes(self):
        return len(self.axes)

    def get_axis(self, index):
        return self.axes[index]

    def get_numhats(self):
        return 1

    def get_hat(self, _index):
        return self.hat

    def get_numbuttons(self):
        return len(self.buttons)

    def get_button(self, index):
        return self.buttons[index]

    def get_name(self):
        return "Test controller"

    def get_guid(self):
        return "test-guid"


class SnapshotTests(unittest.TestCase):
    def test_snapshot_preserves_buttons_axes_and_centered_hat(self):
        pad = snapshot(FakeJoystick())

        self.assertEqual(pad["id"], "Test controller (test-guid)")
        self.assertEqual(pad["mapping"], "")
        self.assertEqual(pad["axes"][:2], [-0.75, 0.25])
        self.assertIsNone(pad["axes"][9])
        self.assertEqual(
            pad["buttons"],
            [{"pressed": False, "value": 0.0}, {"pressed": True, "value": 1.0}],
        )

    def test_hat_direction_is_encoded_for_overlay_mapping(self):
        pad = snapshot(FakeJoystick(hat=(0, 1)))

        self.assertEqual(pad["axes"][9], -1)


if __name__ == "__main__":
    unittest.main()
