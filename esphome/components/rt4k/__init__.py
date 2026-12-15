"""RetroTINK 4K control for ESPHome.

Power, input, output resolution, the loaded profile, profile loading and the
remote's buttons, over the RT4K's serial line (the HD-15 port, or USB through a
usb_uart channel). The component shares the line with a serial_proxy, which the
RetroTINK integration (rt4k) in Home Assistant uses for the SD card: while
Home Assistant holds the proxy, the component waits.

    rt4k:
      uart_id: rt4k_uart
      serial_proxy_id: rt4k_serial_proxy
      device_id: retrotink

Every entity sits on the ESPHome sub-device named by device_id. Their names are
fixed because the integration looks them up; change how they show in Home
Assistant instead.
"""

from esphome import automation
import esphome.codegen as cg
from esphome.components import (
    binary_sensor,
    button,
    select,
    serial_proxy,
    switch,
    text_sensor,
    uart,
)
import esphome.config_validation as cv
from esphome.const import (
    CONF_DEVICE_ID,
    CONF_DISABLED_BY_DEFAULT,
    CONF_ID,
    CONF_INPUT,
    CONF_MODEL,
    CONF_NAME,
    CONF_OUTPUT,
    CONF_PORT,
    CONF_TIMEOUT,
    CONF_TRIGGER_ID,
    CONF_UART_ID,
    ENTITY_CATEGORY_DIAGNOSTIC,
)
from esphome.core import CORE

CODEOWNERS = ["@runzaring"]
DEPENDENCIES = ["uart", "serial_proxy", "api"]
AUTO_LOAD = ["switch", "select", "button", "text_sensor", "binary_sensor", "json"]
MULTI_CONF = False

# One version for the component and the RetroTINK integration (the release tag)
COMPONENT_VERSION = "0.8.0"

CONF_SERIAL_PROXY_ID = "serial_proxy_id"
CONF_POLL_INTERVAL = "poll_interval"
CONF_SVS_KEEPALIVE = "svs_keepalive"
CONF_SCAN_SPEEDS = "scan_speeds"
CONF_HOME_ASSISTANT_ACTIONS = "home_assistant_actions"
CONF_REMOTE_BUTTONS = "remote_buttons"
CONF_POWER = "power"
CONF_LOADED_PROFILE = "loaded_profile"
CONF_FIRMWARE = "firmware"
CONF_RT4K_MODEL = "rt4k_model"
CONF_FILE_TRANSFER = "file_transfer"
CONF_COMPONENT_VERSION = "component_version"
CONF_ON_POWER = "on_power"
CONF_ON_PROFILE_LOADED = "on_profile_loaded"
CONF_ON_INPUT = "on_input"
# esphome config hides any field whose name has "key" in it as a secret, so no field here uses that word
CONF_BUTTON = "button"
CONF_REMOTE_KEY = "remote_button"
CONF_PATH = "path"
CONF_NEW = "new"
CONF_TEXT = "text"
# Filled in by _expand: one button config per remote key
CONF_KEY_BUTTONS = "key_buttons"

rt4k_ns = cg.esphome_ns.namespace("rt4k")
RT4KComponent = rt4k_ns.class_("RT4KComponent", cg.Component)
RT4KPowerSwitch = rt4k_ns.class_("RT4KPowerSwitch", switch.Switch)
RT4KNumberSelect = rt4k_ns.class_("RT4KNumberSelect", select.Select)
RT4KKeyButton = rt4k_ns.class_("RT4KKeyButton", button.Button)
PressAction = rt4k_ns.class_("PressAction", automation.Action)
LoadProfileAction = rt4k_ns.class_("LoadProfileAction", automation.Action)
SVSAction = rt4k_ns.class_("SVSAction", automation.Action)
CommandAction = rt4k_ns.class_("CommandAction", automation.Action)
PowerTrigger = rt4k_ns.class_("PowerTrigger", automation.Trigger.template(cg.bool_))
ProfileLoadedTrigger = rt4k_ns.class_(
    "ProfileLoadedTrigger", automation.Trigger.template(cg.std_string)
)
InputTrigger = rt4k_ns.class_(
    "InputTrigger", automation.Trigger.template(cg.int_, cg.std_string)
)

# ---------------------------------------------------------------- the RT4K's lists
# From custom_components/rt4k/control.py, which the integration and its tests use.

INPUTS = {
    0: "HDMI",
    3: "Front CVBS",
    4: "Front YC",
    7: "RCA YPbPr",
    8: "RCA RGsB",
    9: "RCA CVBS",
    12: "SCART RGBS",
    13: "SCART RGsB",
    14: "SCART YPbPr",
    15: "SCART CVBS-20",
    16: "SCART CVBS-G",
    17: "SCART YC",
    20: "HD15 RGBHV",
    21: "HD15 RGBS",
    22: "HD15 RGsB",
    23: "HD15 YPbPr",
    24: "HD15 CVBS-H",
    25: "HD15 CVBS-G",
    26: "HD15 YC",
    27: "HD15 YC-Enh",
}

OUTPUTS = {
    0: "4K60",
    1: "4K50",
    2: "1080p60",
    3: "1080p50",
    4: "1440p60",
    5: "1440p50",
    6: "1080p100",
    7: "1440p100",
    8: "1080p120",
    9: "1440p120",
    13: "480p60",
    69: "Custom 1",
    70: "Custom 2",
    71: "Custom 3",
    72: "Custom 4",
}

MODELS = {"rt4k": "RT4KPRO", "rt4k_ce": "RT4KCE", "rt6x_ce": "RT6XCE"}


def input_options(model: str) -> dict[int, str]:
    """Enhanced Y/C is the 4K Pro's, and the 6X CE has no HDMI (control.py input_options)."""
    options = dict(INPUTS)
    if model in ("RT4KCE", "RT6XCE"):
        options.pop(27)
    if model == "RT6XCE":
        options.pop(0)
    return options


def output_options(model: str) -> dict[int, str]:
    """The 6X stops at 1440p60 and has 6 custom slots (control.py output_options)."""
    if not model.startswith("RT6X"):
        return dict(OUTPUTS)
    kept = (2, 3, 4, 5, 13, 69, 70, 71, 72)
    options = {number: name for number, name in OUTPUTS.items() if number in kept}
    options[73] = "Custom 5"
    options[74] = "Custom 6"
    return options


# (key, entity name, enabled by default). The 52 keys of control.py REMOTE_KEYS, in order.
REMOTE_BUTTONS = [
    ("pwr", "Power button", False),
    ("menu", "Menu", True),
    ("up", "Up", True),
    ("down", "Down", True),
    ("left", "Left", True),
    ("right", "Right", True),
    ("ok", "OK", True),
    ("back", "Back", True),
    ("diag", "Diagnostics", False),
    ("stat", "Statistics", False),
    ("input", "Input button", False),
    ("output", "Output button", False),
    ("scaler", "Scaler", False),
    ("sfx", "Effects", False),
    ("adc", "ADC", False),
    ("col", "Color", False),
    ("aud", "Audio", False),
    ("prof", "Profiles", False),
    *((f"prof{n}", f"Profile {n}", True) for n in range(1, 13)),
    ("gain", "Auto gain", False),
    ("phase", "Auto phase", False),
    ("pause", "Pause", False),
    ("safe", "Safe mode", False),
    ("genlock", "Genlock", False),
    ("buffer", "Triple buffer", False),
    ("res4k", "4K", False),
    ("res1080p", "1080p", False),
    ("res1440p", "1440p", False),
    ("res480p", "480p", False),
    *((f"res{n}", f"Custom {n}", False) for n in range(1, 5)),
    *((f"aux{n}", f"AUX {n}", False) for n in range(1, 9)),
]
assert len(REMOTE_BUTTONS) == 52

# ---------------------------------------------------------------- schema

# Each entity: its config key, its fixed name, and its schema
ENTITIES = {
    CONF_POWER: (
        "Power",
        switch.switch_schema(
            RT4KPowerSwitch, icon="mdi:power", default_restore_mode="DISABLED"
        ),
    ),
    CONF_INPUT: (
        "Input",
        select.select_schema(RT4KNumberSelect, icon="mdi:video-input-component"),
    ),
    CONF_OUTPUT: (
        "Output resolution",
        select.select_schema(RT4KNumberSelect, icon="mdi:monitor"),
    ),
    CONF_LOADED_PROFILE: (
        "Loaded profile",
        text_sensor.text_sensor_schema(icon="mdi:file-cog-outline"),
    ),
    CONF_FIRMWARE: (
        "Firmware",
        text_sensor.text_sensor_schema(
            icon="mdi:chip", entity_category=ENTITY_CATEGORY_DIAGNOSTIC
        ),
    ),
    CONF_RT4K_MODEL: (
        "Model",
        text_sensor.text_sensor_schema(
            icon="mdi:information-outline",
            entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
        ),
    ),
    CONF_FILE_TRANSFER: (
        "File transfer in progress",
        binary_sensor.binary_sensor_schema(
            icon="mdi:file-sync-outline", entity_category=ENTITY_CATEGORY_DIAGNOSTIC
        ),
    ),
    CONF_COMPONENT_VERSION: (
        "Component version",
        text_sensor.text_sensor_schema(
            icon="mdi:tag-outline", entity_category=ENTITY_CATEGORY_DIAGNOSTIC
        ),
    ),
}

KEY_BUTTON_SCHEMA = button.button_schema(RT4KKeyButton, icon="mdi:remote").extend(
    {cv.Required(CONF_REMOTE_KEY): cv.one_of(*(key for key, _, _ in REMOTE_BUTTONS))}
)


def _fixed_name(name: str):
    def validate(value):
        if value != name:
            raise cv.Invalid(
                f"The rt4k entities keep their names (this one is '{name}'), because the "
                "RetroTINK integration finds them by name. Rename it in Home "
                "Assistant instead."
            )
        return value

    return validate


def _expand(config):
    """Fill in every entity, each on the RT4K's sub-device, before validation."""
    if not isinstance(config, dict):
        raise cv.Invalid("Expected a dictionary")
    config = dict(config)
    device = config.get(CONF_DEVICE_ID)
    for key, (name, _) in ENTITIES.items():
        entity = config.get(key)
        if entity is None:
            entity = {}
        if not isinstance(entity, dict):
            raise cv.Invalid(f"{key}: expected a dictionary of entity options")
        entity = dict(entity)
        entity.setdefault(CONF_NAME, name)
        if device is not None:
            entity.setdefault(CONF_DEVICE_ID, device)
        config[key] = entity
    if CONF_KEY_BUTTONS in config:
        raise cv.Invalid(f"{CONF_KEY_BUTTONS} is filled in by the component")
    buttons = []
    if config.get(CONF_REMOTE_BUTTONS, True) is not False:
        for key, name, enabled in REMOTE_BUTTONS:
            entity = {CONF_REMOTE_KEY: key, CONF_NAME: name, CONF_DISABLED_BY_DEFAULT: not enabled}
            if device is not None:
                entity[CONF_DEVICE_ID] = device
            buttons.append(entity)
    config[CONF_KEY_BUTTONS] = buttons
    return config


def _entity_schema(key):
    name, schema = ENTITIES[key]
    return schema.extend({cv.Required(CONF_NAME): _fixed_name(name)})


CONFIG_SCHEMA = cv.All(
    _expand,
    cv.Schema(
        {
            cv.GenerateID(): cv.declare_id(RT4KComponent),
            cv.Required(CONF_UART_ID): cv.use_id(uart.UARTComponent),
            cv.Required(CONF_SERIAL_PROXY_ID): cv.use_id(serial_proxy.SerialProxy),
            cv.Required(CONF_DEVICE_ID): cv.sub_device_id,
            cv.Optional(CONF_MODEL, default="rt4k"): cv.one_of(*MODELS, lower=True),
            cv.Optional(
                CONF_POLL_INTERVAL, default="2s"
            ): cv.positive_time_period_milliseconds,
            cv.Optional(
                CONF_SVS_KEEPALIVE, default="0s"
            ): cv.positive_time_period_milliseconds,
            cv.Optional(CONF_SCAN_SPEEDS, default=True): cv.boolean,
            cv.Optional(CONF_HOME_ASSISTANT_ACTIONS, default=True): cv.boolean,
            cv.Optional(CONF_REMOTE_BUTTONS, default=True): cv.boolean,
            **{cv.Required(key): _entity_schema(key) for key in ENTITIES},
            cv.Required(CONF_KEY_BUTTONS): cv.ensure_list(KEY_BUTTON_SCHEMA),
            cv.Optional(CONF_ON_POWER): automation.validate_automation(
                {cv.GenerateID(CONF_TRIGGER_ID): cv.declare_id(PowerTrigger)}
            ),
            cv.Optional(CONF_ON_PROFILE_LOADED): automation.validate_automation(
                {cv.GenerateID(CONF_TRIGGER_ID): cv.declare_id(ProfileLoadedTrigger)}
            ),
            cv.Optional(CONF_ON_INPUT): automation.validate_automation(
                {cv.GenerateID(CONF_TRIGGER_ID): cv.declare_id(InputTrigger)}
            ),
        }
    ).extend(cv.COMPONENT_SCHEMA),
)


def _final_validate(config):
    poll = config[CONF_POLL_INTERVAL].total_milliseconds
    if poll < 500:
        raise cv.Invalid("poll_interval must be at least 500ms")
    return config


FINAL_VALIDATE_SCHEMA = _final_validate


def _host_port(uart_id):
    for conf in CORE.config.get("uart") or []:
        if conf[CONF_ID] == uart_id:
            return conf.get(CONF_PORT)
    return None


def _uart_baud(uart_id):
    for conf in CORE.config.get("uart") or []:
        if conf[CONF_ID] == uart_id:
            return conf.get("baud_rate")
    for conf in CORE.config.get("usb_uart") or []:
        for channel in conf.get("channels") or []:
            if channel.get(CONF_ID) == uart_id:
                return channel.get("baud_rate")
    return None


async def to_code(config):
    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)

    cg.add_define("USE_SERIAL_PROXY_TAP")
    cg.add_define("RT4K_COMPONENT_VERSION", COMPONENT_VERSION)

    uart_component = await cg.get_variable(config[CONF_UART_ID])
    cg.add(var.set_uart(uart_component))
    proxy = await cg.get_variable(config[CONF_SERIAL_PROXY_ID])
    cg.add(var.set_proxy(proxy))
    baud = _uart_baud(config[CONF_UART_ID]) or 9600
    cg.add(var.set_line_baud(baud))
    cg.add(var.set_poll_interval(config[CONF_POLL_INTERVAL]))
    cg.add(var.set_svs_keepalive(config[CONF_SVS_KEEPALIVE]))
    cg.add(var.set_scan_speeds(config[CONF_SCAN_SPEEDS]))
    cg.add(var.set_register_actions(config[CONF_HOME_ASSISTANT_ACTIONS]))
    if uart.is_host_uart(config[CONF_UART_ID], CORE.config):
        if port := _host_port(config[CONF_UART_ID]):
            cg.add(var.set_host_port(port))

    if config[CONF_HOME_ASSISTANT_ACTIONS]:
        # The four actions register themselves at setup, with responses
        cg.add_define("USE_API_USER_DEFINED_ACTIONS")
        cg.add_define("USE_API_CUSTOM_SERVICES")
        cg.add_define("USE_API_USER_DEFINED_ACTION_RESPONSES")
        cg.add_define("USE_API_USER_DEFINED_ACTION_RESPONSES_JSON")

    model = MODELS[config[CONF_MODEL]]

    power = await switch.new_switch(config[CONF_POWER])
    cg.add(power.set_parent(var))
    cg.add(var.set_power_switch(power))

    inputs = input_options(model)
    input_select = await select.new_select(
        config[CONF_INPUT], options=list(inputs.values())
    )
    cg.add(input_select.set_parent(var))
    cg.add(input_select.set_numbers(list(inputs)))
    cg.add(var.set_input_select(input_select))

    outputs = output_options(model)
    output_select = await select.new_select(
        config[CONF_OUTPUT], options=list(outputs.values())
    )
    cg.add(output_select.set_parent(var))
    cg.add(output_select.set_is_output(True))
    cg.add(output_select.set_numbers(list(outputs)))
    cg.add(var.set_output_select(output_select))

    for key, setter in (
        (CONF_LOADED_PROFILE, var.set_profile_sensor),
        (CONF_FIRMWARE, var.set_firmware_sensor),
        (CONF_RT4K_MODEL, var.set_model_sensor),
        (CONF_COMPONENT_VERSION, var.set_version_sensor),
    ):
        sensor = await text_sensor.new_text_sensor(config[key])
        cg.add(setter(sensor))

    transfer = await binary_sensor.new_binary_sensor(config[CONF_FILE_TRANSFER])
    cg.add(var.set_transfer_sensor(transfer))

    for conf in config[CONF_KEY_BUTTONS]:
        key_button = await button.new_button(conf)
        cg.add(key_button.set_parent(var))
        cg.add(key_button.set_key(conf[CONF_REMOTE_KEY]))

    for conf in config.get(CONF_ON_POWER, []):
        trigger = cg.new_Pvariable(conf[CONF_TRIGGER_ID], var)
        await automation.build_automation(trigger, [(cg.bool_, "x")], conf)
    for conf in config.get(CONF_ON_PROFILE_LOADED, []):
        trigger = cg.new_Pvariable(conf[CONF_TRIGGER_ID], var)
        await automation.build_automation(trigger, [(cg.std_string, "x")], conf)
    for conf in config.get(CONF_ON_INPUT, []):
        trigger = cg.new_Pvariable(conf[CONF_TRIGGER_ID], var)
        await automation.build_automation(
            trigger, [(cg.int_, "x"), (cg.std_string, "name")], conf
        )


# ---------------------------------------------------------------- YAML actions


@automation.register_action(
    "rt4k.press",
    PressAction,
    cv.maybe_simple_value(
        {
            cv.GenerateID(): cv.use_id(RT4KComponent),
            cv.Required(CONF_BUTTON): cv.templatable(cv.string),
        },
        key=CONF_BUTTON,
    ),
    synchronous=True,
)
async def press_to_code(config, action_id, template_arg, args):
    var = cg.new_Pvariable(action_id, template_arg)
    await cg.register_parented(var, config[CONF_ID])
    cg.add(var.set_key(await cg.templatable(config[CONF_BUTTON], args, cg.std_string)))
    return var


@automation.register_action(
    "rt4k.load_profile",
    LoadProfileAction,
    cv.maybe_simple_value(
        {
            cv.GenerateID(): cv.use_id(RT4KComponent),
            cv.Required(CONF_PATH): cv.templatable(cv.string),
        },
        key=CONF_PATH,
    ),
    synchronous=True,
)
async def load_profile_to_code(config, action_id, template_arg, args):
    var = cg.new_Pvariable(action_id, template_arg)
    await cg.register_parented(var, config[CONF_ID])
    cg.add(var.set_path(await cg.templatable(config[CONF_PATH], args, cg.std_string)))
    return var


@automation.register_action(
    "rt4k.svs",
    SVSAction,
    cv.maybe_simple_value(
        {
            cv.GenerateID(): cv.use_id(RT4KComponent),
            cv.Required(CONF_INPUT): cv.templatable(cv.int_range(min=0, max=9999)),
            cv.Optional(CONF_NEW, default=True): cv.templatable(cv.boolean),
        },
        key=CONF_INPUT,
    ),
    synchronous=True,
)
async def svs_to_code(config, action_id, template_arg, args):
    var = cg.new_Pvariable(action_id, template_arg)
    await cg.register_parented(var, config[CONF_ID])
    cg.add(var.set_input(await cg.templatable(config[CONF_INPUT], args, cg.int_)))
    cg.add(var.set_is_new(await cg.templatable(config[CONF_NEW], args, cg.bool_)))
    return var


@automation.register_action(
    "rt4k.command",
    CommandAction,
    cv.maybe_simple_value(
        {
            cv.GenerateID(): cv.use_id(RT4KComponent),
            cv.Required(CONF_TEXT): cv.templatable(cv.string),
            cv.Optional(CONF_TIMEOUT, default="3s"): cv.templatable(
                cv.positive_time_period_milliseconds
            ),
        },
        key=CONF_TEXT,
    ),
    synchronous=True,
)
async def command_to_code(config, action_id, template_arg, args):
    var = cg.new_Pvariable(action_id, template_arg)
    await cg.register_parented(var, config[CONF_ID])
    cg.add(var.set_text(await cg.templatable(config[CONF_TEXT], args, cg.std_string)))
    cg.add(var.set_timeout(await cg.templatable(config[CONF_TIMEOUT], args, cg.uint32)))
    return var
