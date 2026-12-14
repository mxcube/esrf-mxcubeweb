import copy
import json
import os
import time

import pytest
from mxcubecore import HardwareRepository as HWR
from mxcubecore.HardwareObjects.ESRF.ESRFMultiCollect import ESRFMultiCollect
from mxcubecore.model import queue_model_objects as qmo
from mxcubecore.model.data_publisher import collection_key, mesh_lines, mesh_position
from mxcubecore.queue_entry import test_center_and_collect as tcc
from mxcubecore.queue_entry.base_queue_entry import (
    QUEUE_ENTRY_STATUS,
)
from mxcubecore.queuelib import QUEUE_FORMAT_VERSION, WARNING

from mxcubeweb.app import MXCUBEApplication as mxcube

from .input_parameters import (
    default_char_acq_params,
    default_dc_params,
    default_mesh_params,
    default_xrf_parameters,
    test_edit_task,
)


def test_queue_get(client):
    """Test if we can get the queue."""
    resp = client.get("/mxcube/api/v0.1/queue/")
    assert resp.status_code == 200


def test_queue_get_reports_format_version(client):
    """Test the root queue response always carries format_version."""
    resp = client.get("/mxcube/api/v0.1/queue/")
    assert json.loads(resp.data)["format_version"] == QUEUE_FORMAT_VERSION


def test_add_and_get_sample(client):
    """Test if we can add a sample. The sample is added by a fixture."""
    resp = client.get("/mxcube/api/v0.1/queue/")
    assert resp.status_code == 200
    assert json.loads(resp.data).get("1:05")


def test_add_and_get_task(client):
    """Test if we can add a task to the sample."""
    resp = client.get("/mxcube/api/v0.1/queue/")
    assert resp.status_code == 200
    assert len(json.loads(resp.data).get("1:05")["tasks"]) == 1


def test_warning_entry_status_reported_as_warning_not_uncollected(client):
    """QUEUE_ENTRY_STATUS.WARNING (e.g. a Characterisation that ran to
    completion but produced no diffraction plan) must surface as WARNING
    """
    resp = client.get("/mxcube/api/v0.1/queue/")
    node_id = json.loads(resp.data)["1:05"]["tasks"][0]["queueID"]

    _model, entry = mxcube.queue.get_entry(node_id)
    entry.status = QUEUE_ENTRY_STATUS.WARNING

    _enabled, state = mxcube.queue.get_node_state(node_id)
    assert state == WARNING

    resp = client.get("/mxcube/api/v0.1/queue/")
    task = json.loads(resp.data)["1:05"]["tasks"][0]
    assert task["state"] == WARNING


def test_node_to_dict_returns_the_node_itself(client):
    """node_to_dict(node) is the unambiguous replacement for the old
    queue_to_dict([node]) trick (JSON_FORMAT.md known issue #2) - it must
    return a single dict representing that node, not the whole queue and
    not a list of its children."""
    resp = client.get("/mxcube/api/v0.1/queue/")
    task_queue_id = json.loads(resp.data)["1:05"]["tasks"][0]["queueID"]

    model, _entry = mxcube.queue.get_entry(task_queue_id)
    node_dict = mxcube.queue.node_to_dict(model)

    assert node_dict["queueID"] == task_queue_id
    assert node_dict["type"] == "DataCollection"
    assert "sample_order" not in node_dict


def test_add_and_edit_task(client):
    """Test if we can add edit a task i the sample in the queue."""
    resp = client.get("/mxcube/api/v0.1/queue/")
    queue_id = json.loads(resp.data).get("1:05")["queueID"]
    task_queue_id = json.loads(resp.data).get("1:05")["tasks"][0]["queueID"]

    assert resp.status_code == 200
    assert len(json.loads(resp.data).get("1:05")["tasks"]) == 1

    task_to_update = copy.deepcopy(test_edit_task)
    parameter_to_update = "num_images"
    parameter_update_value = 10
    task_to_update["parameters"][parameter_to_update] = parameter_update_value
    resp = client.post(
        ("/mxcube/api/v0.1/queue/{}/{}").format(queue_id, task_queue_id),
        data=json.dumps(task_to_update),
        content_type="application/json",
    )
    assert resp.status_code == 200
    assert (
        json.loads(resp.data).get("parameters")[parameter_to_update]
        == parameter_update_value
    )


def test_gphl_wf_node_serializes_with_wfpath(client):
    """A GphlWorkflow node's serialized parameters must include
    wfpath="Gphl"

    Uses a minimal TaskNode stand-in rather than a real qmo.GphlWorkflow()
    - the latter's __init__ requires HWR.beamline.gphl_workflow.config.
    """

    class FakeGphlNode(qmo.TaskNode):
        def __init__(self):
            super().__init__()
            self.path_template = qmo.PathTemplate()
            self.path_template.precision = "3"
            self.path_template.directory = os.path.join(
                HWR.beamline.session.get_base_image_directory(), "gphl"
            )
            self.strategy_name = "MX3sw"
            self.shape = -1
            # QueueModel.node_index walks every sample child expecting
            # TaskGroup-shaped nodes to have this attribute.
            self.interleave_num_images = 0

    sample_model = HWR.beamline.queue_model.get_sample_by_loc_str("1:05")
    node = FakeGphlNode()
    HWR.beamline.queue_model.add_child(sample_model, node)

    # No real QueueEntry gets auto-created for this stand-in node (that
    # only happens for types registered in MODEL_QUEUE_ENTRY_MAPPINGS) -
    # stub out state lookup, irrelevant to what this test checks.
    serializer = mxcube.queue._qs
    serializer.get_node_state = lambda node_id: (True, 0)
    result = serializer._handle_gphl_node(sample_model, node)

    assert result.type == "GphlWorkflow"
    assert result.parameters.wfpath == "Gphl"


def _new_dc_task(sample_id, subdir):
    return {
        "type": "DataCollection",
        "checked": True,
        "sampleID": sample_id,
        "parameters": {
            "num_images": 3,
            "osc_start": 0,
            "osc_range": 0.1,
            "exp_time": 0.05,
            "energy": 12.7,
            "resolution": 2.0,
            "shape": -1,
            "prefix": "local-user",
            "path": "",
            "subdir": subdir,
        },
    }


def test_add_task_by_loc_str(client):
    """Test add_task appends a single task to a sample addressed by loc_str."""
    resp = client.get("/mxcube/api/v0.1/queue/")
    tasks_before = json.loads(resp.data)["1:05"]["tasks"]
    assert len(tasks_before) == 1

    task_id = mxcube.queue.add_task("1:05", _new_dc_task("1:05", "Sample-1-05/"))
    assert isinstance(task_id, int)

    resp = client.get("/mxcube/api/v0.1/queue/")
    tasks_after = json.loads(resp.data)["1:05"]["tasks"]
    assert len(tasks_after) == 2
    assert tasks_after[-1]["queueID"] == task_id


def test_add_task_by_queue_id(client):
    """Test add_task appends a single task to a sample addressed by queueID."""
    resp = client.get("/mxcube/api/v0.1/queue/")
    sample = json.loads(resp.data)["1:01"]
    assert sample["tasks"] == []

    task_id = mxcube.queue.add_task(
        sample["queueID"], _new_dc_task("1:01", "Sample-1-01/")
    )
    assert isinstance(task_id, int)

    resp = client.get("/mxcube/api/v0.1/queue/")
    tasks_after = json.loads(resp.data)["1:01"]["tasks"]
    assert len(tasks_after) == 1
    assert tasks_after[0]["queueID"] == task_id


def test_new_tasks_get_distinct_run_numbers(client):
    """Two DataCollections added to the same sample with the same subdir
    must get distinct, incrementing run numbers
    """
    mxcube.queue.add_task("1:01", _new_dc_task("1:01", "Sample-1-01/"))
    mxcube.queue.add_task("1:01", _new_dc_task("1:01", "Sample-1-01/"))

    resp = client.get("/mxcube/api/v0.1/queue/")
    tasks = json.loads(resp.data)["1:01"]["tasks"]
    assert len(tasks) == 2

    run_numbers = [t["parameters"]["run_number"] for t in tasks]
    assert run_numbers[0] != run_numbers[1], (
        f"expected distinct run numbers, got {run_numbers}"
    )


def test_add_task_unknown_loc_str_raises(client):
    """Test add_task raises for a sample that isn't in the queue."""
    try:
        mxcube.queue.add_task("9:99", _new_dc_task("9:99", "Sample-9-99/"))
    except RuntimeError:
        pass
    else:
        raise AssertionError("Expected RuntimeError for unknown sample loc_str")


def test_queue_start(client):
    """Test if we can start the queue.

    The queue requires a sample and a task to start which are added by fixtures.
    It also requires a 3d point to be saved before it move from paused state to running.
    Unpause is called to mimick that.
    """
    resp = client.get("/mxcube/api/v0.1/queue/")
    assert resp.status_code == 200
    assert len(json.loads(resp.data).get("1:05")["tasks"]) == 1

    resp = client.put(
        "/mxcube/api/v0.1/queue/start",
        data=json.dumps({"sid": "1:05"}),
        content_type="application/json",
    )
    assert resp.status_code == 200

    resp = client.put("/mxcube/api/v0.1/queue/unpause")
    assert resp.status_code == 200

    time.sleep(1)

    resp = client.get("/mxcube/api/v0.1/queue/queue_state")
    assert resp.status_code == 200
    assert json.loads(resp.data).get("queueStatus") == "QueueRunning"


def test_queue_stop(client):
    """Test if we can stop the queue. The queue is started and then stopped."""
    resp = client.put(
        "/mxcube/api/v0.1/queue/start",
        data=json.dumps({"sid": "1:05"}),
        content_type="application/json",
    )
    assert resp.status_code == 200

    resp = client.put("/mxcube/api/v0.1/queue/unpause")
    assert resp.status_code == 200

    resp = client.get("/mxcube/api/v0.1/queue/queue_state")
    assert resp.status_code == 200
    assert json.loads(resp.data).get("queueStatus") == "QueueRunning"

    resp = client.put("/mxcube/api/v0.1/queue/stop")
    assert resp.status_code == 200

    time.sleep(2)
    resp = client.get("/mxcube/api/v0.1/queue/queue_state")
    assert resp.status_code == 200
    assert json.loads(resp.data).get("queueStatus") == "QueueStopped"


def test_queue_abort(client):
    """Test if we can abort the queue. The queue is started and then aborted."""
    resp = client.put(
        "/mxcube/api/v0.1/queue/start",
        data=json.dumps({"sid": "1:05"}),
        content_type="application/json",
    )
    assert resp.status_code == 200

    resp = client.put("/mxcube/api/v0.1/queue/unpause")
    assert resp.status_code == 200

    resp = client.get("/mxcube/api/v0.1/queue/queue_state")
    assert resp.status_code == 200
    assert json.loads(resp.data).get("queueStatus") == "QueueRunning"

    resp = client.put("/mxcube/api/v0.1/queue/abort")
    assert resp.status_code == 200

    resp = client.get("/mxcube/api/v0.1/queue/queue_state")
    assert resp.status_code == 200
    assert json.loads(resp.data).get("queueStatus") == "QueueStopped"


def test_queue_clear(client):
    """Test if we can clear the queue.

    A sample and a task are added by fixtures and then cleared. The
    response still carries "format_version" (see JSON_FORMAT.md) even
    though there are no samples left - only sample_order is omitted.
    """
    resp = client.put("/mxcube/api/v0.1/queue/clear")
    assert resp.status_code == 200

    resp = client.get("/mxcube/api/v0.1/queue/")
    assert json.loads(resp.data) == {"format_version": QUEUE_FORMAT_VERSION}


def test_queue_get_state(client):
    """Test if we can get the queue state."""
    resp = client.get("/mxcube/api/v0.1/queue/queue_state")
    assert resp.status_code == 200


def test_queue_delete_item(client):
    """Test if we can delete a task from sample in the queue."""
    resp = client.get("/mxcube/api/v0.1/queue/")
    assert resp.status_code == 200
    assert len(json.loads(resp.data).get("1:05")["tasks"]) == 1

    task_to_delete = ["1:05", 0]
    resp = client.post(
        "/mxcube/api/v0.1/queue/delete",
        data=json.dumps([task_to_delete]),
        content_type="application/json",
    )
    assert resp.status_code == 200

    resp = client.get("/mxcube/api/v0.1/queue/")
    assert resp.status_code == 200
    assert len(json.loads(resp.data).get("1:05")["tasks"]) == 0


def test_queue_enable_item(client):
    """Test if we can disable a task in the sample in queue."""
    resp = client.get("/mxcube/api/v0.1/queue/")
    queue_id = json.loads(resp.data).get("1:05")["queueID"]

    test_disable = {"qidList": [queue_id], "enabled": False}

    resp = client.post(
        "/mxcube/api/v0.1/queue/set_enabled",
        data=json.dumps(test_disable),
        content_type="application/json",
    )
    assert resp.status_code == 200

    resp = client.get("/mxcube/api/v0.1/queue/")
    assert resp.status_code == 200
    assert json.loads(resp.data).get("1:05")["checked"] == False


def test_disabled_sample_not_in_sample_order(client):
    """A disabled (dequeued) sample stays in the queue, to keep its history,
    but is not part of sample_order, which the UI uses as the samples to
    collect."""
    resp = client.get("/mxcube/api/v0.1/queue/")
    queue_id = json.loads(resp.data).get("1:05")["queueID"]

    for enabled in (False, True):
        resp = client.post(
            "/mxcube/api/v0.1/queue/set_enabled",
            data=json.dumps({"qidList": [queue_id], "enabled": enabled}),
            content_type="application/json",
        )
        assert resp.status_code == 200

        queue = json.loads(client.get("/mxcube/api/v0.1/queue/").data)
        assert queue["1:05"]["checked"] == enabled
        assert ("1:05" in queue["sample_order"]) == enabled

        resp = client.get("/mxcube/api/v0.1/queue/queue_state")
        assert ("1:05" in json.loads(resp.data)["queue"]) == enabled


def assert_and_remove_keys_with_random_value(parameters):
    assert "osc_start" in parameters["acq_parameters"]
    assert "energy" in parameters["acq_parameters"]
    assert "resolution" in parameters["acq_parameters"]
    assert "kappa" in parameters["acq_parameters"]
    assert "kappa_phi" in parameters["acq_parameters"]

    parameters["acq_parameters"].pop("osc_start")
    parameters["acq_parameters"].pop("energy")
    parameters["acq_parameters"].pop("resolution")
    parameters["acq_parameters"].pop("kappa")
    parameters["acq_parameters"].pop("kappa_phi")


def test_get_default_dc_params(client):
    """Test if we get the right default data collection params."""
    resp = client.get("/mxcube/api/v0.1/queue/available_tasks")
    actual = json.loads(resp.data)["datacollection"]

    # some values are taken from current value/position which is random,
    # so ignore those. But make sure they keys exist
    assert_and_remove_keys_with_random_value(actual)

    assert resp.status_code == 200
    assert actual == default_dc_params


def test_get_default_char_acq_params(client):
    """Test if we get the right default characterisation acq params."""
    resp = client.get("/mxcube/api/v0.1/queue/available_tasks")
    actual = json.loads(resp.data)["characterisation"]

    # some values are taken from current value/position which is random,
    # so ignore those. But make sure they keys exist
    assert_and_remove_keys_with_random_value(actual)

    assert resp.status_code == 200
    assert actual == default_char_acq_params


def test_get_task_schema_is_keyed_by_parameter_group(client):
    """get_task_schema returns one schema per parameter group of the
    data_model, keyed by the group name (the UI reads e.g.
    schema.user_collection_parameters)
    """
    from mxcubecore.queue_entry.test_collection import TestCollectionTaskParameters

    schema = mxcube.queue.get_task_schema(TestCollectionTaskParameters)

    assert list(schema) == [
        "path_parameters",
        "common_parameters",
        "collection_parameters",
        "user_collection_parameters",
        "legacy_parameters",
    ]
    assert "prefix" in schema["path_parameters"]["properties"]
    assert "exp_time" in schema["user_collection_parameters"]["properties"]


def test_get_default_xrf_parameters(client):
    """Test if we get the right default xrf params."""
    resp = client.get("/mxcube/api/v0.1/queue/available_tasks")
    actual = json.loads(resp.data)["xrf_spectrum"]

    # some values are taken from current value/position which is random,
    # so ignore those. But make sure they keys exist
    assert_and_remove_keys_with_random_value(actual)

    assert resp.status_code == 200
    assert actual == default_xrf_parameters


def test_get_default_mesh_params(client):
    """Test if we get the right default mesh params."""
    resp = client.get("/mxcube/api/v0.1/queue/available_tasks")
    actual = json.loads(resp.data)["mesh"]

    # some values are taken from current value/position which is random,
    # so ignore those. But make sure they keys exist
    assert_and_remove_keys_with_random_value(actual)

    assert resp.status_code == 200
    assert actual == default_mesh_params


def test_set_automount(client):
    """Test if we can set automount for samples."""
    resp = client.post(
        "/mxcube/api/v0.1/queue/automount",
        data=json.dumps({"automount": True}),
        content_type="application/json",
    )
    assert resp.status_code == 200
    assert json.loads(resp.data).get("automount") == True


def test_set_num_snapshots(client):
    """Test if we can set num of snapshots for acq."""
    resp = client.put(
        "/mxcube/api/v0.1/queue/num_snapshots",
        data=json.dumps({"numSnapshots": 2}),
        content_type="application/json",
    )
    assert resp.status_code == 200
    assert json.loads(resp.data).get("numSnapshots") == 2


def test_set_group_folder(client):
    """Test if we can set group folder."""
    resp = client.post(
        "/mxcube/api/v0.1/queue/group_folder",
        data=json.dumps({"path": "tmp/"}),
        content_type="application/json",
    )
    assert resp.status_code == 200
    assert json.loads(resp.data).get("path") == "tmp/"


def test_set_autoadd(client):
    resp = client.post(
        "/mxcube/api/v0.1/queue/auto_add_diffplan",
        data=json.dumps({"autoadddiffplan": True}),
        content_type="application/json",
    )
    assert resp.status_code == 200
    assert json.loads(resp.data).get("autoadddiffplan") == True


def _task_collection_key(client):
    params = json.loads(client.get("/mxcube/api/v0.1/queue/").data)["1:05"]["tasks"][0][
        "parameters"
    ]
    return f"{params['path'].rstrip('/')}/{params['prefix']}_{params['run_number']}"


def test_queue_delete_removes_published_data(client, monkeypatch):
    """Deleting a task removes the data publisher sources of its collection."""
    removed = []
    monkeypatch.setattr(
        HWR.beamline.data_publisher, "remove_collection", removed.append
    )
    key = _task_collection_key(client)

    client.post(
        "/mxcube/api/v0.1/queue/delete",
        data=json.dumps([["1:05", 0]]),
        content_type="application/json",
    )
    assert removed == [key]


def test_queue_clear_removes_published_data(client, monkeypatch):
    """Clearing the queue removes the data publisher sources of its collections."""
    removed = []
    monkeypatch.setattr(
        HWR.beamline.data_publisher, "remove_collection", removed.append
    )
    key = _task_collection_key(client)

    client.put("/mxcube/api/v0.1/queue/clear")
    assert key in removed


def _add_test_mesh_task(client, grid_size=(3, 2)):
    """Draw a grid and add a TestMeshCollection to it, returns (grid, task id)."""
    tasks = json.loads(client.get("/mxcube/api/v0.1/queue/available_tasks").data)
    grid = HWR.beamline.sample_view.add_shape_from_mpos(
        [HWR.beamline.diffractometer.get_positions()], (0, 0), "G"
    )
    grid.num_cols, grid.num_rows = grid_size

    task = _new_dc_task("1:05", "Sample-1-05/")
    task["type"] = "test_mesh_collection"
    task["parameters"] = {
        **tasks["test_mesh_collection"]["acq_parameters"],
        **task["parameters"],
        "shape": grid.id,
        "exp_time": 0.001,
        "type": "test_mesh_collection",
        "label": "TestMeshCollection",
        "experiment_name": None,
        "beam_size": "",
    }
    return grid, mxcube.queue.add_task("1:05", task)


def _queued_task(client, task_id):
    queue = json.loads(client.get("/mxcube/api/v0.1/queue/").data)
    return next(t for t in queue["1:05"]["tasks"] if t["queueID"] == task_id)


def _record_published(monkeypatch):
    """Record the data publisher calls as (method, args), returns the list."""
    published = []
    dp = HWR.beamline.data_publisher
    for method in ("register", "start", "pub", "stop"):
        monkeypatch.setattr(
            dp, method, lambda *a, _m=method, **kw: published.append((_m, a))
        )
    return published


def test_test_collection_publishes_per_image(client, monkeypatch):
    """TestCollection simulates an oscillation and publishes each image."""
    tasks = json.loads(client.get("/mxcube/api/v0.1/queue/available_tasks").data)
    task = _new_dc_task("1:05", "Sample-1-05/")
    task["type"] = "test_collection"
    task["parameters"] = {
        **tasks["test_collection"]["acq_parameters"],
        **task["parameters"],
        "num_images": 4,
        "exp_time": 0.001,
        "type": "test_collection",
        "label": "TestCollection",
        "beam_size": "",
    }
    task_id = mxcube.queue.add_task("1:05", task)
    published = _record_published(monkeypatch)

    _model, entry = HWR.beamline.queue_manager.get_entry(task_id)
    entry.execute()

    points = [args[1] for method, args in published if method == "pub"]
    assert [p["x"] for p in points] == [1, 2, 3, 4]
    assert all(p["z"] is not None for p in points)
    assert [m for m, _ in published][-1] == "stop"


def test_test_mesh_collection_publishes_per_cell(client, monkeypatch):
    """TestMeshCollection publishes the hits of each grid position in scan order."""
    tasks = json.loads(client.get("/mxcube/api/v0.1/queue/available_tasks").data)
    assert tasks["test_mesh_collection"]["requires"] == ["grid"]

    grid, task_id = _add_test_mesh_task(client)

    published = _record_published(monkeypatch)

    _model, entry = HWR.beamline.queue_manager.get_entry(task_id)
    try:
        entry.execute()
    finally:
        HWR.beamline.sample_view.delete_shape(grid.id)

    points = [args[1] for method, args in published if method == "pub"]
    assert [(p["x"], p["y"]) for p in points] == [
        (1, 1),
        (2, 1),
        (3, 1),
        (3, 2),
        (2, 2),
        (1, 2),
    ]
    assert [m for m, _ in published][-1] == "stop"


def test_generic_task_shows_its_own_parameters(client):
    """A task with a DATA_MODEL is listed with its own type, label and values."""
    grid, task_id = _add_test_mesh_task(client)
    try:
        task = _queued_task(client, task_id)
        model, _ = HWR.beamline.queue_manager.get_entry(task_id)
    finally:
        HWR.beamline.sample_view.delete_shape(grid.id)

    pt = model.acquisitions[0].path_template
    params = task["parameters"]
    assert (task["type"], task["label"]) == (
        "test_mesh_collection",
        "TestMeshCollection",
    )
    assert (params["exp_time"], params["num_images"]) == (0.001, 6)  # 3 x 2 cells
    assert (params["prefix"], params["run_number"]) == (pt.get_prefix(), pt.run_number)
    assert "#" in params["fileName"]


def test_generic_task_update(client):
    """Editing a task with a DATA_MODEL updates its parameters."""
    grid, task_id = _add_test_mesh_task(client)
    try:
        task = _queued_task(client, task_id)
        task["parameters"]["exp_time"] = 0.2
        resp = client.post(
            f"/mxcube/api/v0.1/queue/{task['sampleQueueID']}/{task_id}",
            data=json.dumps(task),
            content_type="application/json",
        )
        model, _ = HWR.beamline.queue_manager.get_entry(task_id)
    finally:
        HWR.beamline.sample_view.delete_shape(grid.id)

    assert resp.status_code == 200
    assert json.loads(resp.data)["parameters"]["exp_time"] == 0.2
    assert model.task_data.user_collection_parameters.exp_time == 0.2


def _fake_hardware(monkeypatch):
    """Stand-ins for the beamline in TestCenterAndCollect: the mesh scans and
    the data set publish made up hits, as mxstreamwatch would, the mesh hits
    peaking on one cell. Returns the recorded data publisher calls and the
    published data per source."""
    published = _record_published(monkeypatch)
    data = {}
    dp = HWR.beamline.data_publisher

    def pub(source_id, point):
        published.append(("pub", (source_id, point)))
        for axis, value in point.items():
            data.setdefault(source_id, {}).setdefault(axis, []).append(value)

    monkeypatch.setattr(dp, "pub", pub)
    monkeypatch.setattr(dp, "get_data", lambda source_id: data.get(source_id, {}))
    monkeypatch.setattr(
        dp,
        "get_description",
        lambda source_id: [{"running": False}] if source_id in data else [],
    )

    def source(dc):
        pt = dc.acquisitions[0].path_template
        key = collection_key(pt.directory, pt.get_prefix(), pt.run_number)
        prefix = HWR.beamline.collect.get_property("stream_appendix_source", "online")
        return f"{prefix}:{key}", key

    def run_mesh(_entry, dc):
        source_id, key = source(dc)
        cols, rows = dc.grid.num_cols, dc.grid.num_rows
        peak_col, peak_row = (cols - 1) // 3, (rows - 1) * 2 // 3
        dp.register(source_id, "mesh", collection=key, meta={"shape": dc.grid.id})
        dp.start(source_id)
        for image in range(cols * rows):
            col, row = mesh_position(image, cols, rows=rows, lines=mesh_lines(None))
            hits = 300 if (col, row) == (peak_col, peak_row) else 20
            dp.pub(source_id, {"x": col + 1, "y": row + 1, "z": hits})
        dp.stop(source_id)
        return tcc.wait_for_online_processing(dc)

    def collect_dc(_entry, dc, _view):
        source_id, key = source(dc)
        dp.register(source_id, "Hits per image", collection=key)
        dp.start(source_id)
        for image in range(dc.acquisitions[0].acquisition_parameters.num_images):
            dp.pub(source_id, {"x": image + 1, "y": 250})
        dp.stop(source_id)

    monkeypatch.setattr(tcc.TestCenterAndCollectQueueEntry, "_run_mesh", run_mesh)
    monkeypatch.setattr(tcc.DataCollectionQueueEntry, "collect_dc", collect_dc)
    return published, data


def test_center_and_collect_fast_mesh_parameters(client):
    """The fast mesh runs a centring mesh without a queue entry of its own:
    its collection must still give the collect parameters (to_collect_dict)
    and the stream appendix a standard mesh has."""
    tasks = json.loads(client.get("/mxcube/api/v0.1/queue/available_tasks").data)
    defaults = tasks["test_center_and_collect"]["acq_parameters"]
    sample_view = HWR.beamline.sample_view
    _wait_omega_settled()
    grid = sample_view.add_shape_from_mpos(
        [HWR.beamline.diffractometer.get_positions()] * 2, (0, 0), "G"
    )
    grid.num_cols, grid.num_rows = 4, 3
    grid.cell_width, grid.cell_height = 20, 20
    grid.cell_h_space = grid.cell_v_space = 0

    task = _new_dc_task("1:05", "Sample-1-05/")
    task["type"] = "test_center_and_collect"
    task["parameters"] = {
        **defaults,
        **task["parameters"],
        "shape": grid.id,
        "type": "test_center_and_collect",
        "label": "TestCenterAndCollect",
        "experiment_name": None,
        "beam_size": "",
    }
    task_id = mxcube.queue.add_task("1:05", task)
    model, entry = HWR.beamline.queue_manager.get_entry(task_id)
    try:
        dc = entry._mesh_collection(grid)
        params = qmo.to_collect_dict(
            dc,
            model.get_sample_node(),
            dc.acquisitions[0].acquisition_parameters.centred_position,
        )[0]
    finally:
        sample_view.delete_shape(grid.id)

    assert params["sessionId"] == HWR.beamline.session.session_id
    assert params["sample_view_shape"] == grid.id
    assert params["fileinfo"]["prefix"].startswith("mesh_")
    # the ESRF collect (the fast mesh runs on it) makes a mesh appendix of them
    collect = ESRFMultiCollect("collect")
    collect.set_mesh_scan_parameters(4, 12, None, None)
    collect.set_mesh(True)
    appendix = collect.get_stream_appendix(params, num_images=12)
    assert appendix.kind == "mesh"
    assert (appendix.columns * appendix.rows) == 12
    assert appendix.shape == grid.id


def _sample_list_entry(monkeypatch, defaults):
    """TestCenterAndCollect queue entry (on fake hardware) added as the sample list
    adds it (no shape); with the list its diagnostics files are recorded in,
    as (file name, diagnostics)."""
    monkeypatch.setattr(tcc, "DATA_SET_IMAGES", 5)
    monkeypatch.setattr(tcc, "FINE_MESH_HALF_SIZE", 1)
    task = _new_dc_task("1:05", "Sample-1-05/")
    task["type"] = "test_center_and_collect"
    task["parameters"] = {
        **defaults,
        **task["parameters"],
        "scan_exp_time": 0.0001,
        "exp_time": 0.0001,
        "type": "test_center_and_collect",
        "label": "TestCenterAndCollect",
        "experiment_name": None,
        "beam_size": "",
    }
    task["parameters"]["shape"] = -1  # as the sample list sends it
    task_id = mxcube.queue.add_task("1:05", task)
    _fake_hardware(monkeypatch)
    written = []
    monkeypatch.setattr(
        tcc,
        "_write_diagnostics",
        lambda pt, diag: written.append(
            (
                f"{pt.get_prefix()}_{pt.run_number}_diagnostics.json",
                json.loads(json.dumps(tcc._plain(diag))),
            )
        ),
    )
    _model, entry = HWR.beamline.queue_manager.get_entry(task_id)
    return entry, written


def test_center_and_collect_from_sample_list(client, monkeypatch):
    """Added from the sample list (no grid): the first mesh is made from the
    loop tip, the newest point, along the sample and across it."""
    tasks = json.loads(client.get("/mxcube/api/v0.1/queue/available_tasks").data)
    assert "sample_list" in tasks["test_center_and_collect"]["requires"]
    defaults = tasks["test_center_and_collect"]["acq_parameters"]
    sample_view = HWR.beamline.sample_view
    _wait_omega_settled()
    tip = sample_view.add_shape_from_mpos(
        [HWR.beamline.diffractometer.get_positions()], (0, 0), "P"
    )
    entry, written = _sample_list_entry(monkeypatch, defaults)
    shapes_before = set(sample_view.shapes)
    new_shapes = []
    try:
        entry.execute()
        new_shapes = [sample_view.get_shape(s) for s in sample_view.shapes]
        new_shapes = [s for s in new_shapes if s.id not in shapes_before]
        tip_pos = tip.mpos()
    finally:
        for sid in [tip.id] + [s.id for s in new_shapes]:
            sample_view.delete_shape(sid)

    grids = sorted((s for s in new_shapes if s.t == "G"), key=lambda g: g.id)
    assert len(grids) == 2  # from the tip, and the fine mesh
    first = grids[0]

    # diagnostics for the data set's metadata.json: JSON only, with the
    # motor positions and the grids' positions and dimensions
    diag = json.loads(json.dumps(entry._diagnostics))
    assert diag["grid_source"] == "loop_tip"
    # written next to each mesh: the first with that mesh, the second with both
    assert [name.split("_")[0] for name, _ in written] == ["mesh", "fine"]
    assert all(name.endswith("_diagnostics.json") for name, _ in written)
    assert "mesh" in written[0][1]
    assert "fine_mesh" not in written[0][1]
    assert written[1][1]["fine_mesh"]["grid"]["id"] == diag["fine_mesh"]["grid"]["id"]
    assert diag["tip"]["point"] == tip.name
    assert "phiy" in diag["start_position"]
    assert diag["mesh"]["grid"]["id"] == first.id
    assert diag["mesh"]["grid"]["columns"] == first.num_cols
    assert diag["mesh"]["grid"]["rows"] == first.num_rows
    assert "phiy" in diag["mesh"]["grid"]["top_left"]
    assert diag["mesh"]["best_cell"]["hits"] >= 0
    assert diag["fine_mesh"]["grid"]["id"] == grids[1].id
    assert "omega" in diag["rotated_to"]
    assert "phiy" in diag["data_set"]["position"]
    sample = qmo.Sample()
    dcs = [qmo.DataCollection(), qmo.DataCollection()]
    for dc in dcs:
        dc.acquisitions[0].path_template.directory = "/data/visitor/mx1/id00/RAW"
        dc.lims_session_id = None
    dcs[0].diagnostics = diag
    assert qmo.to_collect_dict(dcs[0], sample)[0]["diagnostics"] == diag
    assert "diagnostics" not in qmo.to_collect_dict(dcs[1], sample)[0]
    beam_w, beam_h = HWR.beamline.beam.get_value()[:2]
    head = getattr(HWR.beamline.diffractometer, "head_orientation", None)
    towards = tcc.TIP_MESH_TOWARDS.get(head or "horizontal", "right")
    left, _top, width, height = tcc.tip_mesh_rect(
        tcc.TIP_MESH_LENGTH, tcc.TIP_MESH_WIDTH, towards, tcc.TIP_MESH_MARGIN
    )
    assert first.num_cols == tcc.cells_to_cover(width, beam_w)
    assert first.num_rows == tcc.cells_to_cover(height, beam_h)
    assert first.cell_width == pytest.approx(beam_w * 1000)
    # the grid starts TIP_MESH_MARGIN before the tip and runs along the
    # sample: its centre is that far plus half the grid away along the
    # rotation axis (phiy, horizontal axis)
    if towards == "right":
        centre = first.get_centred_positions()[1]
        phiy_dir = sample_view.centring_motors["phiy"].direction
        assert centre.phiy - tip_pos["phiy"] == pytest.approx(
            phiy_dir * (left + first.num_cols * beam_w / 2), abs=0.003
        )


def test_center_and_collect_failure_diagnostics(client, monkeypatch):
    """A failed run writes the diagnostics gathered so far, with the error,
    next to the task's images."""
    tasks = json.loads(client.get("/mxcube/api/v0.1/queue/available_tasks").data)
    defaults = tasks["test_center_and_collect"]["acq_parameters"]
    sample_view = HWR.beamline.sample_view
    _wait_omega_settled()
    entry, written = _sample_list_entry(monkeypatch, defaults)

    def no_hits(_data):
        msg = "no hits"
        raise RuntimeError(msg)

    monkeypatch.setattr(tcc, "best_mesh_cell", no_hits)
    shapes_before = set(sample_view.shapes)
    try:
        with pytest.raises(RuntimeError, match="no hits"):
            entry.execute()
    finally:
        for sid in set(sample_view.shapes) - shapes_before:
            sample_view.delete_shape(sid)

    assert len(written) == 1
    name, diag = written[0]
    pt = entry.get_data_model().acquisitions[0].path_template
    assert name == f"{pt.get_prefix()}_{pt.run_number}_diagnostics.json"
    assert diag["error"] == "RuntimeError: no hits"
    assert diag["grid_source"] == "loop_tip"
    assert "mesh" not in diag


def _wait_omega_settled(timeout=120.0):
    """Omega at rest at 0 degrees: the centring turns it by +90 and the demo
    omega only goes to 360. The demo omega may still turn (state READY) after
    an earlier test, which would undo a move: wait until it reads the same
    twice, move it to 0, and wait again, so a grid gets where omega is."""
    omega = HWR.beamline.diffractometer.omega

    def settle():
        deadline = time.monotonic() + timeout
        last = omega.get_value()
        while time.monotonic() < deadline:
            time.sleep(0.3)
            value = omega.get_value()
            if abs(value - last) < 1e-3:
                return value
            last = value
        msg = "Demo omega did not settle"
        raise TimeoutError(msg)

    settle()
    omega.set_value(0, timeout=timeout)
    assert abs(settle()) < 1e-3


def test_center_and_collect_on_grid(client, monkeypatch):
    """TestCenterAndCollect on fake hardware: mesh on the grid, finer mesh 90 degrees
    later centred on the best cell, data set on the best fine mesh cell."""
    tasks = json.loads(client.get("/mxcube/api/v0.1/queue/available_tasks").data)
    assert "grid" in tasks["test_center_and_collect"]["requires"]
    defaults = tasks["test_center_and_collect"]["acq_parameters"]

    sample_view = HWR.beamline.sample_view
    ppm = HWR.beamline.diffractometer.get_pixels_per_mm()
    _wait_omega_settled()
    grid = sample_view.add_shape_from_mpos(
        [HWR.beamline.diffractometer.get_positions()] * 2, (0, 0), "G"
    )
    grid.num_cols, grid.num_rows = 4, 3
    grid.cell_width, grid.cell_height = 20, 20  # micrometre, as the web UI draws
    grid.cell_h_space = grid.cell_v_space = 0
    grid.width, grid.height = 80 * ppm[0] / 1000, 60 * ppm[1] / 1000
    grid.pixels_per_mm = ppm
    monkeypatch.setattr(tcc, "DATA_SET_IMAGES", 5)

    task = _new_dc_task("1:05", "Sample-1-05/")
    task["type"] = "test_center_and_collect"
    task["parameters"] = {
        **defaults,
        **task["parameters"],
        "shape": grid.id,
        "scan_exp_time": 0.001,
        "exp_time": 0.001,
        "type": "test_center_and_collect",
        "label": "TestCenterAndCollect",
        "experiment_name": None,
        "beam_size": "",
    }
    task_id = mxcube.queue.add_task("1:05", task)

    published, data = _fake_hardware(monkeypatch)

    shapes_before = set(sample_view.shapes)
    new_shapes = []
    _model, entry = HWR.beamline.queue_manager.get_entry(task_id)
    try:
        entry.execute()
        new_shapes = [sample_view.get_shape(s) for s in sample_view.shapes]
        new_shapes = [s for s in new_shapes if s.id not in shapes_before]
        # sent to the web UI as a drawn grid is
        shape_dicts = [json.loads(json.dumps(s.as_dict())) for s in new_shapes]
    finally:
        for sid in [grid.id] + [s.id for s in new_shapes]:
            sample_view.delete_shape(sid)

    sources = [args[0] for method, args in published if method == "register"]
    assert len(sources) == 3  # mesh, fine mesh, data set
    mesh_id, fine_id, data_set_id = sources
    assert len(data[mesh_id]["x"]) == 12
    side = 2 * tcc.FINE_MESH_HALF_SIZE + 1
    assert len(data[fine_id]["x"]) == side * side
    assert len(data[data_set_id]["x"]) == 5

    grids = [s for s in new_shapes if s.t == "G"]
    points = [s for s in new_shapes if s.t == "P"]
    assert len(grids) == 1 and len(points) == 1  # fine mesh and best point
    (fine,) = grids
    (fine_dict,) = [d for d in shape_dicts if d["t"] == "G"]
    assert fine_dict["num_cols"] == side and fine_dict["cell_width"] > 0
    beam_w, beam_h = HWR.beamline.beam.get_value()[:2]
    assert (fine.num_cols, fine.num_rows) == (side, side)
    assert (fine.cell_width, fine.cell_height) == pytest.approx(
        (beam_w * 1000, beam_h * 1000)
    )
    # the fine mesh and the best point are seen 90 degrees after the grid
    grid_omega = grid.get_centred_position().omega
    for shape in (fine, points[0]):
        turn = shape.get_centred_position().omega - grid_omega
        assert abs(abs(turn) - 90) < 0.01
    # the fine mesh is centred on the best cell of the first mesh: along the
    # (horizontal) rotation axis at the centre of the cell's column, 20 um
    # cells from the top left
    col, _row, _hits = tcc.best_mesh_cell(data[mesh_id])
    phiy_dir = sample_view.centring_motors["phiy"].direction
    cell_phiy = grid.get_centred_position().phiy + phiy_dir * (col - 0.5) * 0.02
    assert fine.cp_list[1].phiy == pytest.approx(cell_phiy, abs=0.003)


def test_kappa_calibration_task_available(client):
    """The demo offers the KappaCalibration task, without a shape."""
    resp = client.get("/mxcube/api/v0.1/queue/available_tasks")
    task = json.loads(resp.data)["kappa_calibration"]
    assert task["requires"] == ["no_shape"]
    props = task["schema"]["user_collection_parameters"]["properties"]
    assert props["zoom_levels"]["default"] == "1, 7"
    assert props["save_images"]["default"] is True
