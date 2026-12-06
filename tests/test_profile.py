from conftest import module


def make(**config):
    instance = module.Plugin()
    instance.set_plugin_config({"plugin": {"config_version": "0.1.0"}, **config})
    return instance


def test_private_entries_never_leave_snapshot_or_tool():
    plugin = make(
        entries=[
            {"key": "school", "value": "公开学校"},
            {"key": "address", "value": "SECRET", "visibility": "private"},
        ]
    )
    assert "SECRET" not in str(plugin.snapshot())
    assert "SECRET" not in str(plugin.snapshot("address"))


def test_triggered_fields_require_matching_topic():
    plugin = make(
        entries=[{"key": "food", "value": "按时吃饭", "visibility": "triggered", "topics": ["健康"]}],
        trigger_words={"健康": ["低血糖"]},
    )
    assert plugin.snapshot()["entries"] == []
    assert plugin.snapshot("天气")["entries"] == []
    assert plugin.snapshot("低血糖")["entries"][0]["key"] == "food"


def test_push_requires_actual_inbound_hit_and_preserves_boundary():
    plugin = make(
        entries=[{"key": "school", "value": "公开学校", "topics": ["学校"]}],
        trigger_words={"学校": ["学校"]},
        privacy_boundary="不说住址",
        hint_chars=20,
    )
    kwargs = {
        "session_id": "s",
        "items": [{"item_type": "UserMessageItem", "parts": [{"type": "text", "text": "学校"}]}],
    }
    assert plugin.hint(kwargs) == ""
    plugin.recent.add({"message_id": "m", "session_id": "s", "processed_plain_text": "你在哪所学校？"})
    assert "不说住址" in plugin.hint(kwargs)
    assert len(plugin.hint(kwargs)) <= 20


async def test_visible_tool_and_disabled_plugin():
    plugin = make(enabled=False, entries=[{"key": "name", "value": "名字"}])
    assert (await plugin.query_profile())["data"]["entries"] == []
    tool = next(c for c in plugin.get_components() if c["name"] == "query_self_profile")
    assert tool["metadata"]["visibility"] == "visible"


def test_sdk_schema_keeps_first_use_form_small():
    schema = module.Plugin.build_config_schema()
    fields = schema["sections"]["general"]["fields"]
    basic = [name for name, field in fields.items() if not field.get("depends_on")]
    assert len(basic) <= 5
    assert fields["privacy_boundary"]["depends_on"] == "show_advanced"


def test_legacy_trigger_config_roundtrips_before_sdk_default_merge():
    plugin = make(trigger_words={"测试主题": ["测试词"]})
    stored = plugin.get_plugin_config_data()
    assert "trigger_words" not in stored
    assert stored["trigger_rules"] == [{"topic": "测试主题", "words": ["测试词"]}]
    plugin.set_plugin_config(stored)
    assert plugin.config.trigger_words == {"测试主题": ["测试词"]}


def test_matched_profile_fills_budget_before_privacy_boundary():
    plugin = make(
        entries=[{"key": "学校", "value": "公开学校", "topics": ["学校"]}],
        privacy_boundary="边界" * 10,
        hint_chars=22,
    )
    plugin.recent.add({"message_id": "m", "session_id": "s", "processed_plain_text": "学校在哪"})
    text = plugin.hint({"session_id": "s"})
    assert "公开学校" in text and "边界" not in text
    assert len(text) <= 22


def test_snapshot_routine_and_likes_use_chinese_keys():
    plugin = make(routine_note="早起", likes_and_dislikes="喜欢猫")
    assert {row["key"] for row in plugin.snapshot()["entries"]} == {"作息习惯", "喜好雷区"}
