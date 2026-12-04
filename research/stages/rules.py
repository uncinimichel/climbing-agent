"""Changing settings from the Rules screen (human only).

    rules.set      set one setting, or one agent's model or pass mark, with a note
    rules.reset    put it back to the value in the code
    rules.history  every change: who, when, from what, to what, why

See research/settings.py for what can be changed and how a change takes effect. The
screen itself is read with web.rules.
"""
from __future__ import annotations

from research import settings
from research.core.actions import ActionError, action, require_human

STAGE = "rules"


@action("rules.set", stage=STAGE,
        summary="Human only: change one setting, or one agent's model or pass mark, with a note saying why (takes effect at once; recorded in the history and in every run started while it is active)",
        params={"type": "object", "additionalProperties": False, "required": ["key", "value", "note"],
                "properties": {"key": {"type": "string", "minLength": 3,
                                       "description": "<module>.<NAME>, or agent:<name>:model, or agent:<name>:pass_marks.<metric>"},
                               "value": {}, "note": {"type": "string", "minLength": 5}}})
def set_(actor, key, value, note):
    require_human(actor, "changing a setting")
    try:
        return settings.set_value(key, value, actor, note)
    except settings.SettingError as e:
        raise ActionError(str(e)) from e


@action("rules.reset", stage=STAGE, summary="Human only: put one setting back to the value in the code",
        params={"type": "object", "additionalProperties": False, "required": ["key"],
                "properties": {"key": {"type": "string", "minLength": 3}, "note": {"type": "string"}}})
def reset(actor, key, note=None):
    require_human(actor, "resetting a setting")
    try:
        return settings.reset(key, actor, note or "reset")
    except settings.SettingError as e:
        raise ActionError(str(e)) from e


@action("rules.history", stage=STAGE, summary="Every change made to a setting from the Rules screen: who, when, from what, to what and why",
        params={"type": "object", "additionalProperties": False, "properties": {}})
def history(actor):
    doc = settings.load()
    return {"active": doc["values"], "history": list(reversed(doc["history"]))}
