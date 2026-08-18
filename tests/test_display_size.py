# -*- coding: utf-8 -*-
"""Unit tests for fold-aware display resolution parsing (issue #17).

Dumps are reconstructed from the screenshots in
https://github.com/codematrixer/hmdriver2/issues/17 (lock / unlock / fold)
and Huawei's DisplayManagerService (SA 4607) sample. No device required.
"""

import re

from hmdriver2.hdc import parse_display_size

# Exact pre-#17 display_size regex from hdc.py (first activeMode: match).
_LEGACY_ACTIVE_MODE_RE = re.compile(r'activeMode:\s*(\d+)x(\d+),\s*refreshrate=\d+')


def parse_legacy_active_mode(data: str):
    match = _LEGACY_ACTIVE_MODE_RE.search(data or '')
    if match:
        return int(match.group(1)), int(match.group(2))
    return (0, 0)


# --- RenderService dumps from issue #17 comments ---

# 1. Non-foldable, locked: single panel POWER_STATUS_SUSPEND
RS_NONFOLD_LOCK = """
-------------------------------[ability]-------------------------------
----------------------------------RenderService---------------------------------
-- ScreenInfo
screen[0]: id=0, powerstatus=POWER_STATUS_SUSPEND, backlight=15677, screenType=EXTERNAL_TYPE, render size: 1216x2688, physical screen resolution: 1216x2688, isvirtual=false, skipFrameInterval_:1
  supportedMode[0]: 1216x2688, refreshrate=120
  supportedMode[1]: 1216x2688, refreshrate=90
  supportedMode[2]: 1216x2688, refreshrate=60
  supportedMode[3]: 1216x2688, refreshrate=30
  activeMode: 1216x2688, refreshrate=60
  capability: name=, phywidth=70, phyheight=154, supportlayers=12, virtualDispCount=0, propCount=0, type=DISP_INTF_HDMI, supportWriteBack=false
"""

# 2. Non-foldable, unlocked
RS_NONFOLD_UNLOCK = """
-------------------------------[ability]-------------------------------
----------------------------------RenderService---------------------------------
-- ScreenInfo
screen[0]: id=0, powerstatus=POWER_STATUS_ON, backlight=15677, screenType=EXTERNAL_TYPE, render size: 1216x2688, physical screen resolution: 1216x2688, isvirtual=false, skipFrameInterval_:1
  supportedMode[0]: 1216x2688, refreshrate=120
  supportedMode[1]: 1216x2688, refreshrate=90
  supportedMode[2]: 1216x2688, refreshrate=60
  supportedMode[3]: 1216x2688, refreshrate=30
  activeMode: 1216x2688, refreshrate=60
  capability: name=, phywidth=70, phyheight=154, supportlayers=12, virtualDispCount=0, propCount=0, type=DISP_INTF_HDMI, supportWriteBack=false
"""

# 3. Foldable unfolded, unlocked: inner ON, cover OFF
RS_FOLD_UNFOLDED = """
-------------------------------[ability]-------------------------------
----------------------------------RenderService---------------------------------
-- ScreenInfo
screen[0]: id=0, powerstatus=POWER_STATUS_ON, backlight=4, screenType=EXTERNAL_TYPE, render size: 2496x2224, physical screen resolution: 2496x2224, isvirtual=false, skipFrameInterval_:1
  supportedMode[0]: 2496x2224, refreshrate=60
  activeMode: 2496x2224, refreshrate=60
  capability: name=express_display, phywidth=158, phyheight=141, supportlayers=10, virtualDispCount=1, propCount=0, type=DISP_INTF_HDMI, supportWriteBack=false
-- ScreenInfo
screen[1]: id=5, powerstatus=POWER_STATUS_OFF, backlight=4, screenType=EXTERNAL_TYPE, render size: 1080x2504, physical screen resolution: 1080x2504, isvirtual=false, skipFrameInterval_:1
  supportedMode[0]: 1080x2504, refreshrate=60
  activeMode: 1080x2504, refreshrate=60
  capability: name=express_display, phywidth=1080, phyheight=2504, supportlayers=10, virtualDispCount=1, propCount=0, type=DISP_INTF_HDMI, supportWriteBack=false
"""

# 4. Foldable folded, unlocked: inner OFF (stale), cover ON
RS_FOLD_FOLDED = """
-------------------------------[ability]-------------------------------
----------------------------------RenderService---------------------------------
-- ScreenInfo
screen[0]: id=0, powerstatus=POWER_STATUS_OFF, backlight=4, screenType=EXTERNAL_TYPE, render size: 2496x2224, physical screen resolution: 2496x2224, isvirtual=false, skipFrameInterval_:1
  supportedMode[0]: 2496x2224, refreshrate=60
  activeMode: 2496x2224, refreshrate=60
  capability: name=express_display, phywidth=158, phyheight=141, supportlayers=10, virtualDispCount=1, propCount=0, type=DISP_INTF_HDMI, supportWriteBack=false
-- ScreenInfo
screen[1]: id=5, powerstatus=POWER_STATUS_ON, backlight=4, screenType=EXTERNAL_TYPE, render size: 1080x2504, physical screen resolution: 1080x2504, isvirtual=false, skipFrameInterval_:1
  supportedMode[0]: 1080x2504, refreshrate=60
  activeMode: 1080x2504, refreshrate=60
  capability: name=express_display, phywidth=1080, phyheight=2504, supportlayers=10, virtualDispCount=1, propCount=0, type=DISP_INTF_HDMI, supportWriteBack=false
"""

# 5. Foldable locked: both panels POWER_STATUS_OFF — no live panel in this dump
RS_FOLD_LOCK = """
-------------------------------[ability]-------------------------------
----------------------------------RenderService---------------------------------
-- ScreenInfo
screen[0]: id=0, powerstatus=POWER_STATUS_OFF, backlight=4, screenType=EXTERNAL_TYPE, render size: 2496x2224, physical screen resolution: 2496x2224, isvirtual=false, skipFrameInterval_:1
  supportedMode[0]: 2496x2224, refreshrate=60
  activeMode: 2496x2224, refreshrate=60
  capability: name=express_display, phywidth=158, phyheight=141, supportlayers=10, virtualDispCount=1, propCount=0, type=DISP_INTF_HDMI, supportWriteBack=false
-- ScreenInfo
screen[1]: id=5, powerstatus=POWER_STATUS_OFF, backlight=4, screenType=EXTERNAL_TYPE, render size: 1080x2504, physical screen resolution: 1080x2504, isvirtual=false, skipFrameInterval_:1
  supportedMode[0]: 1080x2504, refreshrate=60
  activeMode: 1080x2504, refreshrate=60
  capability: name=express_display, phywidth=1080, phyheight=2504, supportlayers=10, virtualDispCount=1, propCount=0, type=DISP_INTF_HDMI, supportWriteBack=false
"""

# --- DisplayManagerService (hidumper -s 4607 -a "-a") from Huawei's reply ---

# Folded cover panel. Huawei boxed Bounds / PhyBounds / AvailableArea.
DMS_FOLD_FOLDED = """
----------------------------------DisplayManagerService----------------------------------
-------------- DMS Multi User Info --------------
---------------- Screen ID: 0 ----------------
FoldStatus:                   FOLDED
TentMode:                     FALSE
[SCREEN SESSION]
Name:                         UNKNOWN
RSScreenId:                   0
activeModes<id, W, H, RS>:    0, 1136, 2690, 120
SourceMode:                   0
ScreenCombination:            0
[SCREEN INFO]
VirtualWidth:                 363
VirtualHeight:                860
VirtualPixelRatio:            3.125
[SCREEN PROPERTY]
Density:                      3.125
PhyWidth:                     71
PhyHeight:                    164
RefreshRate:                  60
DPI<X, Y>:                    406.4, 416.621
Offset<X, Y>:                 0, 0
Bounds<L, T, W, H>:           0, 0, 1136, 2690
PhyBounds<L, T, W, H>:        0, 0, 1136, 2690
AvailableArea<X, Y, W, H>:    0, 0, 1136, 2690
DefaultDeviceRotationOffset   0
"""

# Same 4607 format, two Screen ID blocks (stale inner first). FoldStatus=FOLDED
# must select the cover, not 2496x2224.
DMS_FOLD_FOLDED_MULTI = """
----------------------------------DisplayManagerService----------------------------------
---------------- Screen ID: 0 ----------------
FoldStatus:                   FOLDED
activeModes<id, W, H, RS>:    0, 2496, 2224, 60
Bounds<L,T,W,H>:              0, 0, 2496, 2224,
PhyBounds<L,T,W,H>:           0, 0, 2496, 2224,
---------------- Screen ID: 5 ----------------
FoldStatus:                   FOLDED
activeModes<id, W, H, RS>:    0, 1136, 2690, 120
Bounds<L,T,W,H>:              0, 0, 1136, 2690,
PhyBounds<L,T,W,H>:           0, 0, 1136, 2690,
"""

# Unfolded inner panel (issue #17 screen[0] size, 4607 layout).
DMS_FOLD_UNFOLDED = """
----------------------------------DisplayManagerService----------------------------------
---------------- Screen ID: 0 ----------------
FoldStatus:                   EXPANDED
TentMode:                     FALSE
activeModes<id, W, H, RS>:    0, 2496, 2224, 60
Bounds<L, T, W, H>:           0, 0, 2496, 2224
PhyBounds<L, T, W, H>:        0, 0, 2496, 2224
AvailableArea<X, Y, W, H>:    0, 0, 2496, 2224
"""

# Non-foldable 4607 dump (public hidumper sample, Bounds without spaces).
DMS_NONFOLD = """
----------------------------------DisplayManagerService----------------------------------
-------------- DMS Multi User Info --------------
---------------- Screen ID: 0 ----------------
FoldStatus:                   UNKNOWN
[SCREEN SESSION]
Name:                         UNKNOWN
RSScreenId:                   0
activeModes<id, W, H, RS>:    0, 1260, 2720, 120
[SCREEN PROPERTY]
Bounds<L,T,W,H>:              0, 0, 1260, 2720,
PhyBounds<L,T,W,H>:           0, 0, 1260, 2720,
AvailableArea<X,Y,W,H>        0, 0, 1260, 2720,
"""


def test_legacy_regex_picks_stale_inner_when_folded():
    """The old first-activeMode regex must fail on the folded dump."""
    assert parse_legacy_active_mode(RS_FOLD_FOLDED) == (2496, 2224)
    assert parse_display_size(RS_FOLD_FOLDED) == (1080, 2504)


def test_legacy_regex_misses_4607_dump():
    """4607 uses Bounds / activeModes, so the old regex returns (0, 0)."""
    assert parse_legacy_active_mode(DMS_FOLD_FOLDED) == (0, 0)
    assert parse_display_size(DMS_FOLD_FOLDED) == (1136, 2690)


def test_legacy_regex_picks_stale_inner_on_fold_lock():
    """Locked foldable: both panels OFF; old regex still takes the inner mode."""
    assert parse_legacy_active_mode(RS_FOLD_LOCK) == (2496, 2224)
    assert parse_display_size(RS_FOLD_LOCK) == (0, 0)


def test_rs_nonfold_lock():
    assert parse_display_size(RS_NONFOLD_LOCK) == (1216, 2688)
    assert parse_legacy_active_mode(RS_NONFOLD_LOCK) == (1216, 2688)


def test_rs_nonfold_unlock():
    assert parse_display_size(RS_NONFOLD_UNLOCK) == (1216, 2688)


def test_rs_fold_unfolded_picks_inner_on():
    assert parse_display_size(RS_FOLD_UNFOLDED) == (2496, 2224)


def test_rs_fold_folded_picks_cover_on():
    assert parse_display_size(RS_FOLD_FOLDED) == (1080, 2504)


def test_dms_folded_bounds():
    assert parse_display_size(DMS_FOLD_FOLDED) == (1136, 2690)


def test_dms_folded_multi_screen_skips_stale_inner():
    assert parse_legacy_active_mode(DMS_FOLD_FOLDED_MULTI) == (0, 0)
    assert parse_display_size(DMS_FOLD_FOLDED_MULTI) == (1136, 2690)


def test_dms_unfolded_bounds():
    assert parse_display_size(DMS_FOLD_UNFOLDED) == (2496, 2224)


def test_dms_nonfold_bounds():
    assert parse_display_size(DMS_NONFOLD) == (1260, 2720)


def test_dms_does_not_match_phybounds_only():
    dump = """
---------------- Screen ID: 0 ----------------
FoldStatus: UNKNOWN
PhyBounds<L, T, W, H>: 0, 0, 999, 999
"""
    assert parse_display_size(dump) == (0, 0)


def test_empty_and_garbage():
    assert parse_display_size('') == (0, 0)
    assert parse_display_size('no screen info here') == (0, 0)
    assert parse_legacy_active_mode('') == (0, 0)
