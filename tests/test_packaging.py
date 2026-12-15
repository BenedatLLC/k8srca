"""Packaging checks the editable dev install cannot make.

`uv sync` installs k8srca editable, which never builds a wheel -- so a
pyproject change can break `pip install .` and every local check still passes.
It surfaces only when something builds the image, which may be days later.
"""

import tomllib
from pathlib import Path

PYPROJECT = Path("pyproject.toml")


def config() -> dict:
    return tomllib.loads(PYPROJECT.read_text())


def wheel_config() -> dict:
    return (config().get("tool", {}).get("hatch", {})
            .get("build", {}).get("targets", {}).get("wheel", {}))


def test_force_include_does_not_overlap_packages():
    """A force-include under a packaged path adds every file twice.

    hatchling then fails with "A second file is being added to the wheel
    archive at the same path", which breaks `pip install .` and so the sandbox
    image build.
    """
    wheel = wheel_config()
    packages = [Path(p) for p in wheel.get("packages", [])]
    for source in wheel.get("force-include", {}):
        src = Path(source)
        for package in packages:
            assert not src.is_relative_to(package), (
                f"force-include {source!r} is inside packaged path {package}; "
                f"`packages` already ships it and hatchling will add it twice."
            )


def test_workspace_dependencies_reach_the_sandbox_image():
    """A workspace package k8srca depends on must be COPYed and installed.

    kubewiki is not on PyPI, so `pip install .` in the image can only resolve it
    if the image built it first from the build context. An editable `uv sync`
    never notices: the workspace resolves it locally.
    """
    members = config().get("tool", {}).get("uv", {}).get("workspace", {}).get("members", [])
    deps = {d.split(">")[0].split("=")[0].split("[")[0].strip()
            for d in config()["project"]["dependencies"]}
    dockerfile = Path("docker/Dockerfile.sandbox").read_text()
    for member in members:
        name = tomllib.loads(Path(member, "pyproject.toml").read_text())["project"]["name"]
        if name not in deps:
            continue
        assert f"COPY {member} ./{member}" in dockerfile, f"the image never copies {member}"
        assert f"./{member}" in next(l for l in dockerfile.splitlines()
                                     if l.startswith("RUN pip install")), (
            f"the image copies {member} but does not install it")


#: (major, minor, patch) the floor must be at least. 1.2.0 gave
#: `get_replicaset_summaries`, which arch/history.py calls; 2.0.3 made the `age`
#: and `last_seen` durations whole-second, so they validate against the
#: `format: "duration"` schema the tools themselves declare -- before it, a
#: schema-checking MCP client rejected those calls outright, on every row; 2.0.4
#: decodes pod logs at the API boundary, without which every log arrives as a
#: single `repr(bytes)` blob and is useless as evidence (k8stools#6); 2.1.0
#: states a terminated container's `ran_for`, which answers had been deriving
#: by subtraction and confusing with log span and restart cadence; 2.2.0
#: gives events a `count` and `first_seen`, the only measured restart rate, and
#: re-anchors replayed log timestamps -- which the scenario grader's rubric
#: relies on (grader.SYSTEM); 2.2.1 changes only tool descriptions, but the
#: agent reads those -- they say event records lag, so `last_seen` on a
#: `Created` record is not the time of the last restart; 2.3.0 lists DaemonSets
#: and gives every pod its controlling `owner`, which the architecture generator
#: needs to group pods into workloads without guessing from name suffixes;
#: 2.4.0 adds `get_workload_history`, which the coordinator's triage group
#: names and the k8s-rca skill tells it to ask early (#1); 3.0.0 adds
#: `get_namespace_health` and `get_workload_report`, which the triage group now
#: consists of (k8stools #13), and `--toolset`, which the container passes;
#: 4.0.0 states what answers misread (k8stools #24): a reclaimed log raises
#: rather than returning the kubelet's text, namespace health has a
#: `recovering` group that answer_check.py reads, init containers are listed,
#: and nothing claims how long event records last; 4.0.1 lets those failures'
#: messages reach the agent at all (k8stools #25): before it, every K8sApiError,
#: the reclaimed log's included, arrived as "Error executing tool <name>";
#: 4.0.2 drops `restarts_per_day` (k8stools #26), which answers multiplied by
#: pod age and read as a history of continuous crash-looping; 4.1.0 counts a
#: workload with an unscheduled pod or a failing Deployment condition as
#: unhealthy (k8stools #27), which the facts layer reads; 4.2.0 gives an
#: unbound claim's summary its events, and the composites the unbound claims an
#: unscheduled pod waits on (k8stools #28), which the storage facts read;
#: 4.3.0 says how many nodes an unscheduled pod's selector admits (k8stools
#: #29), which rules out a taint the scheduler cites when none would do;
#: 4.4.0 replays what a capture didn't record as not recorded rather than none
#: (k8stools #30), which every scenario's replay now says of NetworkPolicies,
#: and adds get_networkpolicy_summaries (k8stools #31); 4.4.1 takes a
#: container's requests and limits from its spec when the status has none
#: (k8stools #32), so clusters before 1.33 and ITBench imports no longer read
#: "memory: no limit" for a container that has one; 4.5.0 records a kind the
#: capture's role may not read as not readable and carries on, and the
#: composites name a live 403 in a note rather than failing (k8stools #33);
#: 4.6.0 adds get_log_pattern_summary, which the coordinator's triage group
#: names, and searches every pod's whole log (k8stools #34, #35); 4.6.1 keeps
#: each log's start in a capture and says where a log's record begins
#: (k8stools #36), which the log-span facts read (design 012); 4.7.0 gives the
#: workload report a Deployment's rollout strategy, its Services' routing and
#: the admission webhooks called for its pods, and adds
#: get_webhook_configurations (k8stools #39, #40, #41), all of which the facts
#: layer reads (issues #26, #27, #28); 4.8.0 gives each pod its phase, status
#: reason and message, and the namespace health result its Failed pods
#: (k8stools #48), which the facts layer reads (#74).
K8STOOLS_FLOOR = (4, 8, 0)


def test_k8stools_floor_matches_the_tools_actually_used():
    """The floor is a claim about the tool surface, not a preference."""
    deps = config()["project"]["dependencies"]
    k8stools = next((d for d in deps if d.startswith("k8stools")), None)
    assert k8stools is not None
    floor = ".".join(str(n) for n in K8STOOLS_FLOOR)
    assert f">={floor}" in k8stools, (
        f"k8srca needs k8stools >= {floor}; pyproject asks for {k8stools!r}"
    )


def test_k8stools_container_pins_a_version_at_least_as_new():
    """The container serves the tools; a stale pin there is what actually bites."""
    dockerfile = Path("docker/Dockerfile.k8stools").read_text()
    line = next(l for l in dockerfile.splitlines() if "K8STOOLS_VERSION" in l and "ARG" in l)
    version = line.split("=", 1)[1].strip()
    pinned = tuple(int(x) for x in version.split(".")[:3])
    floor = ".".join(str(n) for n in K8STOOLS_FLOOR)
    assert pinned >= K8STOOLS_FLOOR, (
        f"container pins k8stools {version}, needs >= {floor}"
    )


def test_compose_image_tag_tracks_the_pinned_version():
    """`docker compose up -d` builds only when the tag names an image it lacks.

    A fixed tag over a changed Dockerfile is silent: compose finds the old image
    locally, starts it, reports success, and serves the previous k8stools. Tying
    the tag to the pin is what makes a version bump take effect.
    """
    dockerfile = Path("docker/Dockerfile.k8stools").read_text()
    line = next(l for l in dockerfile.splitlines() if "K8STOOLS_VERSION" in l and "ARG" in l)
    version = line.split("=", 1)[1].strip()
    compose = Path("docker/compose.yaml").read_text()
    tags = {l.split("image:", 1)[1].strip()
            for l in compose.splitlines() if l.strip().startswith("image:")}
    assert tags == {f"k8srca/k8stools:{version}"}, (
        f"compose tags {sorted(tags)}, but the Dockerfile installs k8stools {version}"
    )


def test_files_pyproject_references_reach_the_sandbox_build_context():
    """A metadata file pyproject names must be COPYed, or the image cannot build.

    `license = {file = ...}` and `readme` are read by hatchling while generating
    metadata, so a missing one fails `pip install .` -- inside the image build,
    and nowhere else. The editable dev install never builds a wheel, so the whole
    suite stays green while `k8srca sandbox build` is broken, which is how the
    LICENSE added for open-sourcing went unnoticed until the poller refused to
    start.
    """
    project = config()["project"]
    referenced = {project["readme"]}
    license_ = project.get("license")
    if isinstance(license_, dict) and "file" in license_:
        referenced.add(license_["file"])

    dockerfile = Path("docker/Dockerfile.sandbox").read_text()
    copied = {word for line in dockerfile.splitlines()
              if line.startswith("COPY ")
              for word in line.split()[1:-1]}

    missing = sorted(referenced - copied)
    assert not missing, (
        f"pyproject references {missing}, which docker/Dockerfile.sandbox never "
        f"COPYs; `pip install .` fails at metadata generation inside the image"
    )
