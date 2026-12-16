import unittest
from unittest.mock import patch

from companion import XInputGamepad, launch_capture_window, snapshot, xinput_snapshot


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


class FakeGameController:
    def get_mapping(self):
        return {
            "a": "b0",
            "leftshoulder": "b9",
            "dpup": "h0.1",
        }

    def get_button(self, index):
        return index in (0, 9, 11)

    def get_axis(self, index):
        return {0: -0.5, 1: 0.25, 4: 0.8, 5: 0.0}[index]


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

    def test_mapped_controller_uses_standard_buttons_and_triggers(self):
        raw_buttons = [False] * 11
        raw_buttons[0] = True
        raw_buttons[9] = True
        pad = snapshot(
            FakeJoystick(hat=(0, 1), buttons=tuple(raw_buttons)),
            FakeGameController(),
        )

        self.assertEqual(pad["mapping"], "standard")
        self.assertTrue(pad["buttons"][0]["pressed"])
        self.assertTrue(pad["buttons"][4]["pressed"])
        self.assertTrue(pad["buttons"][6]["pressed"])
        self.assertTrue(pad["buttons"][12]["pressed"])
        self.assertEqual(pad["axes"], [-0.5, 0.25])

    def test_xinput_snapshot_reads_button_masks_and_analog_triggers(self):
        gamepad = XInputGamepad()
        gamepad.buttons = 0x1000 | 0x0001
        gamepad.right_trigger = 204
        gamepad.left_x = 16384
        gamepad.left_y = -16384

        pad = xinput_snapshot(0, gamepad)

        self.assertTrue(pad["buttons"][0]["pressed"])
        self.assertTrue(pad["buttons"][7]["pressed"])
        self.assertTrue(pad["buttons"][12]["pressed"])
        self.assertAlmostEqual(pad["buttons"][7]["value"], 0.8, places=2)
        self.assertAlmostEqual(pad["axes"][0], 0.5, places=2)
        self.assertAlmostEqual(pad["axes"][1], 0.5, places=2)

    @patch("companion.subprocess.Popen")
    @patch("companion.shutil.which", return_value=r"C:\Edge\msedge.exe")
    def test_capture_window_uses_local_app_mode(self, _which, popen):
        launch_capture_window()

        args = popen.call_args.args[0]
        self.assertIn("--app=http://127.0.0.1:8765/?capture=1", args)
        self.assertIn("--disable-backgrounding-occluded-windows", args)


if __name__ == "__main__":
    unittest.main()
