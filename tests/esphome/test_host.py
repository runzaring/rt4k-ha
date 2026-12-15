"""End-to-end checks of the rt4k component on a host build, against the simulated RT4K.

Start the simulated RT4K and the host build first (run_host_tests.sh does all of
it), then:

    python tests/esphome/test_host.py [--host 127.0.0.1] [--port 6053]

It talks to the build the way Home Assistant does, through aioesphomeapi (which
ESPHome installs): it reads the entities and their states, presses buttons,
calls the four actions, and holds the serial proxy the way the integration does
for a file transfer, including a speed change it does not undo.
"""

from __future__ import annotations

import argparse
import json
import asyncio
import sys
import time
from typing import Any

from aioesphomeapi import (
    APIClient,
    BinarySensorState,
    SelectState,
    SwitchState,
    TextSensorState,
)

PASSED: list[str] = []
FAILED: list[str] = []

EXPECTED_ENTITIES = {
    "switch": {"Power"},
    "select": {"Input", "Output resolution"},
    "text_sensor": {"Loaded profile", "Firmware", "Model", "Component version"},
    "binary_sensor": {"File transfer in progress"},
}
EXPECTED_ACTIONS = {
    "rt4k_press": ({"key": 3}, 100),
    "rt4k_load_profile": ({"path": 3}, 100),
    "rt4k_svs": ({"input": 1, "new": 0}, 100),
    "rt4k_command": ({"text": 3, "timeout": 2}, 2),
}


def check(name: str, ok: bool, detail: Any = "") -> None:
    (PASSED if ok else FAILED).append(name)
    print(f"{'ok  ' if ok else 'FAIL'} {name}" + (f"  ({detail})" if detail and not ok else ""))


class Device:
    def __init__(self, client: APIClient) -> None:
        self.client = client
        self.by_key: dict[int, Any] = {}
        self.by_name: dict[tuple[str, str], Any] = {}
        self.states: dict[int, Any] = {}
        self.services: dict[str, Any] = {}
        self.changed = asyncio.Event()
        self.proxy_rx = bytearray()

    async def start(self) -> None:
        entities, services = await self.client.list_entities_services()
        for entity in entities:
            kind = type(entity).__name__.replace("Info", "")
            kind = {
                "Switch": "switch",
                "Select": "select",
                "TextSensor": "text_sensor",
                "BinarySensor": "binary_sensor",
                "Button": "button",
            }.get(kind, kind)
            self.by_key[entity.key] = entity
            self.by_name[(kind, entity.name)] = entity
        self.services = {service.name: service for service in services}
        self.client.subscribe_states(self._on_state)

    def _on_state(self, state: Any) -> None:
        self.states[state.key] = state
        self.changed.set()

    def entity(self, kind: str, name: str) -> Any:
        return self.by_name[(kind, name)]

    def state(self, kind: str, name: str) -> Any:
        entity = self.by_name.get((kind, name))
        if entity is None:
            return None
        state = self.states.get(entity.key)
        if state is None or getattr(state, "missing_state", False):
            return None
        return state.state

    async def wait_for(self, kind: str, name: str, value: Any, timeout: float = 10.0) -> bool:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.state(kind, name) == value:
                return True
            self.changed.clear()
            try:
                await asyncio.wait_for(self.changed.wait(), end - time.monotonic())
            except TimeoutError:
                break
        return self.state(kind, name) == value

    async def action(self, name: str, data: dict[str, Any], *, response: bool | None = True,
                     timeout: float = 30.0) -> Any:
        service = self.services[name]
        return await self.client.execute_service(
            service, data, return_response=response, timeout=timeout
        )

    def select(self, name: str, option: str) -> None:
        entity = self.entity("select", name)
        self.client.select_command(entity.key, option, entity.device_id)

    def switch(self, name: str, state: bool) -> None:
        entity = self.entity("switch", name)
        self.client.switch_command(entity.key, state, entity.device_id)

    def press_button(self, name: str) -> None:
        entity = self.entity("button", name)
        self.client.button_command(entity.key, entity.device_id)


async def run(host: str, port: int) -> None:
    client = APIClient(host, port, None)
    await client.connect(login=True)
    info = await client.device_info()
    dev = Device(client)
    await dev.start()

    # -- entities and the sub-device
    rt4k_device = next((d for d in info.devices if d.name == "RetroTINK 4K"), None)
    check("sub-device RetroTINK 4K exists", rt4k_device is not None, info.devices)
    for kind, names in EXPECTED_ENTITIES.items():
        for name in names:
            entity = dev.by_name.get((kind, name))
            check(f"{kind} '{name}' exists", entity is not None)
            if entity is not None and rt4k_device is not None:
                check(f"{kind} '{name}' is on the sub-device", entity.device_id == rt4k_device.device_id,
                      entity.device_id)
    key_buttons = [e for (kind, _), e in dev.by_name.items()
                   if kind == "button" and e.device_id == getattr(rt4k_device, "device_id", -1)]
    check("52 remote buttons on the sub-device", len(key_buttons) == 52, len(key_buttons))
    enabled = sorted(e.name for e in key_buttons if not e.disabled_by_default)
    check("19 remote buttons enabled by default", len(enabled) == 19, enabled)
    for name, (args, mode) in EXPECTED_ACTIONS.items():
        service = dev.services.get(name)
        check(f"action {name} exists", service is not None)
        if service is None:
            continue
        got = {arg.name: int(arg.type) for arg in service.args}
        check(f"action {name} arguments", got == args, got)
        check(f"action {name} response mode", int(service.supports_response) == mode,
              service.supports_response)
    check("the config's own YAML action is listed too", "test_echo" in dev.services, list(dev.services))
    inputs = dev.entity("select", "Input").options
    check("Input select lists 20 inputs, HDMI first", len(inputs) == 20 and inputs[0] == "HDMI", inputs)
    outputs = dev.entity("select", "Output resolution").options
    check("Output select lists 15 modes", len(outputs) == 15 and outputs[0] == "4K60", outputs)

    # -- first state
    check("Power on", await dev.wait_for("switch", "Power", True))
    check("Firmware 1.99.28", await dev.wait_for("text_sensor", "Firmware", "1.99.28"))
    check("Model RT4KPRO", await dev.wait_for("text_sensor", "Model", "RT4KPRO"))
    check("Component version 0.8.0", await dev.wait_for("text_sensor", "Component version", "0.8.0"))
    check("Loaded profile", await dev.wait_for("text_sensor", "Loaded profile",
                                               "Consoles/SNES 240p.rt4"))
    check("Input HDMI", await dev.wait_for("select", "Input", "HDMI"))
    check("Output 4K60", await dev.wait_for("select", "Output resolution", "4K60"))
    check("No file transfer", await dev.wait_for("binary_sensor", "File transfer in progress", False))

    # -- actions
    result = await dev.action("rt4k_press", {"key": "menu"})
    check("press menu succeeds", result is not None and result.success, result)
    result = await dev.action("rt4k_press", {"key": "jump"})
    check("press jump is refused", result is not None and not result.success
          and "not a RetroTINK remote button" in result.error_message, result)
    result = await dev.action("rt4k_command", {"text": "ver", "timeout": 2.0})
    lines = json.loads(result.response_data or b"{}").get("lines") if result else None
    check("command ver answers", result is not None and result.success and lines
          and lines[0] == "RT4KPRO, FW Version: 1.99.28", result)
    result = await dev.action("rt4k_command", {"text": "baud 500000", "timeout": 2.0})
    check("command baud is refused", result is not None and not result.success, result)
    result = await dev.action("rt4k_load_profile", {"path": "/profile/Consoles/Genesis 240p.rt4"})
    check("load_profile succeeds", result is not None and result.success, result)
    check("Loaded profile follows", await dev.wait_for("text_sensor", "Loaded profile",
                                                       "Consoles/Genesis 240p.rt4"))
    result = await dev.action("rt4k_load_profile", {"path": "Nope/missing.rt4"})
    check("load_profile of a missing file fails", result is not None and not result.success
          and "prof load fail" in result.error_message, result)
    result = await dev.action("rt4k_svs", {"input": 2, "new": True})
    check("svs succeeds", result is not None and result.success, result)

    # -- entities
    dev.select("Input", "SCART RGBS")
    check("Input select to SCART RGBS", await dev.wait_for("select", "Input", "SCART RGBS"))
    dev.select("Output resolution", "1080p60")
    check("Output select to 1080p60", await dev.wait_for("select", "Output resolution", "1080p60"))
    dev.press_button("Profile 2")
    check("Profile 2 button loads its profile", await dev.wait_for(
        "text_sensor", "Loaded profile", "Consoles/Genesis 240p.rt4"))
    dev.press_button("Profile 1")
    check("Profile 1 button loads its profile", await dev.wait_for(
        "text_sensor", "Loaded profile", "Consoles/SNES 240p.rt4"))
    dev.press_button("480p")
    check("480p button sets the output", await dev.wait_for("select", "Output resolution", "480p60"))

    # -- YAML actions, through template buttons
    dev.press_button("Test load Genesis")
    check("rt4k.load_profile from YAML", await dev.wait_for(
        "text_sensor", "Loaded profile", "Consoles/Genesis 240p.rt4"))
    dev.press_button("Test press menu")
    dev.press_button("Test SVS 3")
    dev.press_button("Test command ver")
    await asyncio.sleep(1.0)

    # -- power
    dev.switch("Power", False)
    check("Power off", await dev.wait_for("switch", "Power", False))
    await asyncio.sleep(5)
    check("Stays off while in standby", dev.state("switch", "Power") is False)
    result = await dev.action("rt4k_press", {"key": "menu"})
    check("press while in standby fails", result is not None and not result.success, result)
    dev.switch("Power", True)
    check("Power on again", await dev.wait_for("switch", "Power", True))
    check("Start-up profile after waking", await dev.wait_for(
        "text_sensor", "Loaded profile", "Consoles/SNES 240p.rt4", timeout=12))

    # -- a file transfer: Home Assistant holds the serial proxy
    await hold_and_release(dev, client, return_to_9600=True)
    await hold_and_release(dev, client, return_to_9600=False)

    await client.disconnect()


async def proxy_command(client: APIClient, dev: Device, text: str, until: str, timeout: float = 3.0) -> str:
    """Write a line through the proxy and wait for a reply line that starts with until."""
    dev.proxy_rx.clear()
    client.serial_proxy_write(0, (text + "\r").encode())
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        for raw in bytes(dev.proxy_rx).replace(b"\r", b"\n").split(b"\n"):
            line = raw.decode("latin-1").replace("[COM] ", "").strip()
            if line.startswith(until):
                return line
        await asyncio.sleep(0.02)
    return ""


async def hold_and_release(dev: Device, client: APIClient, *, return_to_9600: bool) -> None:
    label = "back at 9600" if return_to_9600 else "left at 500000"
    unsub = client.subscribe_serial_proxy_data(lambda msg: dev.proxy_rx.extend(msg.data))
    await client.serial_proxy_subscribe_await_response(0)
    check(f"[{label}] File transfer in progress turns on",
          await dev.wait_for("binary_sensor", "File transfer in progress", True))
    line = await proxy_command(client, dev, "baud 500000", "baud switching")
    check(f"[{label}] proxy: baud 500000 accepted", line.startswith("baud switching"), line)
    await client.serial_proxy_configure_await_response(0, 500000)
    await asyncio.sleep(0.1)
    line = await proxy_command(client, dev, "baud ok", "baud confirmed")
    check(f"[{label}] proxy: 500000 confirmed", line.startswith("baud confirmed"), line)

    # A press while the line is held waits, then goes out after release
    start = time.monotonic()
    press = asyncio.create_task(dev.action("rt4k_press", {"key": "prof3"}))
    line = await proxy_command(client, dev, "prof get", "prof loaded")
    check(f"[{label}] proxy: prof get at 500000", line.startswith("prof loaded"), line)
    await asyncio.sleep(2.0)
    check(f"[{label}] press waits while held", not press.done())

    if return_to_9600:
        line = await proxy_command(client, dev, "baud 9600", "baud switching")
        await client.serial_proxy_configure_await_response(0, 9600)
        await asyncio.sleep(0.1)
        line = await proxy_command(client, dev, "baud ok", "baud confirmed")
        check(f"[{label}] proxy: back to 9600", line.startswith("baud confirmed"), line)
    await client.serial_proxy_unsubscribe_await_response(0)
    unsub()
    check(f"[{label}] File transfer in progress turns off",
          await dev.wait_for("binary_sensor", "File transfer in progress", False))
    result = await press
    waited = time.monotonic() - start
    check(f"[{label}] queued press goes out after release", result is not None and result.success,
          (result, round(waited, 1)))
    check(f"[{label}] Profile 3 loaded after release", await dev.wait_for(
        "text_sensor", "Loaded profile", "Consoles/PS1 480i.rt4", timeout=20))
    check(f"[{label}] still on after re-sync", dev.state("switch", "Power") is True)
    # Back to a known start for the next round
    await dev.action("rt4k_press", {"key": "prof1"})

    # A press held longer than 10 s fails with a clear error
    if return_to_9600:
        await client.serial_proxy_subscribe_await_response(0)
        result = await dev.action("rt4k_press", {"key": "menu"})
        check("[long hold] press fails after 10 s", result is not None and not result.success
              and "file transfer" in result.error_message.lower(), result)
        await client.serial_proxy_unsubscribe_await_response(0)
        await dev.wait_for("binary_sensor", "File transfer in progress", False)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=6053)
    args = parser.parse_args()
    asyncio.run(run(args.host, args.port))
    print(f"\n{len(PASSED)} passed, {len(FAILED)} failed")
    for name in FAILED:
        print(f"  failed: {name}")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
