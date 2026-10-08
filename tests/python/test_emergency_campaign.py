from tools.qa.emergency_campaign import build_scenarios


def test_emergency_campaign_is_large_and_diverse():
    scenarios = build_scenarios()
    assert len(scenarios) >= 120
    assert len({item.scenario_id for item in scenarios}) == len(scenarios)
    assert {item.category for item in scenarios} >= {
        "fire", "violence", "medical", "suspicious", "ambiguous", "contradiction", "identity"
    }
    assert len({item.text for item in scenarios}) >= 120
