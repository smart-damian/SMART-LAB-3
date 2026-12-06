import json

import pytest

from scan_tf import load_alert_settings


def test_alert_settings_default_both_enabled(tmp_path):
    path = tmp_path / "alerts.json"
    path.write_text("{}", encoding="utf-8")

    assert load_alert_settings(path) == {
        "alert1_enabled": True,
        "alert2_enabled": True,
    }


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ({"alert1_enabled": False}, {"alert1_enabled": False, "alert2_enabled": True}),
        ({"alert2_enabled": False}, {"alert1_enabled": True, "alert2_enabled": False}),
        (
            {"alert1_enabled": False, "alert2_enabled": False},
            {"alert1_enabled": False, "alert2_enabled": False},
        ),
    ],
)
def test_alerts_can_be_toggled_independently(tmp_path, values, expected):
    path = tmp_path / "alerts.json"
    path.write_text(json.dumps(values), encoding="utf-8")

    assert load_alert_settings(path) == expected


def test_alert_settings_reject_non_boolean_values(tmp_path):
    path = tmp_path / "alerts.json"
    path.write_text('{"alert1_enabled": "false"}', encoding="utf-8")

    with pytest.raises(ValueError, match="must be true or false"):
        load_alert_settings(path)


def test_alert_settings_reject_unknown_keys(tmp_path):
    path = tmp_path / "alerts.json"
    path.write_text('{"alert3_enabled": false}', encoding="utf-8")

    with pytest.raises(ValueError, match="unknown alert config key"):
        load_alert_settings(path)
