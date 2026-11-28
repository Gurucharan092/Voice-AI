"""Boundary tests for every NEWS2 parameter band and aggregation rule."""

import pytest
from app.schema import Vitals
from app.scoring.news2 import (
    compute_news2,
    score_consciousness,
    score_hr,
    score_on_oxygen,
    score_resp_rate,
    score_sbp,
    score_spo2,
    score_temperature,
)


@pytest.mark.parametrize(
    "rr,expected",
    [(8, 3), (9, 1), (11, 1), (12, 0), (20, 0), (21, 2), (24, 2), (25, 3)],
)
def test_resp_rate_edges(rr, expected):
    assert score_resp_rate(rr).score == expected


@pytest.mark.parametrize(
    "spo2,expected",
    [(91, 3), (92, 2), (93, 2), (94, 1), (95, 1), (96, 0)],
)
def test_spo2_edges(spo2, expected):
    assert score_spo2(spo2).score == expected


def test_on_oxygen():
    assert score_on_oxygen(True).score == 2
    assert score_on_oxygen(False).score == 0
    assert score_on_oxygen(None).score is None


@pytest.mark.parametrize(
    "sbp,expected",
    [(90, 3), (91, 2), (100, 2), (101, 1), (110, 1), (111, 0), (219, 0), (220, 3)],
)
def test_sbp_edges(sbp, expected):
    assert score_sbp(sbp).score == expected


@pytest.mark.parametrize(
    "hr,expected",
    [(40, 3), (41, 1), (50, 1), (51, 0), (90, 0), (91, 1), (110, 1), (111, 2), (130, 2), (131, 3)],
)
def test_hr_edges(hr, expected):
    assert score_hr(hr).score == expected


@pytest.mark.parametrize("avpu,expected", [("A", 0), ("C", 3), ("V", 3), ("P", 3), ("U", 3)])
def test_consciousness_edges(avpu, expected):
    assert score_consciousness(avpu).score == expected


@pytest.mark.parametrize(
    "temp,expected",
    [(35.0, 3), (35.1, 1), (36.0, 1), (36.1, 0), (38.0, 0), (38.1, 1), (39.0, 1), (39.1, 2)],
)
def test_temperature_edges(temp, expected):
    assert score_temperature(temp).score == expected


def test_partial_news2_and_risk_bands():
    # Blueprint sample: SBP 90 (3), HR 118 (2), SpO2 94 (1) -> total 6, medium, partial
    res = compute_news2(Vitals(sbp=90, hr=118, spo2=94))
    assert res.total_score == 6
    assert res.risk_band == "medium"
    assert res.is_partial is True
    assert set(res.missing_parameters) == {"Resp. rate", "On oxygen", "Consciousness", "Temperature"}

    # Any single parameter scoring 3 with total <= 4 -> low-medium
    single_three = compute_news2(Vitals(sbp=90, hr=75, spo2=98, rr=16, on_oxygen=False, avpu="A", temp_c=37.0))
    assert single_three.total_score == 3
    assert single_three.any_single_three is True
    assert single_three.risk_band == "low-medium"
    assert single_three.is_partial is False

    # High risk >= 7
    high = compute_news2(Vitals(sbp=85, hr=135, spo2=90))
    assert high.total_score == 9
    assert high.risk_band == "high"

