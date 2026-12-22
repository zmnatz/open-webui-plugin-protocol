"""Stale Data Artifact on the test harness. Run with `owpp test stale_data_artifact`."""

from owpp.lib import plugin_artifact_id

ID = "stale_data_artifact"
ARTIFACT = plugin_artifact_id("stale_data", ID)


def test_enabling_the_function_installs_its_artifact(owui, plugin):
    """The function installs `stale_data` and
    every signed-in user can read it (`access: public`).

    By hand: deploy the plugin and enable the function. Open `/library/artifacts`, then **Stale Data**."""
    art = owui.artifacts[ARTIFACT]
    assert art.title == "Stale Data"
    assert [f["path"] for f in art.data["files"]] == ["index.html"]
    (grant,) = art.access_grants
    assert (grant.principal_type, grant.principal_id) == ("user", "*")


def test_disabling_the_function_removes_its_artifact(owui, plugin):
    """Turning the function off deletes the artifact it installed.

    By hand: disable the function. The artifact is gone from the list."""
    owui.disable(ID)
    assert ARTIFACT not in owui.artifacts


def test_the_install_artifacts_valve_off_installs_nothing(owui, plugin):
    """With `INSTALL_ARTIFACTS` off, the function installs no artifact.

    By hand: turn the valve off in the function's valves and save. The artifact is gone."""
    owui.set_valves(ID, INSTALL_ARTIFACTS=False)
    assert ARTIFACT not in owui.artifacts
