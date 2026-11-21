"""Tests for the exposure radii and filter-profile config loader."""

from pathlib import Path

import pytest

from fire_exposure.exposure import ExposureConfigError, load_config

GOOD_PROFILE = """
[profiles.default]
viirs_confidence = ["n", "h"]
modis_min_confidence_pct = 30
sp_excluded_types = [1, 3]
apply_static_mask = true
"""


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "profiles.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_packaged_file() -> None:
    config = load_config()
    assert config.radii_m == (1000, 5000, 10000)
    assert set(config.profiles) == {"default"}
    default = config.profiles["default"]
    assert default.name == "default"
    assert default.viirs_confidence == ("n", "h")
    assert default.modis_min_confidence_pct == 30.0
    assert isinstance(default.modis_min_confidence_pct, float)
    assert default.sp_excluded_types == (1, 3)
    assert default.apply_static_mask is True
    assert 2 not in default.sp_excluded_types


def test_profiles_are_read_only() -> None:
    config = load_config()
    with pytest.raises(TypeError):
        config.profiles["x"] = config.profiles["default"]  # type: ignore[index]


def test_extra_top_level_table_loads(tmp_path: Path) -> None:
    text = "radii_m = [1000]\n[heat_mask]\nmin_days = 16\n" + GOOD_PROFILE
    config = load_config(write(tmp_path, text))
    assert config.radii_m == (1000,)


def test_good_minimal_file(tmp_path: Path) -> None:
    config = load_config(write(tmp_path, "radii_m = [1000]\n" + GOOD_PROFILE))
    assert config.profiles["default"].viirs_confidence == ("n", "h")


def test_viirs_stored_lower_case(tmp_path: Path) -> None:
    text = "radii_m = [1000]\n" + GOOD_PROFILE.replace('["n", "h"]', '["N", "H"]')
    config = load_config(write(tmp_path, text))
    assert config.profiles["default"].viirs_confidence == ("n", "h")


def test_empty_sp_excluded_types_allowed(tmp_path: Path) -> None:
    text = "radii_m = [1000]\n" + GOOD_PROFILE.replace("[1, 3]", "[]")
    config = load_config(write(tmp_path, text))
    assert config.profiles["default"].sp_excluded_types == ()


def bad(radii: str = "[1000]", profile: str = GOOD_PROFILE) -> str:
    return f"radii_m = {radii}\n{profile}"


BAD_FILES = {
    "unknown_key": bad(profile=GOOD_PROFILE.replace("viirs_confidence", "viirs_conf")),
    "missing_mask": bad(profile=GOOD_PROFILE.replace("apply_static_mask = true", "")),
    "radii_empty": bad("[]"),
    "radii_zero": bad("[0, 1000]"),
    "radii_descending": bad("[5000, 1000]"),
    "radii_duplicate": bad("[1000, 1000]"),
    "radii_missing": GOOD_PROFILE,
    "radii_bool": bad("[true]"),
    "viirs_bad_value": bad(profile=GOOD_PROFILE.replace('["n", "h"]', '["x"]')),
    "viirs_empty": bad(profile=GOOD_PROFILE.replace('["n", "h"]', "[]")),
    "viirs_duplicate": bad(profile=GOOD_PROFILE.replace('["n", "h"]', '["n", "n"]')),
    "modis_too_high": bad(profile=GOOD_PROFILE.replace("= 30", "= 101")),
    "modis_bool": bad(profile=GOOD_PROFILE.replace("= 30", "= true")),
    "types_out_of_range": bad(profile=GOOD_PROFILE.replace("[1, 3]", "[4]")),
    "types_duplicate": bad(profile=GOOD_PROFILE.replace("[1, 3]", "[1, 1]")),
    "mask_string": bad(profile=GOOD_PROFILE.replace("= true", '= "yes"')),
    "no_default": bad(profile=GOOD_PROFILE.replace("default", "loose")),
    "no_profiles": "radii_m = [1000]\n",
}


@pytest.mark.parametrize("text", list(BAD_FILES.values()), ids=list(BAD_FILES))
def test_bad_file_rejected(tmp_path: Path, text: str) -> None:
    with pytest.raises(ExposureConfigError):
        load_config(write(tmp_path, text))


def test_error_names_profile_and_key(tmp_path: Path) -> None:
    text = bad(profile=GOOD_PROFILE.replace("[1, 3]", "[4]"))
    with pytest.raises(ExposureConfigError, match=r"default.*sp_excluded_types"):
        load_config(write(tmp_path, text))
