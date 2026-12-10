from config.settings import COUNTIES


def test_project_has_six_target_counties():
    assert len(COUNTIES) == 6


def test_county_names_are_unique():
    assert len(COUNTIES) == len(set(COUNTIES))


def test_all_target_counties_are_present():
    expected = {
        "Turkana",
        "Marsabit",
        "Wajir",
        "Mandera",
        "Garissa",
        "Isiolo",
    }
    assert set(COUNTIES) == expected
