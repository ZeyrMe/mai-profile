import pytest
from test_mai_profile.runtime import StateFile


@pytest.mark.asyncio
async def test_panel_snapshot_probe_and_reset(plugin_class, tmp_path):
    plugin = plugin_class()
    plugin.set_plugin_config(
        {
            "plugin": {"config_version": "0.1.0"},
            "basic_fields": [
                {"key": "城市", "value": "杭州", "disclosure": "public"},
            ],
            "guarded_entries": [
                {"key": "秘密", "value": "猫", "disclosure": "shy", "teaser": "毛茸茸的"},
            ],
        }
    )
    plugin.store = StateFile(tmp_path / "disclosure.json", {"schema_version": 1, "known": {"k1": 1.0}})
    plugin.known = plugin.store.data["known"]
    plugin.clarity.advance(("s1", "u1", "秘密"), "m1", "low", 1.0, plugin.config, now=100.0)

    snap = await plugin.api_panel_snapshot(topic="城市")
    assert snap["success"] is True
    data = snap["data"]
    assert data["known_count"] == 1
    assert len(data["entries"]) >= 2
    assert len(data["clarity"]) == 1
    assert data["probe"]["status"] == "ok"

    reset_res = await plugin.api_panel_action("reset_clarity", {})
    assert reset_res["success"] is True
    assert plugin.known == {}
    assert len(plugin.clarity.rows) == 0

    scoped = await plugin.api_panel_action(
        "set_group_scope", {"platform": "qq", "group_id": "777888", "rule": "exclude"}
    )
    assert scoped["success"] is True
    assert await plugin.target_in_scope("qq", group_id="777888") is False
    snap2 = await plugin.api_panel_snapshot()
    assert snap2["data"]["scope_overrides"]["qq:group:777888"] == "exclude"
