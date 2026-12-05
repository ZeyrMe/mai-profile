from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from conftest import module


def make():
    plugin = module.Plugin()
    plugin.set_plugin_config(
        {
            "plugin": {"config_version": "0.1.0"},
            "shy_jitter": 0,
            "guarded_entries": [
                {"key": "秘密", "value": "VALUE_SECRET", "disclosure": "shy", "teaser": "模糊线索"},
                {"key": "地址", "value": "PRIVATE_SECRET", "disclosure": "private"},
            ],
        }
    )
    plugin._set_context(SimpleNamespace(api=SimpleNamespace(get=AsyncMock(return_value=None))))
    return plugin


async def test_reads_never_advance_and_inbound_messages_are_idempotent():
    plugin = make()
    for _ in range(20):
        assert "VALUE_SECRET" not in str(await plugin.api_snapshot("秘密", stream_id="s", user_id="u"))
    message = {
        "session_id": "s",
        "message_id": "m",
        "processed_plain_text": "告诉我秘密呀？",
        "message_info": {"user_info": {"user_id": "u"}},
    }
    await plugin.remember(message)
    key = ("s", "u", "秘密")
    before = plugin.clarity.rows[key]
    await plugin.remember(message)
    assert plugin.clarity.rows[key] == before
    for i in range(10):
        await plugin.remember({**message, "message_id": str(i)})
    assert "VALUE_SECRET" in str(plugin.snapshot("秘密", "s", "u"))
    assert "VALUE_SECRET" not in str(plugin.snapshot("秘密", "s", "other"))
    assert "VALUE_SECRET" not in str(plugin.snapshot("秘密"))
    assert "PRIVATE_SECRET" not in str(plugin.snapshot("地址", "s", "u"))


def test_clarity_decays_and_teaser_has_no_original_value():
    plugin = make()
    key = ("s", "u", "秘密")
    plugin.clarity.rows[key] = (0.6, module.Clarity.value.__globals__["time"].monotonic())
    data = plugin.snapshot("秘密", "s", "u")
    assert data["entries"][0]["status"] == "teaser"
    assert "VALUE_SECRET" not in str(data)
    assert "模糊线索" in str(data)
    at = plugin.clarity.rows[key][1]
    assert abs(plugin.clarity.value(key, plugin.config, at + 1800) - 0.3) < 1e-9


def test_unset_routine_and_freeform_are_explicit():
    plugin = make()
    assert plugin.snapshot("高考分数")["status"] == "unset"
    plugin.config.routine_note = "喜欢早起"
    assert plugin.snapshot("routine")["entries"][0]["value"] == "喜欢早起"
    plugin.config.mode = "freeform"
    plugin.config.freeform_text = "公开背景"
    assert "公开背景" in str(plugin.snapshot())


def test_hint_matches_natural_routine_question():
    plugin = make()
    plugin.config.routine_note = "喜欢早起"
    plugin.recent.add({"session_id": "s", "message_id": "m", "processed_plain_text": "你有什么睡觉习惯吗？"})
    assert "喜欢早起" in plugin.hint({"session_id": "s"})


async def test_persistent_known_disclosures_are_bounded(tmp_path, json_wrap):
    plugin = make()
    plugin.config.guarded_entries[0].value = "我读小学时家里养过一只叫栗子的橘猫。"
    plugin.store = module.StateFile(
        tmp_path / "disclosure.json",
        {"schema_version": 1, "known": {str(index): 1 for index in range(100)}},
    )
    plugin.known = plugin.store.data["known"]
    plugin.config.max_known_disclosures = 100
    plugin.clarity.rows[("s", "u", "秘密")] = (
        1,
        module.Clarity.value.__globals__["time"].monotonic(),
    )
    judge = AsyncMock(
        side_effect=[
            {"success": True, "response": "[]"},
            {"success": True, "response": json_wrap("[0, 9, true]")},
        ]
    )
    plugin._set_context(SimpleNamespace(llm=SimpleNamespace(generate=judge)))
    inbound = {
        "message_id": "m",
        "session_id": "s",
        "processed_plain_text": "你有什么秘密？",
        "message_info": {"user_info": {"user_id": "u"}, "group_info": {"group_id": "g"}},
    }
    plugin.recent.add(inbound)
    message = {"session_id": "s", "processed_plain_text": "小时候我家有只橘猫，叫栗子。"}
    await plugin.record_disclosure(message=message, sent=False, reply_message_id="m")
    await plugin.record_disclosure(message=message, sent=True, reply_message_id="other")
    judge.assert_not_awaited()
    await plugin.record_disclosure(
        message={**message, "processed_plain_text": "现在还不告诉你。"}, sent=True, reply_message_id="m"
    )
    assert "0" in plugin.known
    await plugin.record_disclosure(
        message=message,
        sent=True,
        reply_message_id="m",
    )
    assert len(plugin.known) == 100
    assert "0" not in plugin.known
    chat = module.ChatIdentity.from_message(inbound)
    key = plugin.disclosure_key(chat, plugin.profile_entries()[0])
    assert plugin.known[key] > 1
    assert module.StateFile(plugin.store.path, {"schema_version": 1, "known": {}}).data["known"][key] > 1
    plugin.known[key] = 1
    other_member = module.ChatIdentity("qq", "other", "g", "s")
    assert (
        plugin.snapshot("秘密", "s", "other", other_member)["entries"][0]["policy"]
        == plugin.config.known_policy
    )
    assert plugin.config.known_policy in plugin.hint({"session_id": "s", "reply_message_id": "m"})
    other_group = module.ChatIdentity("qq", "other", "new-group", "new-stream")
    assert plugin.snapshot("秘密", "new-stream", "other", other_group)["entries"][0]["status"] == "withheld"


@pytest.mark.parametrize("field", ["response", "text"])
async def test_disclosure_model_indices_remain_filtered(json_wrap, field):
    plugin = make()
    pending = [("candidate", plugin.config.guarded_entries[0])]
    plugin._set_context(
        SimpleNamespace(
            llm=SimpleNamespace(
                generate=AsyncMock(
                    return_value={"success": True, field: json_wrap('[0, 0, true, -1, 1, "0", 0.0]')}
                )
            )
        )
    )
    assert await plugin.match_disclosures(pending, "自然转述") == [0]


@pytest.mark.parametrize(
    "response",
    [
        {"success": False, "response": "```json\n[0]\n```"},
        {"success": True, "response": "```json\n[0]"},
        {"success": True, "response": "```json\n[0]\n```\n解释"},
        {"success": True, "response": "说明：\n```json\n[0]\n```"},
        {"success": True, "response": "```json\n[0,]\n```"},
        {"success": True, "response": '```json\n{"index": 0}\n```'},
    ],
)
async def test_invalid_disclosure_model_output_returns_no_matches(response):
    plugin = make()
    plugin._set_context(SimpleNamespace(llm=SimpleNamespace(generate=AsyncMock(return_value=response))))
    assert await plugin.match_disclosures([("candidate", plugin.config.guarded_entries[0])], "设定") == []


async def test_reset_action_erases_progress_and_console_does_not_show_facts():
    plugin = make()
    plugin.clarity.rows[("s", "u", "秘密")] = (1, 0)
    assert "PRIVATE_SECRET" not in str(await plugin.get_config_widget_state())
    assert "VALUE_SECRET" not in str(await plugin.get_config_widget_state())
    await plugin.on_config_widget_action("reset_clarity")
    assert not plugin.clarity.rows
