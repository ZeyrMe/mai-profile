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


async def test_ambiguous_group_queries_and_hints_do_not_borrow_clarity():
    plugin = make()
    for actor in ("first", "last"):
        plugin.recent.add(
            {
                "session_id": "room",
                "message_id": actor,
                "processed_plain_text": "你有什么秘密？",
                "message_info": {"user_info": {"user_id": actor}, "group_info": {"group_id": "g"}},
            }
        )
    plugin.clarity.rows[("room", "last", "秘密")] = (1, module.time.monotonic())
    group = {"stream_id": "room", "group_id": "g"}
    for args in (group, {**group, "user_id": "first"}, {"stream_id": "room"}):
        assert "VALUE_SECRET" not in str(await plugin.query_profile("秘密", **args))
        assert "VALUE_SECRET" not in plugin.hint(args)
    assert "VALUE_SECRET" in str(await plugin.query_profile("秘密", user_id="last", **group))
    assert "VALUE_SECRET" in plugin.hint({**group, "reply_message_id": "last"})
    assert "VALUE_SECRET" not in plugin.hint({"stream_id": "other", "reply_message_id": "last"})
    assert "VALUE_SECRET" not in plugin.hint({**group, "reply_message_id": "missing"})
    assert "VALUE_SECRET" not in plugin.hint({**group, "user_id": "first", "reply_message_id": "last"})
    chat = module.ChatIdentity.from_message(group)
    plugin.known[plugin.disclosure_key(chat, plugin.config.guarded_entries[0])] = module.time.time()
    assert "VALUE_SECRET" in str(await plugin.query_profile("秘密", **group))


async def test_guarded_entries_default_to_private_in_config_and_webui():
    plugin = module.Plugin()
    plugin.set_plugin_config(
        {
            "plugin": {"config_version": "0.1.0"},
            "basic_fields": [{"key": "昵称", "value": "麦麦"}],
            "guarded_entries": [
                {"key": "地址", "value": "HIDDEN_VALUE", "teaser": "HIDDEN_HINT"},
                {"key": "爱好", "value": "篮球", "disclosure": "public"},
            ],
        }
    )
    assert plugin.config.guarded_entries[0].disclosure == "private"
    assert plugin.snapshot("爱好")["entries"][0]["value"] == "篮球"
    assert plugin.snapshot("昵称")["entries"][0]["value"] == "麦麦"
    assert "HIDDEN" not in str(await plugin.query_profile("地址"))
    assert "HIDDEN" not in str(await plugin.api_panel_snapshot(topic="地址"))
    fields = module.Plugin.build_config_schema()["sections"]["general"]["fields"]
    assert fields["guarded_entries"]["item_fields"]["disclosure"]["default"] == "private"
    reset = next(widget for widget in plugin.config_widgets if widget.id == "reset_clarity")
    assert "已公开记录" in reset.confirmation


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


async def test_clarity_survives_restart_decays_and_expires_per_user(tmp_path, monkeypatch):
    import logging

    clock = [1_800_000_000.0]
    monkeypatch.setattr(module.time, "time", lambda: clock[0])

    async def loaded():
        plugin = make()
        plugin._set_context(
            SimpleNamespace(
                api=SimpleNamespace(get=AsyncMock(return_value=None)),
                paths=SimpleNamespace(data_dir=tmp_path),
                logger=logging.getLogger(__name__),
            )
        )
        await plugin.on_load()
        return plugin

    plugin = await loaded()
    message = {
        "session_id": "s",
        "message_id": "m",
        "processed_plain_text": "告诉我秘密呀？",
        "message_info": {"user_info": {"user_id": "u"}},
    }
    key = ("s", "u", "秘密")
    await plugin.remember(message)
    first = plugin.clarity.value(key, plugin.config)
    assert first > 0
    stored = plugin.store.path.read_text()
    assert "VALUE_SECRET" not in stored and "告诉我" not in stored
    clock[0] += plugin.config.half_life_minutes * 60
    resumed = await loaded()
    await resumed.remember(message)
    assert resumed.clarity.value(key, resumed.config) == pytest.approx(first / 2, abs=0.0001)
    assert resumed.clarity.value(("s", "other", "秘密"), resumed.config) == 0
    clock[0] += plugin.config.clarity_ttl_minutes * 60
    expired = await loaded()
    assert not expired.clarity.rows and not expired.clarity.seen
    assert not expired.store.data["clarity"]["rows"]
    await expired.remember(message)
    await expired.api_panel_action("reset_clarity")
    assert not (await loaded()).clarity.rows


def test_changed_fact_and_invalid_records_do_not_restore_progress():
    plugin = make()
    key = ("s", "u", "秘密")
    plugin.clarity.advance(key, "m", "low", 1, plugin.config)
    data = plugin.clarity.dump(plugin.config, plugin.profile_entries())
    data["rows"].extend([None, {}, {"key": [[1], "u", "秘密"]}])
    plugin.config.guarded_entries[0].value = "新内容"
    restored = module.Clarity.restore(data, plugin.config, plugin.profile_entries())
    assert not restored.rows and not restored.seen
