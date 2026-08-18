# -*- coding: utf-8 -*-

from hmdriver2.hdc import HdcWrapper, _MISSION_BLOCK_RE, _parse_current_app
from hmdriver2.proto import CommandResult


# Sample from https://github.com/codematrixer/hmdriver2/issues/52
# photos is BACKGROUND; yang is FOREGROUND. current_app must return yang.
ISSUE_52_DUMP = """User ID #100
  current mission lists:{
    Mission ID #275  mission name #[#com.huawei.hmos.photos:phone_photos:com.huawei.hmos.photos.MainAbility]  lockedState #0  mission affinity #[]
      AbilityRecord ID #6842
        app name [com.huawei.hmos.photos]
        main name [com.huawei.hmos.photos.MainAbility]
        bundle name [com.huawei.hmos.photos]
        ability type [PAGE]
        state #BACKGROUND  start time [864068282]
        app state #BACKGROUND
        ready #1  window attached #0  launcher #0
        callee connections: 
        isKeepAlive: false
    Mission ID #298  mission name #[#com.xiaotuo.yang:entry:EntryAbility]  lockedState #0  mission affinity #[]
      AbilityRecord ID #7051
        app name [com.xiaotuo.yang]
        main name [EntryAbility]
        bundle name [com.xiaotuo.yang]
        ability type [PAGE]
        state #FOREGROUND  start time [892956626]
        app state #FOREGROUND
        ready #1  window attached #0  launcher #0
        callee connections: 
        isKeepAlive: false
 }
"""

PHOTOS = ("com.huawei.hmos.photos", "com.huawei.hmos.photos.MainAbility")
YANG = ("com.xiaotuo.yang", "EntryAbility")


def _hdc_with_dump(output: str) -> HdcWrapper:
    """Build an HdcWrapper that never talks to a device."""
    hdc = HdcWrapper.__new__(HdcWrapper)
    hdc.shell = lambda cmd, error_raise=True: CommandResult(output, "", 0)
    return hdc


def test_mission_regex_matches_one_block_each():
    blocks = _MISSION_BLOCK_RE.findall(ISSUE_52_DUMP)
    assert len(blocks) == 2
    assert "com.huawei.hmos.photos" in blocks[0]
    assert "com.xiaotuo.yang" in blocks[1]
    assert "com.xiaotuo.yang" not in blocks[0]


def test_parse_issue_52_dump_prefers_foreground_yang():
    assert _parse_current_app(ISSUE_52_DUMP) == YANG
    assert _parse_current_app(ISSUE_52_DUMP) != PHOTOS


def test_current_app_issue_52_dump_returns_yang_not_photos():
    hdc = _hdc_with_dump(ISSUE_52_DUMP)
    assert hdc.current_app() == YANG
    assert hdc.current_app() != PHOTOS


def test_parse_empty_dump():
    assert _parse_current_app("") == (None, None)
    assert _parse_current_app("User ID #100\n  current mission lists:{\n }\n") == (None, None)


def test_parse_background_only():
    dump = ISSUE_52_DUMP.replace("state #FOREGROUND", "state #BACKGROUND").replace(
        "app state #FOREGROUND", "app state #BACKGROUND"
    )
    assert _parse_current_app(dump) == (None, None)
