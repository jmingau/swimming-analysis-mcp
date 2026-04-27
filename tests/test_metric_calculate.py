import os
import sys

import pytest

TEST_SRC_ROOT = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "src")
)
if TEST_SRC_ROOT not in sys.path:
    sys.path.insert(0, TEST_SRC_ROOT)

from swim_mcp.utils.metric_calculate import get_trend_with_confidence


def test_get_trend_with_confidence_pace_trend():
    # 配速趋势（越小越好）
    paces = [150, 148, 145, 147, 143, 140]
    result = get_trend_with_confidence(paces, metric_name="pace")
    assert result['trend'].startswith("improving")
    assert result['data_points'] == 6


def test_get_trend_with_confidence_stroke_distance_trend():
    # 划距趋势（越大越好）
    stroke_dists = [180, 182, 185, 184, 190, 192]
    result = get_trend_with_confidence(stroke_dists, metric_name="stroke_distance") 
    assert result['trend'].startswith("improving")
    assert result['data_points'] == 6


def test_get_trend_with_confidence_swolf_trend():
    # SWOLF 趋势（越小越好）
    swolf_vals = [53, 54]
    result = get_trend_with_confidence(swolf_vals, metric_name="swolf")
    assert result['trend'] == "stable"
    assert result['data_points'] == 2
