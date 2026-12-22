#!/usr/bin/env python3
"""Small browser-based desktop streamer for Azure Cloud Shell Web Preview."""
from __future__ import annotations

import asyncio
import io
import json
import os
import secrets
import threading
from pathlib import Path
from typing import Any

from aiohttp import web
from PIL import ImageGrab
from Xlib import X, XK, display
from Xlib.ext import xtest

WIDTH = int(os.environ.get("DESKTOP_WIDTH", "1280"))
HEIGHT = int(os.environ.get("DESKTOP_HEIGHT", "800"))
PORT = int(os.environ.get("DESKTOP_PORT", "6080"))
AUTH_ENABLED = os.environ.get("DESKTOP_AUTH", "0").lower() in ("1", "true", "yes")
TOKEN = os.environ.get("DESKTOP_TOKEN", "")
HTML_PATH = Path(__file__).resolve().parent / "web" / "index.html"
FRAME_INTERVAL = max(0.08, float(os.environ.get("FRAME_INTERVAL", "0.10")) )
JPEG_QUALITY = max(35, min(85, int(os.environ.get("JPEG_QUALITY", "65"))))

KEY_ALIASES = {
    "Enter": "Return", "Escape": "Escape", "Backspace": "BackSpace",
    "Delete": "Delete", "Tab": "Tab", " ": "space",
    "ArrowLeft": "Left", "ArrowRight": "Right", "ArrowUp": "Up", "ArrowDown": "Down",
    "Home": "Home", "End": "End", "PageUp": "Page_Up", "PageDown": "Page_Down",
    "Insert": "Insert", "CapsLock": "Caps_Lock", "Shift": "Shift_L",
    "Control": "Control_L", "Alt": "Alt_L", "Meta": "Super_L",
    "F1": "F1", "F2": "F2", "F3": "F3", "F4": "F4", "F5": "F5",
    "F6": "F6", "F7": "F7", "F8": "F8", "F9": "F9", "F10": "F10",
    "F11": "F11", "F12": "F12",
}


def capture_frame() -> bytes:
    image = ImageGrab.grab(bbox=(0, 0, WIDTH, HEIGHT))
    if image.size != (WIDTH, HEIGHT):
        image = image.resize((WIDTH, HEIGHT))
    output = io.BytesIO()
    # optimize=False avoids an expensive extra JPEG optimization pass on every frame.
    image.save(output, format="JPEG", quality=JPEG_QUALITY, optimize=False)
    return output.getvalue()


LATEST_FRAME: bytes | None = None
FRAME_SEQ = 0
FRAME_CONDITION = asyncio.Condition()
CAPTURE_TASK: asyncio.Task | None = None
INPUT_DISPLAY: display.Display | None = None
INPUT_LOCK = threading.Lock()
# Keep a stable X11 keycode per Unicode character.
UNICODE_KEYCODES: dict[int, int] = {}
UNICODE_KEYCODE_POOL: list[int] = []


async def capture_loop(app: web.Application) -> None:
    global LATEST_FRAME, FRAME_SEQ
    while True:
        started = asyncio.get_running_loop().time()
        try:
            frame = await asyncio.to_thread(capture_frame)
            async with FRAME_CONDITION:
                LATEST_FRAME = frame
                FRAME_SEQ += 1
                FRAME_CONDITION.notify_all()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"Screen capture failed: {exc}", flush=True)
        elapsed = asyncio.get_running_loop().time() - started
        await asyncio.sleep(max(0.01, FRAME_INTERVAL - elapsed))


async def start_capture(app: web.Application) -> None:
    global CAPTURE_TASK, INPUT_DISPLAY
    INPUT_DISPLAY = display.Display(os.environ.get("DISPLAY"))
    if not INPUT_DISPLAY.has_extension("XTEST"):
        INPUT_DISPLAY.close()
        INPUT_DISPLAY = None
        raise RuntimeError("XTEST extension is unavailable")
    global UNICODE_KEYCODES, UNICODE_KEYCODE_POOL
    UNICODE_KEYCODES = {}
    info = INPUT_DISPLAY.display.info
    first, last = int(info.min_keycode), int(info.max_keycode)
    mapping = INPUT_DISPLAY.get_keyboard_mapping(first, last - first + 1)
    UNICODE_KEYCODE_POOL = [code for code, symbols in zip(range(first, last + 1), mapping) if code >= 8 and all(int(symbol) == 0 for symbol in symbols)]
    UNICODE_KEYCODE_POOL.reverse()
    CAPTURE_TASK = asyncio.create_task(capture_loop(app))


async def stop_capture(app: web.Application) -> None:
    global INPUT_DISPLAY
    if CAPTURE_TASK:
        CAPTURE_TASK.cancel()
        await asyncio.gather(CAPTURE_TASK, return_exceptions=True)
    if INPUT_DISPLAY is not None:
        with INPUT_LOCK:
            INPUT_DISPLAY.close()
            INPUT_DISPLAY = None


def keycode_for(dpy: display.Display, name: str) -> int:
    alias = KEY_ALIASES.get(name, name)
    keysym = XK.string_to_keysym(alias)
    if not keysym and len(alias) == 1:
        keysym = XK.string_to_keysym(alias.lower())
    return dpy.keysym_to_keycode(keysym) if keysym else 0


def emit_key(dpy: display.Display, name: str, down: bool) -> None:
    code = keycode_for(dpy, name)
    if code:
        xtest.fake_input(dpy, X.KeyPress if down else X.KeyRelease, detail=code)


def emit_unicode(dpy: display.Display, text: str) -> None:
    """Inject text using native X keysyms for ASCII and stable Unicode keycodes otherwise."""
    global UNICODE_KEYCODE_POOL
    shift_code = keycode_for(dpy, "Shift")
    shifted_ascii = set('~!@#$%^&*()_+{}|:"<>?')

    for char in text:
        # Use the real X keyboard mapping for ordinary Latin characters.
        # Remapping keycodes for ASCII can leave Chrome with stale key state.
        if char.isascii() and char.isprintable():
            keysym = XK.string_to_keysym(char)
            keycode = dpy.keysym_to_keycode(keysym) if keysym else 0
            if keycode:
                needs_shift = char.isupper() or char in shifted_ascii
                if needs_shift and shift_code:
                    xtest.fake_input(dpy, X.KeyPress, detail=shift_code)
                xtest.fake_input(dpy, X.KeyPress, detail=keycode)
                xtest.fake_input(dpy, X.KeyRelease, detail=keycode)
                if needs_shift and shift_code:
                    xtest.fake_input(dpy, X.KeyRelease, detail=shift_code)
                continue

        codepoint = ord(char)
        keycode = UNICODE_KEYCODES.get(codepoint)
        if keycode is None:
            if not UNICODE_KEYCODE_POOL:
                raise RuntimeError(
                    "No unused X11 keycodes are available for Unicode input; "
                    "restart the desktop after running setup.sh."
                )
            keycode = UNICODE_KEYCODE_POOL.pop()
            dpy.change_keyboard_mapping(keycode, [[0x01000000 | codepoint]])
            dpy.sync()
            UNICODE_KEYCODES[codepoint] = keycode
        xtest.fake_input(dpy, X.KeyPress, detail=keycode)
        xtest.fake_input(dpy, X.KeyRelease, detail=keycode)
    dpy.flush()

def handle_input(dpy: display.Display, data: dict[str, Any]) -> None:
    event_type = data.get("type")
    if event_type in ("move", "down", "up", "wheel"):
        x = max(0, min(WIDTH - 1, int(float(data.get("x", 0)))))
        y = max(0, min(HEIGHT - 1, int(float(data.get("y", 0)))))
        xtest.fake_input(dpy, X.MotionNotify, x=x, y=y)
        if event_type in ("down", "up"):
            button = int(data.get("button", 0))
            button = button + 1 if button in (0, 1, 2) else 1
            xtest.fake_input(dpy, X.ButtonPress if event_type == "down" else X.ButtonRelease, detail=button)
        elif event_type == "wheel":
            delta = float(data.get("deltaY", 0))
            button = 4 if delta < 0 else 5
            count = max(1, min(8, int(abs(delta) / 80) + 1))
            for _ in range(count):
                xtest.fake_input(dpy, X.ButtonPress, detail=button)
                xtest.fake_input(dpy, X.ButtonRelease, detail=button)
        return

    if event_type == "text":
        text = str(data.get("text", ""))[:256]
        if text:
            emit_unicode(dpy, text)
        return

    if event_type == "key":
        key = str(data.get("key", ""))
        down = bool(data.get("down", False))
        text_input = bool(data.get("textInput", False))
        if text_input and down:
            emit_unicode(dpy, key)
        else:
            emit_key(dpy, key, down)


async def index(_: web.Request) -> web.Response:
    if not HTML_PATH.is_file():
        raise web.HTTPInternalServerError(text="Desktop interface file is missing.")
    return web.FileResponse(HTML_PATH, headers={"Cache-Control": "no-store"})


async def health(_: web.Request) -> web.Response:
    return web.json_response({"status": "ok", "width": WIDTH, "height": HEIGHT, "port": PORT})


async def frame_http(request: web.Request) -> web.Response:
    """Wait for a newer cached frame; never capture synchronously per HTTP request."""
    try:
        since = max(0, int(request.query.get("n", "0")))
        async with FRAME_CONDITION:
            if LATEST_FRAME is None or FRAME_SEQ <= since:
                try:
                    await asyncio.wait_for(
                        FRAME_CONDITION.wait_for(
                            lambda: LATEST_FRAME is not None and FRAME_SEQ > since
                        ),
                        timeout=15,
                    )
                except asyncio.TimeoutError:
                    return web.Response(status=204, headers={"Cache-Control": "no-store"})
            data, seq = LATEST_FRAME, FRAME_SEQ
        return web.Response(
            body=data,
            content_type="image/jpeg",
            headers={"Cache-Control": "no-store", "X-Frame-Seq": str(seq)},
        )
    except ValueError:
        raise web.HTTPBadRequest(text="Invalid frame sequence number.")
    except Exception as exc:
        raise web.HTTPInternalServerError(text=f"Screen capture failed: {exc}")


def process_input_batch(events: list[dict[str, Any]]) -> None:
    """Send a whole batch through one persistent X11 connection and one flush."""
    if INPUT_DISPLAY is None:
        raise RuntimeError("X11 input connection is not ready")
    with INPUT_LOCK:
        for event in events:
            handle_input(INPUT_DISPLAY, event)
        INPUT_DISPLAY.flush()


async def input_http(request: web.Request) -> web.Response:
    """Accept a batch without reconnecting to X11 for every HTTP request."""
    try:
        payload = await request.json()
        if isinstance(payload, dict):
            events = [payload]
        elif isinstance(payload, list) and len(payload) <= 160 and all(isinstance(item, dict) for item in payload):
            events = payload
        else:
            raise web.HTTPBadRequest(text="Expected an input object or a batch of up to 160 input objects.")
        await asyncio.to_thread(process_input_batch, events)
        return web.json_response({"status": "ok"})
    except web.HTTPException:
        raise
    except Exception as exc:
        raise web.HTTPBadRequest(text=f"Input failed: {exc}")


async def websocket_handler(request: web.Request) -> web.WebSocketResponse:
    if AUTH_ENABLED:
        supplied = request.query.get("token", "")
        if not TOKEN or not secrets.compare_digest(supplied, TOKEN):
            raise web.HTTPForbidden(text="Invalid desktop access code.")

    ws = web.WebSocketResponse(heartbeat=25, max_msg_size=64 * 1024)
    await ws.prepare(request)

    try:
        dpy = display.Display(os.environ.get("DISPLAY"))
        if not dpy.has_extension("XTEST"):
            await ws.send_str(json.dumps({"type": "error", "message": "XTEST extension is unavailable."}))
            await ws.close()
            return ws
    except Exception as exc:
        await ws.send_str(json.dumps({"type": "error", "message": f"Cannot connect to X display: {exc}"}))
        await ws.close()
        return ws

    async def send_frames() -> None:
        last_seq = 0
        while not ws.closed:
            try:
                async with FRAME_CONDITION:
                    await FRAME_CONDITION.wait_for(
                        lambda: LATEST_FRAME is not None and FRAME_SEQ > last_seq
                    )
                    frame, last_seq = LATEST_FRAME, FRAME_SEQ
                await ws.send_bytes(frame)
            except (ConnectionError, asyncio.CancelledError):
                break
            except Exception as exc:
                try:
                    await ws.send_str(json.dumps({"type": "error", "message": f"Screen stream failed: {exc}"}))
                except Exception:
                    pass
                break

    sender = asyncio.create_task(send_frames())
    try:
        async for message in ws:
            if message.type == web.WSMsgType.TEXT:
                try:
                    payload = json.loads(message.data)
                    if isinstance(payload, dict):
                        handle_input(dpy, payload)
                        dpy.flush()
                    elif isinstance(payload, list):
                        for event in payload[:160]:
                            if isinstance(event, dict):
                                handle_input(dpy, event)
                        dpy.flush()
                except (ValueError, TypeError, OSError):
                    continue
            elif message.type in (web.WSMsgType.ERROR, web.WSMsgType.CLOSE):
                break
    finally:
        sender.cancel()
        await asyncio.gather(sender, return_exceptions=True)
        dpy.close()
    return ws


def main() -> None:
    app = web.Application(client_max_size=64 * 1024)
    app.router.add_get("/", index)
    app.router.add_get("/health", health)
    app.router.add_get("/frame", frame_http)
    app.router.add_post("/input", input_http)
    app.router.add_get("/ws", websocket_handler)
    app.on_startup.append(start_capture)
    app.on_cleanup.append(stop_capture)
    print(f"Desktop server listening on 0.0.0.0:{PORT} (Cloud Shell Web Preview)", flush=True)
    # Web Preview connects through the Cloud Shell container interface.
    # The port is not opened publicly; Azure Web Preview is the access gateway.
    bind_host = os.environ.get("DESKTOP_BIND", "0.0.0.0")
    web.run_app(app, host=bind_host, port=PORT, print=None, access_log=None)


if __name__ == "__main__":
    main()
