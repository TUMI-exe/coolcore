"""Power profiles for the four modes.

Only standard, documented options of the active Windows power plan are used
(the same ones as the Windows power mode slider and Control Panel's advanced
power options). Hardware thermal protection, BIOS limits and voltages are
never touched. Changes are applied and restored through changes.ChangeManager,
which records originals in the recovery journal.
"""
from __future__ import annotations

from . import winapi

BOOST_NAMES = {0: "Disabled", 1: "Enabled", 2: "Aggressive", 3: "Efficient enabled",
               4: "Efficient aggressive", 5: "Aggressive at guaranteed",
               6: "Efficient aggressive at guaranteed"}

PROFILES = {
    "smart": {
        "label": "Smart",
        "overlay": None, "max_state": (None, None), "boost": (None, None),
        "benefit": "Uses your own Windows power settings.",
        "disadvantages": [],
    },
    "smart_hot": {
        "label": "Smart (heat control)",
        "overlay": None, "max_state": (90, 85), "boost": (None, None),
        "benefit": "Slightly lower peak CPU speed while the PC is running hot.",
        "disadvantages": ["Demanding tasks can take a little longer while active."],
    },
    "cooling": {
        "label": "Cooling",
        "overlay": winapi.OVERLAY_BEST_EFFICIENCY, "max_state": (80, 70), "boost": (0, 0),
        "benefit": "Lower CPU power draw, which usually means less heat and fan noise.",
        "disadvantages": ["Demanding apps (rendering, exports, games) will run slower.",
                          "Turbo boost is off, so short bursts of work are slower."],
    },
    "performance": {
        "label": "Performance",
        "overlay": winapi.OVERLAY_BEST_PERFORMANCE, "max_state": (100, 100), "boost": (None, None),
        "benefit": "Lets the CPU run at full speed for demanding apps.",
        "disadvantages": ["More heat, more fan noise and shorter battery life."],
    },
    "battery": {
        "label": "Battery Saver",
        "overlay": winapi.OVERLAY_BEST_EFFICIENCY, "max_state": (None, 70), "boost": (None, 0),
        "benefit": "Longer battery life when unplugged.",
        "disadvantages": ["On battery, apps run slower; plugged in is unchanged except the "
                          "power mode."],
    },
}
