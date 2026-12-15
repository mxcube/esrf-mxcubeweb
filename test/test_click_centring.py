"""Number of clicks of the manual centring."""

from types import SimpleNamespace

from mxcubeweb.core.adapter import sample_view_adapter


def _beamline(optical_centring, clicks=3):
    return SimpleNamespace(
        beamline=SimpleNamespace(
            optical_centring=optical_centring,
            config=SimpleNamespace(click_centring_num_clicks=clicks),
        )
    )


def test_clicks_from_optical_centring(monkeypatch):
    centring = SimpleNamespace(manual=SimpleNamespace(n_points=5))
    monkeypatch.setattr(sample_view_adapter, "HWR", _beamline(centring, clicks=3))
    assert sample_view_adapter.click_centring_num_clicks() == 5


def test_clicks_from_beamline_config(monkeypatch):
    monkeypatch.setattr(sample_view_adapter, "HWR", _beamline(None, clicks=4))
    assert sample_view_adapter.click_centring_num_clicks() == 4
