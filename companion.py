import ctypes
import asyncio
import json
import os
import shutil
import subprocess
from pathlib import Path
from ctypes import wintypes

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame
from pygame._sdl2 import controller as sdl_controller
from aiohttp import web


ROOT = Path(__file__).resolve().parent
PORT = 8765
POLL_INTERVAL = 1 / 60
CAPTURE_URL = f"http://127.0.0.1:{PORT}/?capture=1"

class XInputGamepad(ctypes.Structure):
    _fields_ = [
        ("buttons", wintypes.WORD),
        ("left_trigger", ctypes.c_ubyte),
        ("right_trigger", ctypes.c_ubyte),
        ("left_x", ctypes.c_short),
        ("left_y", ctypes.c_short),
        ("right_x", ctypes.c_short),
        ("right_y", ctypes.c_short),
    ]


class XInputState(ctypes.Structure):
    _fields_ = [("packet", wintypes.DWORD), ("gamepad", XInputGamepad)]


def xinput_snapshot(index, gamepad):
    flags = (
        0x1000, 0x2000, 0x4000, 0x8000, 0x0100, 0x0200,
        None, None, 0x0020, 0x0010, 0x0040, 0x0080,
        0x0001, 0x0002, 0x0004, 0x0008, None, None,
    )
    trigger_values = {
        6: gamepad.left_trigger / 255,
        7: gamepad.right_trigger / 255,
    }
    buttons = []
    for button_index, flag in enumerate(flags):
        if flag is None and button_index in trigger_values:
            value = trigger_values[button_index]
            buttons.append({"pressed": value > 0.4, "value": value})
        else:
            pressed = bool(gamepad.buttons & flag) if flag is not None else False
            buttons.append({"pressed": pressed, "value": float(pressed)})

    def normalize_axis(value):
        return value / (32767 if value >= 0 else 32768)

    return {
        "index": 0,
        "id": f"Xbox Controller (XInput {index + 1})",
        "mapping": "standard",
        "connected": True,
        "buttons": buttons,
        "axes": [
            normalize_axis(gamepad.left_x),
            -normalize_axis(gamepad.left_y),
        ],
    }


class XInputReader:
    def __init__(self):
        self.get_state = None
        self.last_active = None
        if os.name != "nt":
            return
        for dll_name in ("xinput1_4.dll", "xinput1_3.dll", "xinput9_1_0.dll"):
            try:
                library = ctypes.WinDLL(dll_name)
            except OSError:
                continue
            self.get_state = library.XInputGetState
            self.get_state.argtypes = [wintypes.DWORD, ctypes.POINTER(XInputState)]
            self.get_state.restype = wintypes.DWORD
            self.library = library
            break

    def read(self):
        if not self.get_state:
            return None
        states = {}
        for index in range(4):
            state = XInputState()
            if self.get_state(index, ctypes.byref(state)) == 0:
                states[index] = state.gamepad
        if not states:
            self.last_active = None
            return None

        active = next(
            (
                index
                for index, gamepad in states.items()
                if gamepad.buttons
                or gamepad.left_trigger > 100
                or gamepad.right_trigger > 100
                or abs(gamepad.left_x) > 16000
                or abs(gamepad.left_y) > 16000
            ),
            None,
        )
        if active is not None:
            self.last_active = active
        elif self.last_active not in states:
            self.last_active = next(iter(states))
        return xinput_snapshot(self.last_active, states[self.last_active])


def snapshot(joystick, controller=None):
    name = joystick.get_name() or "Controller"
    guid = joystick.get_guid() if hasattr(joystick, "get_guid") else ""
    device_id = f"{name} ({guid})" if guid else name

    if controller:
        mapping = controller.get_mapping()

        def mapped_button(name, index):
            binding = mapping.get(name, "")
            if binding.startswith("b") and binding[1:].isdigit():
                button = int(binding[1:])
                return button < joystick.get_numbuttons() and bool(joystick.get_button(button))
            if binding.startswith("h"):
                hat, mask = binding[1:].split(".", 1)
                x, y = joystick.get_hat(int(hat))
                directions = (1 if y > 0 else 0) | (2 if x > 0 else 0)
                directions |= (4 if y < 0 else 0) | (8 if x < 0 else 0)
                return bool(directions & int(mask, 16))
            return bool(controller.get_button(index))

        standard_buttons = (
            ("a", 0), ("b", 1), ("x", 2), ("y", 3),
            ("leftshoulder", 9), ("rightshoulder", 10),
            (None, None), (None, None),
            ("back", 4), ("start", 6), ("leftstick", 7), ("rightstick", 8),
            ("dpup", 11), ("dpdown", 12), ("dpleft", 13), ("dpright", 14),
            ("guide", 5), ("touchpad", 20),
        )
        buttons = []
        for name, index in standard_buttons:
            if name is None:
                trigger_axis = 4 if len(buttons) == 6 else 5
                value = max(0.0, min(1.0, float(controller.get_axis(trigger_axis))))
                buttons.append({"pressed": value > 0.4, "value": value})
            else:
                pressed = mapped_button(name, index)
                buttons.append({"pressed": pressed, "value": float(pressed)})
        return {
            "index": 0,
            "id": device_id,
            "mapping": "standard",
            "connected": True,
            "buttons": buttons,
            "axes": [controller.get_axis(0), controller.get_axis(1)],
        }

    axes = [joystick.get_axis(i) for i in range(joystick.get_numaxes())]
    axes.extend([0.0] * max(0, 2 - len(axes)))
    hats = joystick.get_numhats()
    if hats:
        x, y = joystick.get_hat(0)
        direction = {
            (0, 1): 0,
            (1, 1): 1,
            (1, 0): 2,
            (1, -1): 3,
            (0, -1): 4,
            (-1, -1): 5,
            (-1, 0): 6,
            (-1, 1): 7,
        }.get((x, y))
        axes.extend([None] * (10 - len(axes)))
        if direction is not None:
            axes[9] = -1 + direction * 2 / 7
    elif len(axes) > 9:
        axes[9] = None

    buttons = [
        {"pressed": bool(joystick.get_button(i)), "value": float(joystick.get_button(i))}
        for i in range(joystick.get_numbuttons())
    ]
    return {
        "index": 0,
        "id": device_id,
        "mapping": "",
        "connected": True,
        "buttons": buttons,
        "axes": axes,
    }


class ControllerReader:
    def __init__(self):
        self.xinput = XInputReader()
        pygame.init()
        pygame.joystick.init()
        sdl_controller.init()
        self.devices = {}
        self.last_active = None
        pygame.event.pump()
        pygame.event.clear(pygame.JOYDEVICEADDED)
        for index in range(pygame.joystick.get_count()):
            self.add_device(index)

    def add_device(self, index):
        joystick = pygame.joystick.Joystick(index)
        joystick.init()
        controller = None
        if sdl_controller.is_controller(index):
            controller = sdl_controller.Controller(index)
            controller.init()
            instance_id = controller.id
        else:
            instance_id = joystick.get_instance_id()
        if instance_id not in self.devices:
            self.devices[instance_id] = (joystick, controller)

    def read(self):
        gamepad = self.xinput.read()
        if gamepad:
            return gamepad

        pygame.event.pump()
        sdl_controller.update()
        for event in pygame.event.get():
            if event.type == pygame.JOYDEVICEADDED:
                self.add_device(event.device_index)
            elif event.type == pygame.JOYDEVICEREMOVED:
                device = self.devices.pop(event.instance_id, None)
                if device:
                    joystick, controller = device
                    if controller:
                        controller.quit()
                    joystick.quit()

        current = self.devices

        if not current:
            self.last_active = None
            return None

        snapshots = {
            device_id: snapshot(joystick, controller)
            for device_id, (joystick, controller) in current.items()
        }
        active = next(
            (
                device_id
                for device_id, pad in snapshots.items()
                if any(button["pressed"] for button in pad["buttons"])
                or any(abs(axis) > 0.5 for axis in pad["axes"][:2])
                or (
                    len(pad["axes"]) > 9
                    and pad["axes"][9] is not None
                    and abs(pad["axes"][9]) > 0.01
                )
            ),
            None,
        )
        if active is not None:
            self.last_active = active
        elif self.last_active not in snapshots:
            self.last_active = next(iter(snapshots))
        return snapshots[self.last_active]

    def close(self):
        for joystick, controller in self.devices.values():
            if controller:
                controller.quit()
            joystick.quit()
        self.devices.clear()
        sdl_controller.quit()
        pygame.quit()


async def root(_request):
    return web.FileResponse(ROOT / "index.html")


async def overlay(_request):
    return web.FileResponse(ROOT / "leverless_overlay_sky2040_16a.html")


def launch_capture_window():
    browser = shutil.which("msedge.exe") or shutil.which("chrome.exe")
    if not browser:
        roots = (
            os.environ.get("PROGRAMFILES(X86)"),
            os.environ.get("PROGRAMFILES"),
            os.environ.get("LOCALAPPDATA"),
        )
        for root in filter(None, roots):
            for name in (
                "Microsoft/Edge/Application/msedge.exe",
                "Google/Chrome/Application/chrome.exe",
            ):
                candidate = Path(root) / name
                if candidate.is_file():
                    browser = str(candidate)
                    break
            if browser:
                break

    if not browser:
        print(f"Open this URL in Edge or Chrome: {CAPTURE_URL}")
        return

    subprocess.Popen(
        [
            browser,
            f"--app={CAPTURE_URL}",
            "--window-size=1280,720",
            "--disable-backgrounding-occluded-windows",
            "--disable-renderer-backgrounding",
            "--disable-background-timer-throttling",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    print("Capture the opened Edge/Chrome app window in TikTok Live Studio.")


async def schedule_capture_window(app):
    app["capture_handle"] = asyncio.get_running_loop().call_later(
        1, launch_capture_window
    )


async def controller_socket(request):
    allowed_origins = {
        f"http://127.0.0.1:{PORT}",
        f"http://localhost:{PORT}",
    }
    if request.headers.get("Origin") not in allowed_origins:
        raise web.HTTPForbidden(text="This controller socket only accepts the local overlay.")

    socket = web.WebSocketResponse(heartbeat=20)
    await socket.prepare(request)
    clients = request.app["clients"]
    clients.add(socket)
    try:
        async for _message in socket:
            pass
    finally:
        clients.discard(socket)
    return socket


async def broadcast(app):
    reader = app["reader"]
    clients = app["clients"]
    while True:
        payload = json.dumps({"gamepad": reader.read()})
        stale = []
        for client in tuple(clients):
            try:
                await client.send_str(payload)
            except (ConnectionError, RuntimeError):
                stale.append(client)
        for client in stale:
            clients.discard(client)
        await asyncio.sleep(POLL_INTERVAL)


async def start_broadcast(app):
    app["broadcast_task"] = asyncio.create_task(broadcast(app))


async def stop_broadcast(app):
    app["broadcast_task"].cancel()
    if "capture_handle" in app:
        app["capture_handle"].cancel()
    try:
        await app["broadcast_task"]
    except asyncio.CancelledError:
        pass
    app["reader"].close()


def create_app(open_capture_window=False):
    app = web.Application()
    app["reader"] = ControllerReader()
    app["clients"] = set()
    app.router.add_get("/", root)
    app.router.add_get("/index.html", root)
    app.router.add_get("/leverless_overlay_sky2040_16a.html", overlay)
    app.router.add_get("/ws", controller_socket)
    app.on_startup.append(start_broadcast)
    if open_capture_window:
        app.on_startup.append(schedule_capture_window)
    app.on_cleanup.append(stop_broadcast)
    return app


if __name__ == "__main__":
    print(f"Companion running at http://127.0.0.1:{PORT}")
    print("Use that URL as the TikTok Live Studio browser source.")
    print("Press Ctrl+C to stop.")
    web.run_app(create_app(open_capture_window=True), host="127.0.0.1", port=PORT)
