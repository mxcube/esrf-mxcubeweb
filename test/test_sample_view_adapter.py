from types import SimpleNamespace


def test_shape_positions_event(client):
    """Moving motors send only the screen positions and states of the shapes."""
    from mxcubeweb.core.adapter.sample_view_adapter import SampleViewAdapter

    shapes = [
        SimpleNamespace(id="P1", screen_coord=(10, 20), state="SAVED"),
        SimpleNamespace(
            id="G1",
            screen_coord=(1, 2),
            state="SAVED",
            projection=0.5,
            projection_axis="x",
        ),
    ]
    emitted = []
    adapter = SampleViewAdapter.__new__(SampleViewAdapter)
    adapter._ho = SimpleNamespace(get_shapes=lambda: shapes)
    adapter.app = SimpleNamespace(
        server=SimpleNamespace(emit=lambda *args, **kwargs: emitted.append(args))
    )

    adapter._emit_shape_positions()

    assert emitted == [
        (
            "update_shape_positions",
            {
                "shapes": {
                    "P1": {"screenCoord": (10, 20), "state": "SAVED"},
                    "G1": {
                        "screenCoord": (1, 2),
                        "state": "SAVED",
                        "projection": 0.5,
                        "projectionAxis": "x",
                    },
                }
            },
        )
    ]
