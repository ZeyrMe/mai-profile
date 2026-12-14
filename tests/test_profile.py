import pytest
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


async def test_freeform_selects_matching_fragments_for_tools_and_inbound_hints():
    plugin = make(
        mode="freeform",
        freeform_text="我来自杭州。毕业于浙江大学！夜里十二点睡觉；喜欢冰美式。年龄 21 岁。星座是天秤座。",
        trigger_rules=[{"topic": "星座", "words": ["占星"]}],
    )
    for question, expected in (
        ("你是哪儿人？", "我来自杭州"),
        ("你在哪上学？", "毕业于浙江大学"),
        ("routine", "夜里十二点睡觉"),
        ("你今年多大了？", "年龄 21 岁"),
        ("请问你喜欢喝什么？", "喜欢冰美式"),
        ("你的占星资料呢？", "星座是天秤座"),
    ):
        data = (await plugin.query_profile(question, stream_id="s", user_id="u"))["data"]
        assert [row["value"] for row in data["entries"]] == [expected]
        plugin.recent.add({"message_id": "m", "session_id": "s", "processed_plain_text": question})
        assert expected in plugin.hint({"session_id": "s"})
    plugin.recent.add({"message_id": "m", "session_id": "s", "processed_plain_text": "今天下雨吗？"})
    assert not plugin.hint({"session_id": "s"})
    assert plugin.snapshot("今天下雨吗？")["status"] == "unset"
    assert "浙江大学" in str(plugin.snapshot("人设"))


def test_long_freeform_hit_still_fits_the_hint_budget():
    plugin = make(mode="freeform", freeform_text="爱好是" + "旅行" * 80, hint_chars=16)
    plugin.recent.add({"message_id": "m", "session_id": "s", "processed_plain_text": "你的爱好是什么？"})
    text = plugin.hint({"session_id": "s"})
    assert "旅行" in text and len(text) <= 16


def test_freeform_matches_unconfigured_subjects_without_matching_question_particles():
    plugin = make(mode="freeform", freeform_text="我家养了一只猫。篮球打得不错。平时骑车上班。")
    assert plugin.snapshot("猫")["entries"][0]["value"] == "我家养了一只猫"
    assert plugin.snapshot("请问你打篮球吗？")["entries"][0]["value"] == "篮球打得不错"
    assert plugin.snapshot("你平时看电影吗？")["status"] == "unset"
    assert plugin.snapshot("我")["status"] == "unset"


def test_freeform_pet_questions_allow_classifiers_but_do_not_mix_species():
    plugin = make(mode="freeform", freeform_text="我家养了一只猫。邻居养了两条狗。喜欢喝茶。")
    assert plugin.freeform_matches("你养猫吗？") == ["我家养了一只猫"]
    assert plugin.freeform_matches("你养狗吗？") == ["邻居养了两条狗"]
    assert plugin.freeform_matches("你养了什么宠物？") == ["我家养了一只猫", "邻居养了两条狗"]
    assert not plugin.freeform_matches("你养兔子吗？")


def test_freeform_uses_remaining_hint_budget_around_a_specific_hit():
    plugin = make(
        mode="freeform",
        likes_and_dislikes="喜欢茶",
        freeform_text="喜欢" + "茶" * 120 + "。" + "每天" * 40 + "喜欢爬山和跑步。",
        hint_chars=24,
    )
    plugin.recent.add({"session_id": "room", "message_id": "msg", "processed_plain_text": "你喜欢爬山吗？"})
    hint = plugin.hint({"session_id": "room"})
    assert "喜欢茶" in hint and "爬山" in hint and len(hint) <= 24
    assert "爬山" in plugin.freeform_matches("你喜欢什么运动？")[0]


@pytest.mark.parametrize(
    ("question", "prefix", "fact"),
    [
        ("你养猫吗？", "甲" * 160, "我家养了一只猫"),
        ("你多大了？", "甲" * 160, "今年22岁"),
        ("你养狗吗？", "养了三只猫" * 40, "还养了两条狗"),
        ("你几岁了？", "ß" * 120, "今年 23 岁"),
    ],
)
def test_freeform_hint_centers_the_original_match_after_normalization(question, prefix, fact):
    text = prefix + fact + "乙" * 120
    plugin = make(mode="freeform", freeform_text=text, hint_chars=40)
    plugin.recent.add({"message_id": "m", "session_id": "s", "processed_plain_text": question})
    assert plugin.freeform_matches(question) == [text]
    hint = plugin.hint({"session_id": "s"})
    assert fact in hint and hint in text and len(hint) <= 40


@pytest.mark.parametrize(
    "question",
    [
        "你喜欢什么运动？",
        "你喜欢游泳吗？",
        "你喜欢什么宠物？",
        "你喜欢什么电影？",
        "你喜欢滑冰吗？",
        "你喜欢猫吗？",
        "猫你喜欢吗？",
        "你喜不喜欢猫？",
        "电影你喜欢吗？",
        "你最喜欢的电影是什么？",
    ],
)
def test_specific_interest_does_not_fall_back_to_unrelated_hobbies(question):
    plugin = make(mode="freeform", freeform_text="爱好是喝茶。最喜欢日本料理。")
    plugin.recent.add({"message_id": "m", "session_id": "s", "processed_plain_text": question})
    assert plugin.snapshot(question)["status"] == "unset"
    assert not plugin.hint({"session_id": "s"})
    assert plugin.freeform_matches("你有什么兴趣？") == ["爱好是喝茶", "最喜欢日本料理"]


def test_freeform_matches_specific_subjects_without_a_category_dictionary():
    plugin = make(mode="freeform", freeform_text="爱好是喝茶。最喜欢日本料理。冬天去滑冰。")
    assert plugin.freeform_matches("你喜欢滑冰吗？") == ["冬天去滑冰"]
    assert plugin.freeform_matches("你平时都有哪些兴趣爱好？") == ["爱好是喝茶", "最喜欢日本料理"]


@pytest.mark.parametrize("question", ["你喜欢猫吗？", "猫你喜欢吗？", "你喜不喜欢猫？", "你最喜欢的是猫吗？"])
async def test_freeform_picks_a_one_character_subject_before_other_hobbies(question):
    plugin = make(mode="freeform", freeform_text="爱好是散步。最喜欢日本料理。家里有一只猫。")
    assert plugin.freeform_matches(question) == ["家里有一只猫"]
    assert (await plugin.query_profile(question))["data"]["entries"][0]["value"] == "家里有一只猫"


def test_freeform_fronted_subject_matches_even_without_the_word_like():
    plugin = make(mode="freeform", freeform_text="爱好是散步。每周看电影。最喜欢喝茶。")
    assert plugin.freeform_matches("电影你喜欢吗？") == ["每周看电影"]
    assert plugin.freeform_matches("你有什么爱好？") == ["爱好是散步"]
