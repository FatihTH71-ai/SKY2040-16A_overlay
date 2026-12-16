import asyncio
import json
import os
import shutil
import subprocess
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame
from aiohttp import web


ROOT = Path(__file__).resolve().parent
PORT = 8765
POLL_INTERVAL = 1 / 60
CAPTURE_URL = f"http://127.0.0.1:{PORT}/?capture=1"


def snapshot(joystick):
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
    name = joystick.get_name() or "Controller"
    guid = joystick.get_guid() if hasattr(joystick, "get_guid") else ""
    return {
        "index": 0,
        "id": f"{name} ({guid})" if guid else name,
        "mapping": "",
        "connected": True,
        "buttons": buttons,
        "axes": axes,
    }


class ControllerReader:
    def __init__(self):
        pygame.init()
        pygame.joystick.init()
        self.devices = {}
        self.last_active = None
        pygame.event.pump()
        pygame.event.clear(pygame.JOYDEVICEADDED)
        for index in range(pygame.joystick.get_count()):
            self.add_device(index)

    def add_device(self, index):
        joystick = pygame.joystick.Joystick(index)
        joystick.init()
        instance_id = joystick.get_instance_id()
        if instance_id not in self.devices:
            self.devices[instance_id] = joystick

    def read(self):
        pygame.event.pump()
        for event in pygame.event.get():
            if event.type == pygame.JOYDEVICEADDED:
                self.add_device(event.device_index)
            elif event.type == pygame.JOYDEVICEREMOVED:
                joystick = self.devices.pop(event.instance_id, None)
                if joystick:
                    joystick.quit()

        current = self.devices

        if not current:
            self.last_active = None
            return None

        snapshots = {device_id: snapshot(joystick) for device_id, joystick in current.items()}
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
        for joystick in self.devices.values():
            joystick.quit()
        self.devices.clear()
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
