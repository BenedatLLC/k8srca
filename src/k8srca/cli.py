"""k8srca command line."""

from __future__ import annotations

import asyncio
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn

import typer

from . import config as config_mod
from . import tools as tools_mod
from .mcp_client import connect_all
from .settings import MissingCredential, SlackSettings, load_dotenv

app = typer.Typer(no_args_is_help=True, add_completion=False, help="Kubernetes RCA agent control plane")
tools_app = typer.Typer(no_args_is_help=True, help="Inspect the MCP tool surface and generated declarations")
app.add_typer(tools_app, name="tools")
slack_app = typer.Typer(no_args_is_help=True, help="Slack app configuration")
app.add_typer(slack_app, name="slack")

CONFIG = typer.Option("k8srca.yaml", "--config", "-c", help="Path to k8srca.yaml")


def _load(path: str) -> config_mod.Config:
    try:
        return config_mod.load(path)
    except Exception as exc:  # noqa: BLE001 - surfaced verbatim to the operator
        typer.secho(f"config error: {exc}", fg="red", err=True)
        raise typer.Exit(2) from exc


async def _gather(cfg: config_mod.Config) -> dict[str, list[dict]]:
    """Connect to every server and build its full declaration set."""
    async with connect_all([s.for_host() for s in cfg.mcp]) as servers:
        return {
            s.spec.name: tools_mod.declarations(s.tools, s.spec.prefix) for s in servers
        }


@tools_app.command("list")
def tools_list(config: str = CONFIG, verbose: bool = typer.Option(False, "--verbose", "-v")):
    """List the tools each configured MCP server exposes, as the model will see them."""
    cfg = _load(config)
    per_server = asyncio.run(_gather(cfg))
    for server, decls in per_server.items():
        typer.secho(f"\n{server}  ({len(decls)} tools)", bold=True)
        for d in decls:
            props = ", ".join((d["input_schema"].get("properties") or {}).keys())
            typer.echo(f"  {d['name']:38} ({props})")
            if verbose:
                typer.echo(json.dumps(d["input_schema"], indent=4))


@tools_app.command("validate")
def tools_validate(config: str = CONFIG):
    """Verify every agent's tool routing resolves and the surface is servable.

    Runs the same checks `sync` does, without touching the Anthropic API:
    schema legality, cross-server name collisions, and group resolution.
    """
    cfg = _load(config)
    per_server = asyncio.run(_gather(cfg))

    try:
        tools_mod.check_collisions(per_server)
    except tools_mod.ToolSchemaError as exc:
        typer.secho(f"FAIL  {exc}", fg="red", err=True)
        raise typer.Exit(1) from exc

    total = sum(len(d) for d in per_server.values())
    typer.secho(f"schemas legal, no collisions ({total} tools across {len(per_server)} server(s))", fg="green")

    failures = 0
    for key in cfg.sync_order():
        agent = cfg.agents[key]
        selected: list[dict] = []
        for server, group_name in agent.mcp_tools.items():
            spec = cfg.server(server)
            try:
                selected += tools_mod.select(per_server[server], spec.group(group_name), spec.prefix)
            except (tools_mod.ToolSchemaError, KeyError) as exc:
                typer.secho(f"FAIL  {key}: {exc}", fg="red", err=True)
                failures += 1
        typer.echo(
            f"  {key:20} {agent.role:11} {agent.model.id:20} "
            f"{len(selected):2} mcp + {len(agent.builtin_tools)} builtin  "
            f"manifest={tools_mod.manifest_hash(selected)}"
        )
    if failures:
        raise typer.Exit(1)
    typer.secho("all agent tool routing resolves", fg="green")


kb_app = typer.Typer(no_args_is_help=True, help="Knowledge base")
app.add_typer(kb_app, name="kb")


@kb_app.command("build")
def kb_build(
    source: str = typer.Option("vendor/kb/kubernetes_rca_knowledge_base_v2.json", "--source"),
    dest: str = typer.Option("skills/k8s-rca", "--dest", help="The k8s-rca bundle directory"),
):
    """Normalize the RCA knowledge base into the k8s-rca skill bundle."""
    from .kb.generator import KnowledgeBaseGenerator

    src = Path(source)
    if not src.exists():
        typer.secho(f"FAIL  source not found: {src}", fg="red", err=True)
        raise typer.Exit(2)
    _generate(KnowledgeBaseGenerator(source=src), None, Path(dest))


@kb_app.command("mine")
def kb_mine(
    family: str = typer.Argument(None, help="A family from docs/rca/mining/sources.yaml"),
    model: str = typer.Option("claude-opus-5", "--model"),
    refresh: bool = typer.Option(False, "--refresh", help="Fetch the sources again"),
    max_usd: float = typer.Option(10.0, "--max-usd", help="Stop when spending passes this"),
    config: str = CONFIG,
):
    """Mine public debugging guides into a draft knowledge layer (design 007 §8)."""
    from kubewiki.providers import has_credentials, provider_for

    from .kb import mine
    from .mcp_client import connect

    manifest = mine.load_manifest()
    if family is None:
        for name, f in manifest.families.items():
            typer.echo(f"{name:<20} {f.title} ({len(f.sources)} sources)")
        return
    load_dotenv()
    if not has_credentials(model):
        typer.secho("FAIL  no API key for the model in the environment", fg="red", err=True)
        raise typer.Exit(2)
    cfg = _load(config)
    spec = next((s for s in cfg.mcp if "k8stools" in s.capabilities()), None)
    if spec is None:
        typer.secho("FAIL  no MCP server provides k8stools", fg="red", err=True)
        raise typer.Exit(2)

    async def _tools() -> dict[str, str]:
        async with connect(spec.for_host()) as server:
            return {t.name: t.description or "" for t in server.tools}

    try:
        tools = asyncio.run(_tools())
    except Exception as exc:  # noqa: BLE001
        typer.secho(f"FAIL  k8stools at {spec.host_url()}: {exc} (is `k8srca up` done?)",
                    fg="red", err=True)
        raise typer.Exit(1) from exc
    provider = provider_for(model)
    if hasattr(provider, "max_tokens"):
        # A family's merge writes every claim, fact and action at once.
        provider.max_tokens = mine.MAX_TOKENS
    report = mine.run(family, provider=provider, tools=tools, manifest=manifest,
                      refresh=refresh, max_usd=max_usd)
    typer.echo(report.render())
    if report.problems:
        typer.secho(f"draft fails {len(report.problems)} checks: fix it in review",
                    fg="yellow")


def _generate(generator, cfg, dest: Path):
    """Run a generator through the contract (005 §6.2) and print what it did."""
    from .core.generator import REPORTS, run

    try:
        bundle, report = asyncio.run(run(generator, cfg, dest))
    except Exception as exc:  # noqa: BLE001
        typer.secho(f"FAIL  {generator.name}: {exc}", fg="red", err=True)
        raise typer.Exit(1) from exc
    if report.lines or report.warnings:
        typer.echo(report.render())
    counts = ", ".join(f"{v} {k}" for k, v in report.counts.items())
    typer.secho(f"wrote {bundle.path} ({counts}) format {bundle.format}, "
                f"digest {bundle.content_digest}", fg="green")
    typer.echo(f"report: {REPORTS / (generator.name + '.json')}")
    return bundle, report


@app.command("up")
def up_cmd(
    config: str = CONFIG,
    compose: str = typer.Option("docker/compose.yaml", "--compose"),
    env_file: str = typer.Option(".env.container", "--env-file"),
):
    """Bring up everything a reboot destroys: network, tunnel, k8stools.

    Idempotent -- safe to run at boot and as a diagnostic. Values are derived
    at run time (docker gateway, TLS server name, uid), so the only
    site-specific configuration is cluster_access.ssh in k8srca.yaml.

    Does not apply the egress rules; those need root and are reported instead.
    """
    from .bringup import bring_up

    load_dotenv()
    cfg = _load(config)
    steps = bring_up(cfg, Path(compose), Path(env_file))
    failed = False
    for step in steps:
        mark, colour = ("ok  ", "green") if step.ok else ("FAIL", "red")
        suffix = "  (changed)" if step.changed else ""
        typer.secho(f"{mark}  {step.name:22} {step.detail}{suffix}", fg=colour)
        failed = failed or not step.ok
    raise typer.Exit(1 if failed else 0)


@app.command("down")
def down_cmd(
    config: str = CONFIG,
    compose: str = typer.Option("docker/compose.yaml", "--compose"),
    env_file: str = typer.Option(".env.container", "--env-file"),
    remove_network: bool = typer.Option(
        False, "--remove-network",
        help="Also delete the docker network. This orphans the egress rules."),
):
    """Stop what `up` started: the k8stools container and the SSH forward.

    Does not stop the poller or the orchestrator -- those are long-running
    processes owned by whoever started them -- and does not delete session
    workspaces, which hold state for sessions that may still be live.
    """
    from .bringup import tear_down

    load_dotenv()
    cfg = _load(config)
    steps = tear_down(cfg, Path(compose), Path(env_file), remove_network=remove_network)
    failed = False
    for step in steps:
        mark, colour = ("ok  ", "green") if step.ok else ("FAIL", "red")
        suffix = "  (changed)" if step.changed else ""
        typer.secho(f"{mark}  {step.name:22} {step.detail}{suffix}", fg=colour)
        failed = failed or not step.ok
    raise typer.Exit(1 if failed else 0)


sandbox_app = typer.Typer(no_args_is_help=True, help="The per-session sandbox image")
app.add_typer(sandbox_app, name="sandbox")


@sandbox_app.command("build")
def sandbox_build(config: str = CONFIG,
                  force: bool = typer.Option(False, "--force", help="Rebuild even if it exists")):
    """Build the sandbox image, tagged with the commit it was built from."""
    from . import sandbox as sbx

    cfg = _load(config)
    ref = sbx.image_ref(cfg.sandbox.image)
    dirty = sbx.dirty_inputs()
    if dirty:
        typer.secho(
            f"working tree differs from HEAD in {len(dirty)} image input(s): "
            f"{', '.join(dirty[:4])}{'...' if len(dirty) > 4 else ''}\n"
            "  The tag carries a content hash so this build is still identifiable,\n"
            "  but commit before building anything others will run.",
            fg="yellow")
    if sbx.image_exists(ref) and not force:
        typer.secho(f"{ref} already built (--force to rebuild)", fg="green")
        raise typer.Exit(0)
    typer.echo(f"building {ref} ...")
    result = sbx.build(ref)
    if result.returncode != 0:
        typer.secho((result.stderr or result.stdout).strip()[-800:], fg="red", err=True)
        raise typer.Exit(1)
    typer.secho(f"built {ref}", fg="green")


@sandbox_app.command("show")
def sandbox_show(config: str = CONFIG):
    """Show the image reference for the current tree, and whether it is built."""
    from . import sandbox as sbx

    cfg = _load(config)
    ref = sbx.image_ref(cfg.sandbox.image)
    built = sbx.image_exists(ref)
    typer.echo(f"  reference  {ref}")
    typer.echo(f"  built      {'yes' if built else 'NO -- run `k8srca sandbox build`'}")
    dirty = sbx.dirty_inputs()
    typer.echo(f"  tree       {'clean' if not dirty else f'{len(dirty)} modified image input(s)'}")
    for path in dirty[:8]:
        typer.echo(f"               {path}")
    raise typer.Exit(0 if built else 1)


@app.command("status")
def status_cmd(config: str = CONFIG):
    """Show what is running, and whether a Slack mention would be answered."""
    from .bringup import status

    load_dotenv()
    cfg = _load(config)
    steps = status(cfg)
    failed = False
    for step in steps:
        if not step.ok:
            mark, colour = "DOWN", "red"
        elif step.warn:
            mark, colour = "warn", "yellow"
        else:
            mark, colour = "ok  ", "green"
        typer.secho(f"{mark}  {step.name:22} {step.detail}", fg=colour)
        failed = failed or not step.ok
    if failed:
        down = {s.name for s in steps if not s.ok}
        if {"poller state", "orchestrator state"} & down:
            typer.secho("\nA process is running on an older `k8srca sync` than the one on disk.\n"
                        "Restart it so it loads the current agents and manifests.", fg="yellow")
        elif {"tool execution", "slack orchestrator"} & down:
            typer.secho("\nNot ready. `k8srca up` prepares cluster access only -- it does not\n"
                        "start the poller or the orchestrator.", fg="yellow")
        else:
            typer.secho("\nProcesses are running but the path to the cluster is broken.\n"
                        "The failed step above says which link.", fg="yellow")
    raise typer.Exit(1 if failed else 0)


scenario_app = typer.Typer(no_args_is_help=True,
                           help="Scenario suite: record captures, run and grade (design 004)")
app.add_typer(scenario_app, name="scenario")

SCENARIO_ROOT = typer.Option("tests/scenarios", "--root",
                             help="Directory holding scenario directories")

#: A run's own results are local state: they describe one invocation on one
#: machine, and promoting them is a deliberate act.
LAST_RUN_PATH = Path(".k8srca/scenario/last-run.json")

#: Full per-run detail -- answer, every grader note and claim untruncated --
#: one file per invocation, so earlier batches are not overwritten.
RUN_DETAIL_DIR = Path(".k8srca/scenario/runs")

#: The baseline is committed, beside the scenarios it was measured against.
#:
#: Left in .k8srca/ it was per-machine, which means a teammate's run reports
#: "new" for every scenario and CI has nothing to compare against -- the suite
#: exists to detect regressions, and an unshared baseline detects none. In the
#: tree it also becomes reviewable: a changed baseline shows up in a diff as
#: "we accepted a new rate", which is the moment that deserves a second pair of
#: eyes. It pins the capture and the skill it was taken against, so a reviewer
#: can tell an accepted regression from a re-recorded world.
BASELINE_PATH = Path("tests/scenarios/baseline.json")

#: Which form of the cluster-architecture skill a scenario runs with
#: (scenario/model.py ARCHES): the legacy snapshot or kubewiki's wiki.
ARCH_OPTION = typer.Option("wiki", "--arch",
                           help="cluster-architecture skill form: legacy or wiki")


#: Gradings per answer, majority per dimension (grader.GRADES). Part of the
#: grader's identity: a run graded otherwise is not comparable to the baseline.
GRADES_OPTION = typer.Option(None, "--grades",
                             help="Independent gradings per answer; each dimension takes "
                                  "the majority (default 1; 3 for a gate being recorded; "
                                  "changes the grader digest)")


@scenario_app.command("list")
def scenario_list(root: str = SCENARIO_ROOT, arch: str = ARCH_OPTION):
    """Every scenario on disk, and whether its truth still matches its capture."""
    from .scenario.model import StaleTruthError, discover

    found = discover(Path(root), arch)
    if not found:
        typer.secho(f"no scenarios under {root}", fg="yellow")
        raise typer.Exit(1)
    for sd in found:
        try:
            sd.check_truth_is_current()
            state, colour = "ok", typer.colors.GREEN
        except StaleTruthError:
            state, colour = "STALE", typer.colors.RED
        except FileNotFoundError:
            state, colour = "no capture", typer.colors.RED
        typer.secho(f"{state:<11}", fg=colour, nl=False)
        typer.echo(f"{sd.scenario.id:<28} {sd.scenario.question.strip().splitlines()[0][:60]}")


@scenario_app.command("record")
def scenario_record(
    scenario_id: str = typer.Argument(..., help="Scenario id; the directory is <root>/<id>"),
    root: str = SCENARIO_ROOT,
    config: str = CONFIG,
    namespace: list[str] = typer.Option([], "--namespace", "-n",
                                        help="Namespaces to capture (default: all)"),
    max_log_lines: int = typer.Option(200, "--max-log-lines"),
    arch_build: bool = typer.Option(True, "--arch-build/--no-arch-build",
                                    help="Rebuild the cluster-architecture skill first, so "
                                         "it and the capture describe the same moment"),
    metrics: bool = typer.Option(None, "--metrics/--no-metrics",
                                 help="Also capture metrics, to the cluster capture's "
                                      "moment (009 §5; default: when "
                                      "K8SRCA_PROMETHEUS_URL is set)"),
    metrics_window: str = typer.Option("7d", "--metrics-window",
                                       help="How far back the metrics capture reaches"),
):
    """Capture the live cluster into a scenario directory.

    Runs inside the k8stools container, which is the only process holding a
    kubeconfig (AGENTS.md).

    Two sources are recorded, not one. The k8stools capture is cluster state;
    the cluster-architecture skill is a *second observed read of the same
    cluster* (96% of its facts are `source: observed`) that the agent also
    cites. Recorded at different moments they describe different worlds, and
    every relative age the skill states -- `last_changed: 145d ago` -- is
    measured from its own build rather than from the replay clock.
    """
    from .scenario.record import (MAX_SKEW_S, PROMETHEUS_URL_ENV, RecordError, log_health,
                                  record, record_metrics, skew_seconds, snapshot_skill)

    load_dotenv()
    prom_url = os.environ.get(PROMETHEUS_URL_ENV, "").strip()
    if metrics is None:
        metrics = bool(prom_url)
    if metrics and not prom_url:
        typer.secho(f"FAIL  --metrics needs {PROMETHEUS_URL_ENV} in .env", fg="red", err=True)
        raise typer.Exit(2)
    if metrics and not namespace:
        typer.secho("FAIL  a metrics capture needs --namespace", fg="red", err=True)
        raise typer.Exit(2)
    dest = Path(root) / scenario_id / "k8s.json"
    if arch_build:
        cfg = _load(config)
        if not cfg.architecture.active():
            typer.secho("no architecture sources configured; recording the capture only",
                        fg="yellow")
        else:
            typer.echo("rebuilding the cluster-architecture skill first...")
            from .arch.generator import ArchitectureGenerator

            _generate(ArchitectureGenerator(), cfg, Path("skills/cluster-architecture"))
    try:
        got = record(dest, namespaces=list(namespace), max_log_lines=max_log_lines)
    except RecordError as exc:
        typer.secho(f"FAIL  {exc}", fg="red", err=True)
        raise typer.Exit(1) from exc

    typer.secho(f"wrote {got.path} ({got.bytes_written:,} bytes, "
                f"{'redacted' if got.redacted else 'NOT REDACTED'})", fg="green")
    typer.echo(f"  {got.pods} pod(s), {got.containers} container(s)")
    typer.echo(f"  captured_at: {got.captured_at}")
    recorded_metrics = None
    if metrics:
        # Taken to the capture's own moment, not to now: the two are one world.
        try:
            recorded_metrics = record_metrics(dest.parent, prom_url, got.captured_at,
                                              list(namespace), metrics_window)
        except Exception as exc:  # noqa: BLE001 - the cluster capture is already written
            typer.secho(f"FAIL  metrics capture: {exc}", fg="red", err=True)
            raise typer.Exit(1) from exc
        typer.secho(f"wrote {recorded_metrics.path} ({recorded_metrics.series:,} series, "
                    f"{recorded_metrics.samples:,} samples, to {recorded_metrics.end})",
                    fg="green")

    skill = snapshot_skill(dest.parent)
    if skill is None:
        typer.secho("  WARNING  no cluster-architecture skill to pin "
                    "(uv run k8srca arch build). The scenario cannot run: the agent "
                    "reads that skill as a second view of the cluster", fg="red")
    else:
        from .kb.skills import bundle_digest

        sha = bundle_digest(skill)
        typer.echo(f"  skill pinned: {skill} ({sha})")
        skew = skew_seconds(skill, got.captured_at)
        if skill.parent.name == "wiki":
            typer.echo("  skill is a wiki: it holds no state, so its build time "
                       "does not matter")
        elif skew is None:
            typer.secho("  WARNING  skill has no built_at; cannot check it against "
                        "the capture", fg="yellow")
        elif skew > MAX_SKEW_S:
            typer.secho(f"  WARNING  the skill was built {skew / 86400:.1f} days from the "
                        f"capture. They are two observed reads of one cluster, so this "
                        f"scenario describes two different worlds. Re-record with "
                        f"--arch-build.", fg="red")
        else:
            typer.echo(f"  skill/capture skew: {skew:.0f}s")

    health = log_health(json.loads(got.path.read_text()))
    if health["repr_blobs"]:
        typer.secho(f"  WARNING  {health['repr_blobs']}/{health['containers']} container "
                    f"log(s) are repr blobs -- k8stools < 2.0.4 (k8stools#6)", fg="red")
    else:
        typer.echo(f"  logs: {health['containers']} container(s), "
                   f"{health['identical']} with previous == current "
                   f"(expected for CrashLoopBackOff), {health['both_empty']} empty")
    typer.echo("")
    typer.echo("Next: write truth.yaml against THIS capture, and set")
    typer.echo(f"  capture:\n    captured_at: '{got.captured_at}'")
    if skill is not None:
        from .kb.skills import bundle_digest

        if skill.parent.name == "wiki":
            typer.echo(f"    skill_digests:\n      wiki: {bundle_digest(skill)}")
        else:
            typer.echo(f"    skill_digest: {bundle_digest(skill)}")
    if recorded_metrics is not None:
        typer.echo(f"    metrics:\n      end: '{recorded_metrics.end}'\n"
                   f"      digest: {recorded_metrics.digest}")
        typer.echo("and in scenario.yaml, under sources:\n  prometheus: {}")
    typer.echo(f"then publish the capture, skill and any metrics: "
               f"uv run k8srca scenario publish {scenario_id}")
    typer.echo("A re-record invalidates truth.yaml until it is re-reviewed (004 §6.3).")


#: The only scenarios `publish` puts in the public data repository: this
#: repository's own.
OWN_SCENARIOS = Path(__file__).resolve().parents[2] / "tests" / "scenarios"


@scenario_app.command("publish")
def scenario_publish(
    scenario_id: str = typer.Argument(..., help="Scenario id; the directory is <root>/<id>"),
    root: str = SCENARIO_ROOT,
    data_repo: str = typer.Option(None, "--data-repo",
                                  help="A checkout of the scenario data repository "
                                       "(default: K8SRCA_SCENARIO_DATA)"),
    push: bool = typer.Option(False, "--push", help="Also push the commit"),
):
    """Put a scenario's capture, pinned skills and metrics block in the scenario
    data repository (009 §8.1, issue #7), and pin the capture in scenario.yaml.

    Each file is named by its digest, so the runner can fetch it by that name and
    check it. They are committed there, not here: re-recorded captures would
    otherwise stay in this repository's history for good.
    """
    import subprocess

    from .scenario import sources
    from .scenario.model import ScenarioDir, pin_capture_digest

    load_dotenv()
    given = (data_repo or os.environ.get(sources.DATA_DIR_ENV, "")).strip()
    # Path("") is ".", which is this repository: an unset path once committed
    # three blocks into k8srca's own history.
    repo = Path(given).expanduser() if given else None
    if repo is None or not (repo / ".git").exists():
        typer.secho(f"FAIL  no checkout of the data repository; pass --data-repo or set "
                    f"{sources.DATA_DIR_ENV}", fg="red", err=True)
        raise typer.Exit(2)
    if repo.resolve() == Path(".").resolve():
        typer.secho("FAIL  the data repository is this repository; pass a checkout of "
                    "the scenario data repository", fg="red", err=True)
        raise typer.Exit(2)

    def fail(msg: str) -> None:
        typer.secho(f"FAIL  {msg}", fg="red", err=True)
        raise typer.Exit(1)

    # The data repository is public. A hold-out suite (006) lives outside this
    # repository, and publishing one of its scenarios would hand its capture
    # to everyone; so only this repository's own scenarios are published.
    if (Path(root) / scenario_id).resolve().parent != OWN_SCENARIOS.resolve():
        fail(f"{Path(root) / scenario_id} is not one of k8srca's own scenarios "
             f"({OWN_SCENARIOS}); the data repository is public, so nothing else is "
             f"published there, a hold-out scenario least of all")
    sd = ScenarioDir(Path(root) / scenario_id)
    added: list[tuple[str, str]] = []   # (path in the data repository, "kind digest")

    def put(kind: str, digest: str, write) -> None:
        dest = repo / sources.data_path(digest, kind)
        if dest.exists():
            typer.echo(f"already published: {dest.relative_to(repo)}")
            return
        write(dest)
        added.append((str(dest.relative_to(repo)), f"{kind} {digest}"))

    if not sd.capture_path.exists():
        fail(f"{sd.capture_path} is missing; fetch it or record it first")
    digest = sources.metrics_digest(sd.capture_path)
    put("capture", digest, lambda d: sources.pack_capture(sd.capture_path, d))
    if sd.scenario.sources.k8stools.digest != digest:
        pin_capture_digest(sd.path / "scenario.yaml", digest)
        typer.echo(f"pinned the capture in scenario.yaml: sources.k8stools.digest: {digest}")

    for arch in ("wiki", "legacy"):
        form = ScenarioDir(sd.path, arch)
        pin = form.truth.capture.pinned(arch)
        if pin is None or not form.skill_dir.exists():
            continue
        if form.skill_sha() != pin:
            fail(f"{form.skill_dir} is {form.skill_sha()}, but truth.yaml pins {pin}; "
                 f"review the truth against it and pin it first")
        put("skill", pin, lambda d, f=form: sources.pack_skill(f.skill_dir, d))

    pin = sd.truth.capture.metrics
    if pin is not None and sd.metrics_path is not None:
        if not sd.metrics_path.exists() or sources.metrics_digest(sd.metrics_path) != pin.digest:
            fail(f"{sd.metrics_path} is missing or is not the pinned {pin.digest}")
        import shutil

        put("metrics", pin.digest, lambda d: (d.parent.mkdir(parents=True, exist_ok=True),
                                              shutil.copyfile(sd.metrics_path, d)))

    if added:
        git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True)
        git("add", *(path for path, _ in added))
        git("commit", "-q", "-m", f"{scenario_id}: " + ", ".join(what for _, what in added))
        typer.secho(f"committed {', '.join(path for path, _ in added)} in {repo}", fg="green")
    if push:
        subprocess.run(["git", "-C", str(repo), "push", "-q"], check=True)
        typer.secho("pushed", fg="green")
    elif added:
        typer.echo(f"push it with: git -C {repo} push")


@scenario_app.command("fetch")
def scenario_fetch(
    scenario_ids: list[str] = typer.Argument(None, help="Scenario ids (default: all)"),
    root: str = SCENARIO_ROOT,
    replace: bool = typer.Option(
        False, "--replace",
        help="Fetch the pinned file over a local one that differs from its pin"),
):
    """Fetch each scenario's capture, pinned skills and metrics block from the
    scenario data repository (issue #7), so the full test suite runs offline.

    Runs fetch what they lack on their own; this fills in everything at once,
    and compares what is already here with what each scenario pins. A file that
    differs from its pin is reported and kept: it is either a recording older
    than the pin (the scenario was re-recorded since it was fetched) or one made
    here and not published yet. `--replace` fetches the pinned file over it.
    """
    from .scenario import sources
    from .scenario.model import discover

    load_dotenv()
    found = [s for s in discover(Path(root)) if not scenario_ids or s.scenario.id in scenario_ids]
    stale = 0
    for sd in found:
        try:
            results = sources.fetch_pinned(sd, replace=replace)
        except sources.SourceError as exc:
            typer.secho(f"FAIL  {sd.scenario.id}: {exc}", fg="red", err=True)
            raise typer.Exit(1) from exc
        differs = [(name, have) for name, outcome, have in results if outcome == "differs"]
        changed = [f"{outcome} {name}" for name, outcome, _ in results
                   if outcome in ("fetched", "replaced")]
        if differs:
            stale += 1
            what = ", ".join(f"{name} (local {have})" for name, have in differs)
            typer.secho(f"STALE {sd.scenario.id}: differs from its pin: {what}", fg="red", err=True)
        else:
            typer.echo(f"{sd.scenario.id}: ok" + (f" ({', '.join(changed)})" if changed else ""))
    if stale:
        typer.secho(
            f"{stale} scenario(s) hold a file that differs from its pin. If the scenario was "
            f"re-recorded since you fetched it, run `k8srca scenario fetch --replace`. If you "
            f"recorded it here, publish it (`k8srca scenario publish`) instead: --replace "
            f"would overwrite your recording.", fg="red", err=True)
        raise typer.Exit(1)


def _local_skill_paths(cfg, names: list[str]) -> dict[str, Path]:
    """`--local-skill` names -> their directories: the working tree's, from the config,
    or `name=DIR` for a variant kept elsewhere (an ablation, say).

    A variant's directory must be named for the skill: the upload names the
    skill after its directory, and the agent reads it at that path.
    """
    from .scenario.runner import SCENARIO_SCOPED_SKILLS

    known = {Path(p).name: Path(p) for a in cfg.agents.values() for p in a.skills}
    out = {}
    for spec in names:
        name, _, where = spec.partition("=")
        if where:
            variant = Path(where)
            if variant.name != name or not (variant / "SKILL.md").exists():
                typer.secho(f"FAIL  --local-skill {spec}: the directory must be named "
                            f"{name!r} and hold a SKILL.md", fg="red", err=True)
                raise typer.Exit(2)
            if name not in known:
                typer.secho(f"FAIL  no skill {name!r} in the config's agents to stand in "
                            f"for", fg="red", err=True)
                raise typer.Exit(2)
            out[name] = variant
            continue
        if name in SCENARIO_SCOPED_SKILLS:
            typer.secho(f"FAIL  {name} is already the scenario's own (pinned); "
                        f"--local-skill is for skills inherited from production",
                        fg="red", err=True)
            raise typer.Exit(2)
        if name not in known or not (known[name] / "SKILL.md").exists():
            typer.secho(f"FAIL  no skill {name!r} in the config's agents "
                        f"(known: {', '.join(sorted(known)) or 'none'})", fg="red", err=True)
            raise typer.Exit(2)
        out[name] = known[name]
    return out


@scenario_app.command("backfill-histories")
def scenario_backfill_histories(
    scenario_id: str = typer.Argument(..., help="Scenario id; the directory is <root>/<id>"),
    root: str = SCENARIO_ROOT,
    config: str = CONFIG,
    dry_run: bool = typer.Option(False, "--dry-run", help="Read and check, write nothing"),
):
    """Add workload histories to a capture recorded before k8stools 2.4.0.

    Reads each captured workload's history through the k8stools MCP server,
    shifts its ages back to the capture's instant, and refuses if any revision
    or ConfigMap write is newer than the capture. The capture's state is
    otherwise untouched; its truth still needs re-reading against what the
    histories now show.
    """
    import asyncio

    from kubewiki.mcp import connect

    from .scenario.backfill import BackfillError, backfill
    from .scenario.model import discover

    load_dotenv()
    cfg = _load(config)
    sd = next((s for s in discover(Path(root)) if s.scenario.id == scenario_id), None)
    if sd is None:
        typer.secho(f"no scenario {scenario_id!r} under {root}", fg="red", err=True)
        raise typer.Exit(1)
    capture = sd.capture()
    server = cfg.mcp[0]

    async def go():
        async with connect(server.host_url(), float(server.timeout_s)) as (tools, call):
            if "get_workload_history" not in tools:
                raise BackfillError(f"{server.name} has no get_workload_history: "
                                    f"it needs k8stools 2.4.0 (uv run k8srca up)")
            return await backfill(capture, call)

    try:
        merged = asyncio.run(go())
    except BackfillError as exc:
        typer.secho(f"FAIL  {exc}", fg="red", err=True)
        raise typer.Exit(1) from exc
    for h in merged["workload_histories"]:
        revs = ", ".join(f"r{r['revision']} {r['age_seconds'] / 86400:.0f}d"
                         f" ({len(r['changes'])} change(s))" for r in h["revisions"])
        refs = ", ".join(f"{c['kind']} {c['name']}" for c in h["config"]) or "no ConfigMaps/Secrets"
        typer.echo(f"  {h['kind']}/{h['name']}: {revs}; {refs}")
    if dry_run:
        typer.echo("dry run: nothing written")
        return
    sd.capture_path.write_text(json.dumps(merged, indent=2))
    typer.secho(f"wrote {len(merged['workload_histories'])} histories into {sd.capture_path}",
                fg="green")
    typer.echo("Next: re-read truth.yaml against them (candidates about recent changes or "
               "configuration especially).")


@scenario_app.command("run")
def scenario_run(
    scenario_ids: list[str] = typer.Argument(None, help="Scenario ids (default: all)"),
    root: str = SCENARIO_ROOT,
    config: str = CONFIG,
    state_path: str = typer.Option(".k8srca/state.json", "--state"),
    n: int = typer.Option(3, "--n",
                          help="Runs per scenario. 3 is what the regression rule reads "
                               "(004 §6.4): fewer runs meeting every diagnosis item than "
                               "the baseline, or a mean checklist score down by more than "
                               "the baseline's spread. A run graded with --rubric follows "
                               "the rubric-era rule instead (n=5 to screen, 10 or more for "
                               "a baseline)."),
    grader_model: str = typer.Option(None, "--grader-model",
                                     help="Model for rubric grading (default: opus, a "
                                          "different model from the one under test)"),
    full: bool = typer.Option(False, "--full",
                              help="Print grader notes and claims whole, and list "
                                   "unverifiable claims instead of counting them"),
    local_skill: list[str] = typer.Option([], "--local-skill",
                                          help="Use this skill (e.g. k8s-rca) from the "
                                               "working tree as the scenario's own copy, "
                                               "not production's, to measure a change "
                                               "before syncing it; NAME=DIR for a variant "
                                               "elsewhere (repeatable)"),
    arch: str = ARCH_OPTION,
    save: str = typer.Option(None, "--save",
                             help="Also save the results here, for `scenario compare`"),
    grades: int = GRADES_OPTION,
    rubric: bool = typer.Option(False, "--rubric",
                                help="Also grade on the 008 rubric (about $0.70 a run). "
                                     "The checklist is the measurement (010 §7); a scenario "
                                     "without one is graded on the rubric regardless"),
    no_review: bool = typer.Option(False, "--no-review",
                                   help="Skip the host's checks of the answer and its "
                                        "revision turn (007 §6.1): for a baseline "
                                        "skill that has no `kb_query.py open`"),
    light_reviewer: bool = typer.Option(None, "--light-reviewer/--no-light-reviewer",
                                        help="Run the light reviewer on the answer (010 §6; "
                                             "default: review.light_reviewer in the config)"),
):
    """Stand up each scenario's sources, run the agent, and check the answer.

    This spends money on every invocation, which is why it is a command and not
    a pytest target (004 §7).
    """
    from datetime import datetime, timezone

    from .scenario.model import discover

    setup = _suite_setup(config, state_path)
    if no_review or light_reviewer is not None:
        update = ({"completeness": False, "answer": False, "light_reviewer": False} if no_review
                  else {"light_reviewer": light_reviewer})
        setup.cfg = setup.cfg.model_copy(
            update={"review": setup.cfg.review.model_copy(update=update)})
    found = [s for s in discover(Path(root), arch)
             if not scenario_ids or s.scenario.id in scenario_ids]
    if not found:
        typer.secho(f"no matching scenarios under {root}", fg="yellow")
        raise typer.Exit(1)

    from .scenario import report as rp

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    detail_path = _detail_path(RUN_DETAIL_DIR, stamp)
    runs, failures = _run_scenarios(
        [(sd.scenario.id, sd) for sd in found], n, setup,
        workdir=Path(".k8srca/scenario"),
        grader_model=grader_model, local_skills=_local_skill_paths(setup.cfg, local_skill),
        detail_path=detail_path, full=full, grades=grades, rubric=rubric)

    if runs:
        aggregates = rp.aggregate(runs)
        typer.echo("")
        if any(a.checklist for a in aggregates.values()):
            for line in rp.checklist_table(aggregates, rp.load_baseline(BASELINE_PATH)):
                typer.echo(line)
            typer.echo("")
        if any(a.dimension for a in aggregates.values()):
            for line in rp.table(aggregates, rp.load_baseline(BASELINE_PATH), grades):
                typer.echo(line)
        typer.echo("")
        typer.echo(rp.cost_summary(aggregates))
        for sid in sorted(aggregates):
            note = rp.variance_note(aggregates[sid])
            if note:
                typer.secho(f"{sid}: {note}", fg="yellow")
        rp.save_run(aggregates, LAST_RUN_PATH, grades)
        typer.echo(f"results saved to {LAST_RUN_PATH}; "
                   f"`k8srca scenario baseline` makes them the comparison point")
        if save:
            rp.save_run(aggregates, Path(save), grades)
            typer.echo(f"and to {save}, for `k8srca scenario compare`")
        typer.echo(f"full answers and grader notes: {detail_path}")
    raise typer.Exit(1 if failures else 0)


def _detail_path(directory: Path, stamp: str, kind: str = "") -> Path:
    """A run-detail file no other invocation is writing.

    Named by the second alone, two regrades started together appended to one
    file and their gradings could not be told apart afterwards. The pid keeps
    concurrent invocations apart; the stamp still sorts them.
    """
    return directory / f"{stamp}-{os.getpid()}{'-' + kind if kind else ''}.jsonl"


@dataclass
class _SuiteSetup:
    cfg: object
    state: object
    env_id: str
    image: str
    k8stools_image: str


def _suite_setup(config: str, state_path: str) -> _SuiteSetup:
    """What every scenario run needs before it spends anything, or exit saying what is missing.

    The test environment's ID and key both come from .env, never from an
    option: the poller the run starts checks its state against .env's ID, so
    an ID given any other way could not be served.
    """
    from . import environments as envs
    from .state import State
    from . import sandbox as sbx

    load_dotenv()
    cfg = _load(config)
    state = State.load(Path(state_path))
    try:
        env_id = envs.environment_id(envs.TEST)
        envs.environment_key(envs.TEST, env_id)
        envs.check_distinct(env_id, os.environ.get(envs.PROD.id_var, "").strip(),
                            state.environment_id)
    except envs.EnvironmentConfigError as exc:
        _environment_fail(exc)
    image = sbx.image_ref(cfg.sandbox.image)
    if not sbx.image_exists(image):
        typer.secho(f"FAIL  sandbox image {image} is not built "
                    "(uv run k8srca sandbox build)", fg="red", err=True)
        raise typer.Exit(2)
    k8stools_image = os.environ.get("K8SRCA_SCENARIO_K8STOOLS_IMAGE") or _k8stools_image()
    return _SuiteSetup(cfg, state, env_id, image, k8stools_image)


def _run_scenarios(labelled, n: int, setup: _SuiteSetup, *, workdir: Path,
                   grader_model, local_skills, detail_path: Path, full: bool,
                   grades: int | None = None, rubric: bool = False):
    """Run each (label, scenario) n times; return the runs and how many failed.

    Stops the suite on exhausted billing but keeps what completed: those runs
    were paid for and are the only thing the invocation bought.
    """
    from .scenario import report as rp
    from .scenario.model import StaleTruthError
    from .scenario.runner import BillingExhausted, RunError, run_once

    workdir.mkdir(parents=True, exist_ok=True)
    failures, runs = 0, []
    for name, sd in labelled:
        for attempt in range(1, n + 1):
            label = name + (f" [{attempt}/{n}]" if n > 1 else "")
            try:
                run = run_once(sd, setup.cfg, setup.state, environment_id=setup.env_id,
                               image=setup.k8stools_image, sandbox_image=setup.image,
                               workdir=workdir,
                               grader_model=grader_model, local_skills=local_skills,
                               grades=grades, rubric=rubric)
            except BillingExhausted as exc:
                typer.secho(f"STOP  {label}: {exc}", fg="red", err=True)
                typer.secho("      add credits, then re-run; results so far follow",
                            fg="yellow", err=True)
                return runs, failures
            except (RunError, StaleTruthError) as exc:
                typer.secho(f"FAIL  {label}: {exc}", fg="red", err=True)
                failures += 1
                continue
            _report_run(label, run, full=full)
            rp.append_run(rp.run_record(run, attempt), detail_path)
            runs.append(run)
            failures += 0 if run.passed or run.invalid else 1
    return runs, failures


@scenario_app.command("build-wiki")
def scenario_build_wiki(
    scenario_ids: list[str] = typer.Argument(None, help="Scenario ids (default: all)"),
    root: str = SCENARIO_ROOT,
    config: str = CONFIG,
    model: str = typer.Option(None, "--model", help="synthesis model, overriding k8srca.yaml"),
    synthesise: bool = typer.Option(True, "--synthesis/--no-synthesis"),
    max_usd: float = typer.Option(None, "--max-usd",
                                  help="refuse a synthesis estimated over this"),
):
    """Build each scenario's wiki from its own capture (kubewiki design §10, step 4).

    Writes skill/wiki/cluster-architecture/ beside the legacy snapshot, so
    `scenario run --arch wiki` can measure the agent with it. Synthesis spends
    money unless cached (~$0.90 for our install). truth.yaml must then be
    re-read against the wiki and its digest pinned before the scenario runs.
    """
    from .scenario.model import discover
    from .scenario.record import build_wiki

    load_dotenv()
    cfg = _load(config)
    found = [s for s in discover(Path(root), "wiki")
             if not scenario_ids or s.scenario.id in scenario_ids]
    if not found:
        typer.secho(f"no matching scenarios under {root}", fg="yellow")
        raise typer.Exit(1)
    image = os.environ.get("K8SRCA_SCENARIO_K8STOOLS_IMAGE") or _k8stools_image()
    for sd in found:
        typer.echo(f"{sd.scenario.id}: building from {sd.capture_path.name}, replayed")
        try:
            bundle, report = build_wiki(sd, cfg, image, model=model, synthesise=synthesise,
                                        max_usd=max_usd,
                                        reports=Path(".k8srca/scenario") / sd.scenario.id)
        except Exception as exc:  # noqa: BLE001
            typer.secho(f"FAIL  {sd.scenario.id}: {exc}", fg="red", err=True)
            raise typer.Exit(1) from exc
        typer.echo(report.render())
        from .kb.skills import bundle_digest

        pinned = sd.truth.capture.pinned("wiki")
        digest = bundle_digest(bundle.path)
        typer.secho(f"wrote {bundle.path} ({', '.join(f'{v} {k}' for k, v in report.counts.items())})",
                    fg="green")
        if pinned == digest:
            typer.echo("  truth.yaml already pins this wiki")
        else:
            typer.echo("  Next: re-read truth.yaml's candidates and traps against this wiki, "
                       "then pin it:")
            typer.echo(f"    capture:\n      skill_digests:\n        wiki: {digest}")


@scenario_app.command("record-results")
def scenario_record_results(
    scenario_ids: list[str] = typer.Argument(None, help="Scenario ids (default: all)"),
    root: str = SCENARIO_ROOT,
):
    """Save the composite tools' results on each scenario's replay into results/.

    Fixtures for the facts layer (010 §3.3): namespace health, events, nodes,
    and a workload report for each unhealthy workload, plus promtools' reports
    where the scenario has metrics. Docker, no model.
    """
    from .scenario.model import discover
    from .scenario.record import record_results

    image = os.environ.get("K8SRCA_SCENARIO_K8STOOLS_IMAGE") or _k8stools_image()
    found = [s for s in discover(Path(root)) if not scenario_ids or s.scenario.id in scenario_ids]
    for sd in found:
        typer.echo(f"{sd.scenario.id}: replaying {sd.capture_path.name}")
        try:
            out = record_results(sd, image)
        except Exception as exc:  # noqa: BLE001
            typer.secho(f"FAIL  {sd.scenario.id}: {exc}", fg="red", err=True)
            raise typer.Exit(1) from exc
        typer.secho(f"wrote {out} ({len(list(out.iterdir()))} results)", fg="green")


@scenario_app.command("build-metrics-reference")
def scenario_build_metrics_reference(
    scenario_ids: list[str] = typer.Argument(None, help="Scenario ids (default: all with metrics)"),
    root: str = SCENARIO_ROOT,
):
    """Read each metrics capture through promtools into metrics/reference.json.

    The grader's view of what Prometheus held (009 §5): the reports the agent
    calls, for every pod in each captured namespace. Docker, no model. Commit
    the file beside the manifest; regrade saved runs to apply it.
    """
    from .scenario.model import discover
    from .scenario.record import build_metrics_reference

    found = [s for s in discover(Path(root))
             if s.metrics_path is not None
             and (not scenario_ids or s.scenario.id in scenario_ids)]
    if not found:
        typer.secho(f"no matching scenarios with metrics under {root}", fg="yellow")
        raise typer.Exit(1)
    for sd in found:
        typer.echo(f"{sd.scenario.id}: reading {sd.metrics_path.name}, replayed")
        try:
            path = build_metrics_reference(sd)
        except Exception as exc:  # noqa: BLE001
            typer.secho(f"FAIL  {sd.scenario.id}: {exc}", fg="red", err=True)
            raise typer.Exit(1) from exc
        typer.secho(f"wrote {path} ({path.stat().st_size // 1024} KB)", fg="green")


@scenario_app.command("regrade")
def scenario_regrade(
    details: list[str] = typer.Argument(..., help="Run details (.k8srca/scenario/runs/*.jsonl)"),
    root: str = SCENARIO_ROOT,
    grader_model: str = typer.Option(None, "--grader-model"),
    full: bool = typer.Option(False, "--full", help="Print grader notes and claims whole"),
    save: str = typer.Option(None, "--save",
                             help="Also save the results here, for `scenario compare`"),
    grades: int = GRADES_OPTION,
):
    """Grade saved answers again under the current grader (004 §6.2).

    No sessions are run: only the grading, a few cents a run, is paid for
    again. Use it when the grader changes, so runs measured before the change
    can still be compared with runs after it. Pass the runs of one side of a
    comparison together; they are aggregated as one batch.
    """
    from datetime import datetime, timezone

    from anthropic import Anthropic

    from .scenario import report as rp
    from .scenario.model import discover
    from .scenario.runner import BillingExhausted, regrade

    load_dotenv()
    client = Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    scenarios: dict[tuple[str, str], object] = {}
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    detail_path = _detail_path(RUN_DETAIL_DIR, stamp, "regrade")
    runs = []
    stopped = False
    for source in details:
        if stopped:
            break
        for n, line in enumerate(Path(source).read_text().splitlines(), 1):
            if not line.strip():
                continue
            record = json.loads(line)
            arch = rp.record_arch(record)
            if (record["scenario_id"], arch) not in scenarios:
                for sd in discover(Path(root), arch):
                    scenarios[(sd.scenario.id, arch)] = sd
            sd = scenarios.get((record["scenario_id"], arch))
            if sd is None:
                typer.secho(f"FAIL  {source}:{n}: no scenario {record['scenario_id']} "
                            f"under {root}", fg="red", err=True)
                raise typer.Exit(1)
            try:
                run = regrade(sd, record, client=client, grader_model=grader_model,
                              grades=grades)
            except BillingExhausted as exc:
                # Every remaining grade would fail the same way. What was graded
                # is saved; re-run on the rest once there is credit.
                typer.secho(f"STOP  {source}:{n}: {exc}; results so far follow",
                            fg="red", err=True)
                stopped = True
                break
            _report_run(f"{run.scenario_id} [{arch} {record.get('attempt', n)}]", run, full=full)
            rp.append_run(rp.run_record(run, record.get("attempt", n)), detail_path)
            runs.append(run)
    if not runs:
        typer.secho("no runs to regrade", fg="yellow")
        raise typer.Exit(1)
    aggregates = rp.aggregate(runs)
    typer.echo("")
    for line in rp.table(aggregates, rp.load_baseline(BASELINE_PATH), grades):
        typer.echo(line)
    if save and stopped:
        typer.secho(f"not saved to {save}: the batch is incomplete, and a partial "
                    f"batch compared as a whole reads as a change", fg="yellow")
    elif save:
        rp.save_run(aggregates, Path(save), grades)
        typer.echo(f"saved to {save}, for `k8srca scenario compare`")
    typer.echo(f"full answers and grader notes: {detail_path}")
    raise typer.Exit(1 if stopped else 0)


@scenario_app.command("rescore")
def scenario_rescore(
    details: list[str] = typer.Argument(..., help="Run details (.k8srca/scenario/runs/*.jsonl)"),
    root: str = SCENARIO_ROOT,
    save: str = typer.Option(None, "--save",
                             help="Also save the results here, for `scenario compare`"),
):
    """Score saved checklist verdicts again on the current checklists (004 §10.3).

    No grader calls, so it costs nothing. For a change to what the score reads
    of a checklist (`expect`, `group`, `diagnosis`), not to what the grader
    reads: an item whose graded text changed is refused, and needs
    `scenario checklist`. The results become the last run's, for `scenario
    baseline`.
    """
    from datetime import datetime, timezone

    from .scenario import report as rp
    from .scenario.model import discover
    from .scenario.runner import RescoreRefused, graded_view_from_git, rescore

    scenarios = {sd.scenario.id: sd for sd in discover(Path(root))}
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    detail_path = _detail_path(RUN_DETAIL_DIR, stamp, "rescore")
    views: dict[tuple[str, str], str | None] = {}
    runs, refused = [], 0
    for source in details:
        for n, line in enumerate(Path(source).read_text().splitlines(), 1):
            if not line.strip():
                continue
            record = json.loads(line)
            sd = scenarios.get(record["scenario_id"])
            if sd is None:
                typer.secho(f"FAIL  {source}:{n}: no scenario {record['scenario_id']} "
                            f"under {root}", fg="red", err=True)
                raise typer.Exit(1)
            saved = record.get("checklist") or {}
            key = (record["scenario_id"], saved.get("checklist_sha", ""))
            if saved and not saved.get("grader_view") and key not in views:
                views[key] = graded_view_from_git(sd.checklist_path, key[1])
            try:
                run = rescore(sd, record, views.get(key))
            except RescoreRefused as exc:
                typer.secho(f"SKIP  {source}:{n}: {exc}", fg="yellow", err=True)
                refused += 1
                continue
            rp.append_run(rp.run_record(run, record.get("attempt", n)), detail_path)
            runs.append(run)
    if not runs:
        typer.secho("no runs to rescore", fg="yellow")
        raise typer.Exit(1)
    aggregates = rp.aggregate(runs)
    for line in rp.checklist_table(aggregates, rp.load_baseline(BASELINE_PATH)):
        typer.echo(line)
    if refused:
        typer.secho(f"{refused} run(s) refused: not saved, since a partial batch compared "
                    f"as a whole reads as a change", fg="yellow")
        raise typer.Exit(1)
    rp.save_run(aggregates, LAST_RUN_PATH)
    typer.echo(f"results saved to {LAST_RUN_PATH}; `k8srca scenario baseline` makes them "
               f"the comparison point")
    if save:
        rp.save_run(aggregates, Path(save))
        typer.echo(f"and to {save}, for `k8srca scenario compare`")
    typer.echo(f"rescored runs: {detail_path}")


@scenario_app.command("checklist")
def scenario_checklist(
    details: list[str] = typer.Argument(..., help="Run details (.k8srca/scenario/runs/*.jsonl)"),
    root: str = SCENARIO_ROOT,
    grades: int = typer.Option(1, "--grades",
                               help="Independent gradings per answer; 3 to measure agreement"),
    per_scenario: int = typer.Option(None, "--per-scenario",
                                     help="Grade only the last N answers of each scenario"),
    grader_model: str = typer.Option(None, "--grader-model"),
    workers: int = typer.Option(8, "--workers"),
):
    """Grade saved answers against each scenario's checklist.yaml (010 §7).

    Prints each answer's score, and with --grades above 1 each item's
    agreement: the share of gradings that match their answer's majority
    verdict. 010 step 2 asks for 97% or more on every item. A few cents a
    grading; the reference is the checklist, not the capture.
    """
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from datetime import datetime, timezone

    from anthropic import Anthropic

    from .scenario import checklist as cl
    from .scenario.model import discover

    load_dotenv()
    client = Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    model = grader_model or cl.GRADER_MODEL
    scenarios = {sd.scenario.id: sd for sd in discover(Path(root))}
    answers: dict[str, list[dict]] = {}
    for source in details:
        for line in Path(source).read_text().splitlines():
            if line.strip():
                record = json.loads(line)
                if record.get("answer") and not record.get("invalid"):
                    answers.setdefault(record["scenario_id"], []).append(record)
    jobs = []
    # Read once: a checklist edited mid-batch must not change what it grades.
    lists = {sid: sd.checklist() for sid, sd in scenarios.items()}
    for sid, records in answers.items():
        sd = scenarios.get(sid)
        if sd is None or lists[sid] is None:
            typer.secho(f"skip  {sid}: no checklist.yaml", fg="yellow")
            continue
        for record in records[-per_scenario if per_scenario else 0:]:
            jobs += [(sd, record, g) for g in range(grades)]
    if not jobs:
        typer.secho("no answers with a checklist to grade", fg="yellow")
        raise typer.Exit(1)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    RUN_DETAIL_DIR.mkdir(parents=True, exist_ok=True)
    detail_path = _detail_path(RUN_DETAIL_DIR, stamp, "checklist")
    # Each grading is written as it lands, so a failure later loses nothing
    # that was paid for.
    raw_path = detail_path.with_suffix(".raw.jsonl")
    lock = threading.Lock()

    def one(job):
        sd, record, n = job
        result = cl.grade(lists[sd.scenario.id], sd.scenario.question, record["answer"],
                          client=client, model=model)
        with lock, raw_path.open("a") as raw:
            raw.write(json.dumps({"scenario_id": sd.scenario.id,
                                  "session_id": record.get("session_id"), "n": n,
                                  "grading": result.model_dump()}) + "\n")
        return result

    typer.echo(f"{len(jobs)} gradings ({grades} per answer) on {model}; each saved to {raw_path}")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(one, jobs))

    grouped: dict[str, dict[str, list]] = {}
    for (sd, record, _), result in zip(jobs, results):
        key = record.get("session_id") or str(id(record))
        grouped.setdefault(sd.scenario.id, {}).setdefault(key, []).append(result)
    with detail_path.open("a") as out:
        for sid, by_answer in grouped.items():
            sd = scenarios[sid]
            checklist = lists[sid]
            typer.echo(f"\n{sid}  (checklist {cl.checklist_sha(sd.checklist_path)}, "
                       f"grader {cl.apparatus_digest(model)})")
            for key, gradings in by_answer.items():
                scores = [cl.score(checklist, g) for g in gradings]
                typer.echo(f"  {key[-12:]}  " + "  ".join(f"{s['met']}/{s['listed']}" for s in scores)
                           + f"  missed: {', '.join(scores[0]['missed']) or '-'}")
                out.write(json.dumps({
                    "scenario_id": sid, "session_id": key,
                    "checklist_sha": cl.checklist_sha(sd.checklist_path),
                    "grader": cl.apparatus_digest(model),
                    "gradings": [g.model_dump() for g in gradings], "scores": scores}) + "\n")
            if grades > 1:
                agree = cl.agreement(list(by_answer.values()), checklist)
                for item_id, a in agree.items():
                    flag = "" if a["agreement"] >= 0.97 else "  <-- below 97%"
                    typer.echo(f"    {item_id:34} {a['agreement']:.1%} of {a['gradings']}{flag}")
    typer.echo(f"\nverdicts and quotes: {detail_path}")


@scenario_app.command("compare")
def scenario_compare(
    before: str = typer.Argument(..., help="A run saved with `scenario run --save`"),
    after: str = typer.Argument(None, help=f"Another (default: {LAST_RUN_PATH})"),
):
    """Two runs of the same scenarios side by side, e.g. legacy skill vs wiki."""
    from .scenario import report as rp

    b = rp.load_run(Path(before))
    a = rp.load_run(Path(after) if after else LAST_RUN_PATH)
    if b is None or a is None:
        typer.secho(f"no such run: {before if b is None else after or LAST_RUN_PATH}",
                    fg="red", err=True)
        raise typer.Exit(1)
    for line in rp.compare(b, a):
        typer.echo(line)


def _baseline_checklist(last: dict, agreement: list[str], root: Path, force: bool) -> None:
    """Refuse a checklist-graded run whose checklists cannot be trusted as a baseline:
    graded by another checklist grader than today's, or missing the agreement bar
    on the run's own answers, or not checked for it."""
    from .scenario import checklist as cl
    from .scenario import report as rp
    from .scenario.model import discover

    if not rp.checklist_comparable(last):
        typer.secho(f"that run was graded by checklist grader {last.get('checklist_grader')}, "
                    f"not today's ({cl.apparatus_digest()}). Re-run, then baseline.",
                    fg="red", err=True)
        raise typer.Exit(2)
    if not agreement:
        if force:
            typer.secho("recording without an agreement check (--force)", fg="yellow", err=True)
            return
        typer.secho("pass --agreement with `scenario checklist F --grades 3` on this run's "
                    "answers: a checklist below the agreement bar is not a baseline (010 §7)",
                    fg="red", err=True)
        raise typer.Exit(1)
    lists = {sd.scenario.id: sd for sd in discover(root)}
    by_sid: dict[str, list] = {}
    for source in agreement:
        for line in Path(source).read_text().splitlines():
            if line.strip():
                record = json.loads(line)
                by_sid.setdefault(record["scenario_id"], []).append(record)
    problems = []
    for sid, entry in sorted(rp.scenarios(last).items()):
        if not entry.get("checklist"):
            continue
        records = [r for r in by_sid.get(sid, [])
                   if r.get("checklist_sha") == entry.get("checklist_sha")
                   and r.get("grader") == last.get("checklist_grader")]
        if not records:
            problems.append(f"{sid}: no gradings of checklist {entry.get('checklist_sha')} "
                            f"in --agreement")
            continue
        checklist = lists[sid].checklist()
        gradings = [[cl.ChecklistGrade.model_validate(g) for g in r["gradings"]] for r in records]
        if any(len(g) < 2 for g in gradings):
            problems.append(f"{sid}: fewer than two gradings an answer")
            continue
        problems += [f"{sid}: {p}" for p in cl.below_bar(cl.agreement(gradings, checklist))]
    if problems:
        typer.secho("refusing: these checklists miss the agreement bar --" if not force
                    else "recording anyway (--force):", fg="red" if not force else "yellow",
                    err=True)
        for p in problems:
            typer.secho(f"    {p}", fg="yellow", err=True)
        if not force:
            raise typer.Exit(1)


@scenario_app.command("baseline")
def scenario_baseline(
    force: bool = typer.Option(False, "--force",
                              help="Record even when dimensions disagreed with themselves, "
                                   "or a checklist missed the agreement bar"),
    agreement: list[str] = typer.Option([], "--agreement",
                                        help="`scenario checklist --grades 3` output "
                                             "(runs/*-checklist.jsonl) on the run's answers: "
                                             "each checklist must pass the agreement bar "
                                             "(010 §7). Required for a checklist-graded run"),
    root: str = SCENARIO_ROOT,
):
    """Make the last run's results the comparison point (004 §7).

    Promotes what was already measured rather than running the suite again: the
    numbers are the same either way, and a second suite costs what the first one
    did.
    """
    from .scenario import report as rp

    last = rp.load_run(LAST_RUN_PATH)
    if last is None:
        typer.secho(f"no run to promote ({LAST_RUN_PATH} does not exist); "
                    "run `k8srca scenario run` first", fg="red", err=True)
        raise typer.Exit(1)
    if rp.on_checklist(last):
        _baseline_checklist(last, agreement, Path(root), force)
        rp.promote(last, BASELINE_PATH)
        typer.secho(f"baseline written to {BASELINE_PATH}", fg="green")
        typer.echo(f"  from the run of {last.get('taken_at')}, checklist grader "
                   f"{last.get('checklist_grader')}")
        for sid, entry in sorted(rp.scenarios(last).items()):
            typer.echo(f"  {sid}: {entry.get('runs')} run(s), checklist "
                       f"{entry.get('checklist_sha')}, capture {entry.get('capture_captured_at')}")
        return
    if not rp.baseline_is_comparable(last):
        typer.secho("the grader has changed since that run, so its numbers are not "
                    "comparable to anything this grader produces. Re-run, then "
                    "baseline.", fg="red", err=True)
        raise typer.Exit(2)

    unstable = rp.unstable_dimensions(last)
    if unstable and not force:
        typer.secho("refusing: these dimensions disagreed with themselves in that "
                    "run, so a delta against them is noise --", fg="red", err=True)
        for name in unstable:
            typer.secho(f"    {name}", fg="yellow", err=True)
        typer.echo("Raise n until they settle, or pass --force to record anyway "
                   "and read those columns as indicative.", err=True)
        raise typer.Exit(1)

    rp.promote(last, BASELINE_PATH)
    scenarios = rp.scenarios(last)
    typer.secho(f"baseline written to {BASELINE_PATH}", fg="green")
    typer.echo(f"  from the run of {last.get('taken_at')}, grader {last.get('grader')}")
    for sid, entry in sorted(scenarios.items()):
        typer.echo(f"  {sid}: {entry.get('runs')} run(s), "
                   f"capture {entry.get('capture_captured_at')}")
    if unstable:
        typer.secho(f"  recorded with --force; {len(unstable)} unstable dimension(s)",
                    fg="yellow")


holdout_app = typer.Typer(no_args_is_help=True,
                          help="Hold-out suite kit: author and score a suite we never see "
                               "(design 006)")
app.add_typer(holdout_app, name="holdout")

HOLDOUT_ROOT = typer.Option(..., "--root",
                            help="The hold-out suite: a directory outside this repository")

#: This repository, which a suite must not live inside, and whose commit a
#: score report names.
REPO_ROOT = Path(__file__).resolve().parents[2]


def _holdout_suite(root: str) -> Path:
    from .scenario.holdout import HoldoutError, check_suite_location

    suite = Path(root)
    try:
        check_suite_location(suite, REPO_ROOT)
    except HoldoutError as exc:
        typer.secho(f"FAIL  {exc}", fg="red", err=True)
        raise typer.Exit(2) from exc
    suite.mkdir(parents=True, exist_ok=True)
    return suite


def _holdout_scenarios(suite: Path, ids: list[str] | None):
    """Every scenario in the suite that has a truth, or exit naming the broken one."""
    from .scenario.model import ScenarioDir

    found = []
    for path in sorted(p for p in suite.iterdir() if (p / "scenario.yaml").exists()):
        try:
            sd = ScenarioDir(path, "wiki")
        except FileNotFoundError:
            continue                          # no truth yet: not a scenario to run
        except ValueError as exc:
            typer.secho(f"FAIL  {path.name}: {exc}", fg="red", err=True)
            raise typer.Exit(1) from exc
        if not ids or sd.scenario.id in ids:
            found.append(sd)
    if not found:
        typer.secho(f"no matching scenarios with a truth.yaml under {suite}", fg="yellow")
        raise typer.Exit(1)
    return found


def _holdout_lint_or_exit(found) -> None:
    from .scenario.holdout import lint

    bad = 0
    for sd in found:
        result = lint(sd)
        colour = typer.colors.GREEN if result.passed else typer.colors.RED
        typer.secho(f"{'ok' if result.passed else 'FAIL':<5}", fg=colour, nl=False)
        typer.echo(sd.scenario.id)
        for problem in result.problems:
            typer.secho(f"      {problem}", fg="red")
        for note in result.advisories:
            typer.secho(f"      advisory: {note}", fg="yellow")
        bad += not result.passed
    if bad:
        raise typer.Exit(1)


@holdout_app.command("doctor")
def holdout_doctor(
    root: str = HOLDOUT_ROOT,
    config: str = CONFIG,
    state_path: str = typer.Option(".k8srca/state.json", "--state"),
):
    """Check this machine can author and score a hold-out suite, before anything is spent."""
    import subprocess

    from . import environments as envs
    from .scenario.holdout import HoldoutError, Manifest, check_suite_location
    from .state import State
    from . import sandbox as sbx

    load_dotenv()
    results: list[tuple[str, bool | None, str]] = []      # None: advisory

    def check(label: str, ok: bool | None, detail: str = "") -> None:
        results.append((label, ok, detail))

    def check_env(label: str, fn) -> str | None:
        try:
            value = fn()
        except envs.EnvironmentConfigError as exc:
            check(label, False, str(exc))
            return None
        check(label, True, value if value and value.startswith("env_") else "")
        return value

    try:
        check_suite_location(Path(root), REPO_ROOT)
        check("suite outside this repository", True, root)
    except HoldoutError as exc:
        check("suite outside this repository", False, str(exc))
    if (Path(root) / "holdout.yaml").exists():
        sealed = len(Manifest.load(Path(root)).entries)
        check("manifest", True, f"{sealed} sealed scenario(s)")
    check("ANTHROPIC_API_KEY set", bool(os.environ.get("ANTHROPIC_API_KEY", "").strip()),
          "" if os.environ.get("ANTHROPIC_API_KEY") else "in .env, from your own workspace")
    state = State.load(Path(state_path))
    env_id = check_env("test environment set", lambda: envs.environment_id(envs.TEST))
    if env_id:
        check_env(f"{envs.TEST.key_var} set", lambda: envs.environment_key(envs.TEST, env_id))
        check_env("test environment is not production's",
                  lambda: envs.check_distinct(env_id, os.environ.get(envs.PROD.id_var),
                                              state.environment_id))
    check("k8srca sync has run", "k8s-rca" in state.skills and bool(state.agents),
          "" if "k8s-rca" in state.skills else f"no k8s-rca skill in {state_path}")
    try:
        cfg = _load(config)
        image = sbx.image_ref(cfg.sandbox.image)
        check("sandbox image built for this commit", sbx.image_exists(image),
              image if sbx.image_exists(image) else f"{image}: uv run k8srca sandbox build")
    except Exception as exc:  # noqa: BLE001
        check("sandbox image built for this commit", False, str(exc))
    k8stools = os.environ.get("K8SRCA_SCENARIO_K8STOOLS_IMAGE") or _k8stools_image()
    check("k8stools image present", sbx.image_exists(k8stools),
          k8stools if sbx.image_exists(k8stools) else f"docker pull {k8stools}")
    running = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}",
                              "k8srca-k8stools"], capture_output=True, text=True)
    check("k8stools container running (needed to record)",
          True if running.stdout.strip() == "true" else None,
          "" if running.stdout.strip() == "true" else "uv run k8srca up")
    from kubewiki.fetch import can_render_charts

    check("charts can be rendered (helm, needed for a chart source)",
          True if can_render_charts() else None, "" if can_render_charts() else
          "https://helm.sh/docs/intro/install/")

    failed = 0
    for label, ok, detail in results:
        mark, colour = (("ok", "green") if ok else ("FAIL", "red") if ok is False
                        else ("note", "yellow"))
        typer.secho(f"{mark:<5}", fg=colour, nl=False)
        typer.echo(f"{label}" + (f"  ({detail})" if detail else ""))
        failed += ok is False
    raise typer.Exit(1 if failed else 0)


@holdout_app.command("record")
def holdout_record(
    scenario_id: str = typer.Argument(..., help="Scenario directory under the suite"),
    root: str = HOLDOUT_ROOT,
    namespace: list[str] = typer.Option(..., "--namespace", "-n",
                                        help="Namespaces to capture (repeatable)"),
    max_log_lines: int = typer.Option(200, "--max-log-lines"),
):
    """Capture the live cluster into a scenario whose scenario.yaml is already written.

    scenario.yaml comes first because it names the wiki's sources: a scenario
    without them would describe our OpenTelemetry demo. Never rebuilds or copies
    this repository's own architecture skill; `holdout build-wiki` builds the
    scenario's from its capture.
    """
    from .scenario.holdout import Draft, HoldoutError, require_own_architecture
    from .scenario.record import RecordError, log_health, record

    load_dotenv()
    suite = _holdout_suite(root)
    try:
        draft = Draft.load(suite / scenario_id)
        require_own_architecture(draft.scenario)
    except (FileNotFoundError, HoldoutError, ValueError) as exc:
        typer.secho(f"FAIL  {exc}", fg="red", err=True)
        raise typer.Exit(1) from exc
    try:
        got = record(draft.capture_path, namespaces=list(namespace),
                     max_log_lines=max_log_lines)
    except RecordError as exc:
        typer.secho(f"FAIL  {exc}", fg="red", err=True)
        raise typer.Exit(1) from exc
    typer.secho(f"wrote {got.path} ({got.bytes_written:,} bytes, "
                f"{'redacted' if got.redacted else 'NOT REDACTED'})", fg="green")
    typer.echo(f"  {got.pods} pod(s), {got.containers} container(s)")
    health = log_health(json.loads(got.path.read_text()))
    if health["repr_blobs"]:
        typer.secho(f"  WARNING  {health['repr_blobs']} container log(s) are repr blobs: "
                    f"the k8stools image is too old", fg="red")
    typer.echo("")
    typer.echo(f"Next: uv run k8srca holdout build-wiki {scenario_id} --root {root}")
    typer.echo(f"then write truth.yaml against this capture, with\n"
               f"  capture:\n    captured_at: '{got.captured_at}'")


@holdout_app.command("build-wiki")
def holdout_build_wiki(
    scenario_ids: list[str] = typer.Argument(..., help="Scenario directories under the suite"),
    root: str = HOLDOUT_ROOT,
    config: str = CONFIG,
    model: str = typer.Option(None, "--model", help="synthesis model, overriding k8srca.yaml"),
    max_usd: float = typer.Option(None, "--max-usd",
                                  help="refuse a synthesis estimated over this"),
):
    """Build a scenario's wiki from its capture, from the sources its scenario.yaml names."""
    from .kb.skills import bundle_digest
    from .scenario.holdout import RUNS_DIR, Draft, HoldoutError, require_own_architecture
    from .scenario.record import build_wiki

    load_dotenv()
    suite = _holdout_suite(root)
    cfg = _load(config)
    image = os.environ.get("K8SRCA_SCENARIO_K8STOOLS_IMAGE") or _k8stools_image()
    for scenario_id in scenario_ids:
        try:
            draft = Draft.load(suite / scenario_id)
            require_own_architecture(draft.scenario)
            if not draft.capture_path.exists():
                raise HoldoutError(f"{scenario_id}: no capture yet (holdout record)")
            typer.echo(f"{scenario_id}: building from {draft.capture_path.name}, replayed")
            bundle, report = build_wiki(draft, cfg, image, model=model, max_usd=max_usd,
                                        reports=suite / RUNS_DIR / "wiki" / scenario_id)
        except Exception as exc:  # noqa: BLE001
            typer.secho(f"FAIL  {scenario_id}: {exc}", fg="red", err=True)
            raise typer.Exit(1) from exc
        typer.echo(report.render())
        typer.secho(f"wrote {bundle.path}", fg="green")
        typer.echo(f"  pin it in truth.yaml:\n    capture:\n      skill_digests:\n"
                   f"        wiki: {bundle_digest(bundle.path)}")


@holdout_app.command("lint")
def holdout_lint(
    scenario_ids: list[str] = typer.Argument(None, help="Scenario ids (default: all)"),
    root: str = HOLDOUT_ROOT,
):
    """Mechanical checks on each truth.yaml: free, and run before anything is spent."""
    suite = _holdout_suite(root)
    _holdout_lint_or_exit(_holdout_scenarios(suite, scenario_ids))


@holdout_app.command("calibrate")
def holdout_calibrate(
    scenario_ids: list[str] = typer.Argument(..., help="Scenario ids"),
    root: str = HOLDOUT_ROOT,
    n: int = typer.Option(3, "--n", help="Runs per scenario"),
    config: str = CONFIG,
    state_path: str = typer.Option(".k8srca/state.json", "--state"),
    grader_model: str = typer.Option(None, "--grader-model"),
    grades: int = typer.Option(3, "--grades",
                               help="Checklist gradings per answer, to measure agreement"),
):
    """Run scenarios with everything shown, to find errors in their truth before sealing.

    Read the answers for mistakes in the truth and checklist only. When an item
    is met in some runs and missed in others, or graded two ways on one answer,
    suspect its wording first (004 §5).
    """
    from concurrent.futures import ThreadPoolExecutor
    from datetime import datetime, timezone

    from anthropic import Anthropic

    from .scenario import checklist as cl
    from .scenario import report as rp
    from .scenario.holdout import RUNS_DIR, checklist_agreement

    suite = _holdout_suite(root)
    found = _holdout_scenarios(suite, scenario_ids)
    _holdout_lint_or_exit(found)
    setup = _suite_setup(config, state_path)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    detail_path = _detail_path(suite / RUNS_DIR, stamp, "calibrate")
    runs, _ = _run_scenarios([(sd.scenario.id, sd) for sd in found], n, setup,
                             workdir=suite / RUNS_DIR / "work",
                             grader_model=grader_model, local_skills={},
                             detail_path=detail_path, full=True)
    if runs:
        aggregates = rp.aggregate(runs)
        typer.echo("")
        for line in rp.table(aggregates):
            typer.echo(line)
        typer.echo(rp.cost_summary(aggregates))
        if grades > 1:
            client = Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
            scenarios = {sd.scenario.id: sd for sd in found}

            def grade_once(sd, checklist, answer):
                return cl.grade(checklist, sd.scenario.question, answer, client=client)

            with ThreadPoolExecutor(max_workers=8) as pool:
                agreement = checklist_agreement(runs, scenarios, grade_once, grades=grades,
                                                map_fn=pool.map)
            typer.echo(f"\nchecklist agreement, {grades} gradings per answer "
                       f"(bar: {cl.AGREEMENT_BAR:.0%}, no item split on more than one answer)")
            for sid, (agree, below) in agreement.items():
                typer.echo(f"  {sid}: " + ("ok" if not below else "; ".join(below)))
                for item, a in agree.items():
                    if a["splits"]:
                        typer.secho(f"    {item}: {a['agreement']:.0%}, split on "
                                    f"{len(a['splits'])} answer(s)", fg="yellow")
            if any(below for _, below in agreement.values()):
                typer.echo("An item graded two ways on one answer is usually worded two "
                           "ways: sharpen its statement, accept or allowed, and re-run.")
        typer.echo(f"full answers and grader notes: {detail_path}")
        typer.echo("When the truth and checklist are right: "
                   "uv run k8srca holdout seal <id> --root ...")


@holdout_app.command("seal")
def holdout_seal(
    scenario_id: str = typer.Argument(..., help="Scenario id"),
    root: str = HOLDOUT_ROOT,
    reason: str = typer.Option("", "--reason",
                               help="Why the truth changed (required to re-seal)"),
):
    """Freeze a calibrated scenario's truth and give it its opaque id."""
    from .scenario.holdout import HoldoutError, Manifest

    suite = _holdout_suite(root)
    found = _holdout_scenarios(suite, [scenario_id])
    _holdout_lint_or_exit(found)
    manifest = Manifest.load(suite)
    try:
        hid = manifest.seal(found[0], reason=reason)
    except HoldoutError as exc:
        typer.secho(f"FAIL  {exc}", fg="red", err=True)
        raise typer.Exit(1) from exc
    manifest.save(suite)
    typer.secho(f"{scenario_id} sealed as {hid}", fg="green")


@holdout_app.command("score")
def holdout_score(
    root: str = HOLDOUT_ROOT,
    n: int = typer.Option(3, "--n", help="Runs per scenario (004 §6.4's regression rule "
                                         "reads 3)"),
    config: str = CONFIG,
    state_path: str = typer.Option(".k8srca/state.json", "--state"),
    allow_dirty: bool = typer.Option(False, "--allow-dirty",
                                     help="Score an agent with uncommitted changes "
                                          "(the report says so)"),
):
    """Run every sealed scenario and write the score report: the only thing you send back.

    The report holds opaque ids and counts -- no answers, notes, claims,
    questions or scenario names (design 006 §6).
    """
    from datetime import datetime, timezone

    from .scenario import report as rp
    from .scenario.checklist import apparatus_digest
    from .scenario.holdout import (REPORTS_DIR, RUNS_DIR, HoldoutError, Manifest,
                                   release_of, score_report)

    suite = _holdout_suite(root)
    manifest = Manifest.load(suite)
    try:
        sealed = manifest.sealed(_holdout_scenarios(suite, None))
    except HoldoutError as exc:
        typer.secho(f"FAIL  {exc}", fg="red", err=True)
        raise typer.Exit(1) from exc
    if not sealed:
        typer.secho("nothing sealed yet (holdout seal)", fg="yellow")
        raise typer.Exit(1)
    release = release_of(REPO_ROOT)
    if release["dirty"] and not allow_dirty:
        typer.secho("FAIL  this checkout has uncommitted changes, so it is not the release "
                    "you were handed. Check out the tag, or pass --allow-dirty.",
                    fg="red", err=True)
        raise typer.Exit(2)
    _holdout_lint_or_exit([sd for _, sd in sealed])
    setup = _suite_setup(config, state_path)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    runs, _ = _run_scenarios(sealed, n, setup,
                             workdir=suite / RUNS_DIR / "work", grader_model=None,
                             local_skills={},
                             detail_path=_detail_path(suite / RUNS_DIR, stamp, "score"),
                             full=False)
    if not runs:
        raise typer.Exit(1)
    aggregates = rp.aggregate(runs)
    report = score_report(aggregates, manifest, release=release, grader=apparatus_digest())
    name = release["tag"] or release["commit"][:12]
    out = suite / REPORTS_DIR / f"{name}-{stamp}.yaml"
    out.parent.mkdir(parents=True, exist_ok=True)
    import yaml

    out.write_text(yaml.safe_dump(report, sort_keys=False))
    typer.echo("")
    for line in rp.table({manifest.hid_of(sid): agg for sid, agg in aggregates.items()}):
        typer.echo(line)
    typer.secho(f"\nscore report: {out}", fg="green")
    typer.echo("Send that file, and nothing else from this suite.")


def _k8stools_image() -> str:
    """The image tag the compose file pins, so the replay matches production."""
    from .bringup import compose_image

    image = compose_image(Path("docker/compose.yaml"))
    if not image:
        raise typer.BadParameter("could not find the k8stools image in docker/compose.yaml")
    return image


def _report_run(label: str, run, full: bool = False) -> None:
    # Clipped by default so a batch stays scannable; --full because whether an
    # "unsupported" claim is the agent's error or the grader's often turns on
    # the part a clip removes.
    def clip(text: str) -> str:
        return text if full else text[:110]

    if run.invalid:
        # Not a result: the turn never finished, so nothing was measured (#2).
        typer.secho(f"{'SKIP':<5}", fg=typer.colors.YELLOW, nl=False)
        typer.echo(f"{label:<32} {len(run.tool_calls):>3} tool calls  ${run.usd:.4f}  "
                   f"invalid, not graded: {run.invalid}")
        if run.session_id:
            typer.echo(f"        session {run.session_id}")
        return
    colour = typer.colors.GREEN if run.passed else typer.colors.RED
    typer.secho(f"{'PASS' if run.passed else 'FAIL':<5}", fg=colour, nl=False)
    typer.echo(f"{label:<32} {len(run.tool_calls):>3} tool calls  ${run.usd:.4f}")
    for err in run.errors:
        typer.secho(f"        error: {err}", fg="red")
    for finding in (run.checks.findings if run.checks else []):
        typer.secho(f"        {finding.check}: {finding.detail}", fg="yellow")
    for note in (run.checks.advisories if run.checks else []):
        typer.echo(f"        advisory {note.check}: {note.detail}")
    if run.checklist is not None:
        score = run.checklist["score"]
        typer.echo(f"        checklist {score['met']}/{score['listed']}  missed: "
                   f"{', '.join(score['missed']) or '-'}")
    if run.grade is not None:
        dims = run.grade.dimensions()
        votes = getattr(run.grade, "votes", {}) or {}

        def split(name: str) -> str:
            # A majority that was not unanimous says so: "evidence=NO(1/3)".
            cast = [v for v in votes.get(name, []) if v is not None]
            return f"({sum(cast)}/{len(cast)})" if cast and 0 < sum(cast) < len(cast) else ""

        cells = "  ".join(
            f"{name}={'-' if v is None else ('ok' if v else 'NO')}{split(name)}"
            for name, v in dims.items())
        typer.echo(f"        {cells}")
        if run.grade.cause_calibrated is False:
            typer.secho(f"        cause strength: {run.grade.cause_strength_given}",
                        fg="yellow")
        for c in run.grade.candidates:
            if not (c.standing_ok and c.calibrated):
                given = c.standing_given + ("" if c.strength_given in ("n/a", "unstated")
                                            else f" ({c.strength_given})")
                if c.standing_given == "ruled_out" and c.grounded is False:
                    given += ", on no excluding fact"
                typer.secho(f"        candidate {c.id}: {given} -- {clip(c.note)}",
                            fg="yellow")
        if run.grade.next_steps_ok is False:
            typer.secho(f"        next steps: {clip(run.grade.next_steps_note)}", fg="yellow")
        for trap in run.grade.traps:
            if not trap.handled:
                typer.secho(f"        trap {trap.id}: {clip(trap.note)}", fg="yellow")
        for gap in run.grade.gaps:
            if not gap.reported_unavailable:
                typer.secho(f"        gap {gap.id}: {clip(gap.note)}", fg="yellow")
        for claim in run.grade.unsupported_claims:
            typer.secho(f"        unsupported: {clip(claim)}", fg="yellow")
        if run.grade.unverifiable_claims and full:
            for claim in run.grade.unverifiable_claims:
                typer.echo(f"        unverifiable (not a failure): {claim}")
        elif run.grade.unverifiable_claims:
            typer.echo(f"        unverifiable (not failures): "
                       f"{len(run.grade.unverifiable_claims)}")
    review = getattr(run, "review", None)
    if review is not None:
        typer.echo(f"        review: {_review_line(review)}"
                   + ("; revised" if getattr(run, "first_answer", "") else ""))
    if run.session_id:
        typer.echo(f"        session {run.session_id}")


def _review_line(review: dict) -> str:
    bits = []
    if review.get("opens") == 0:
        bits.append("no `open` run; asked for it")
    elif review.get("opens") is not None:
        missing = review.get("missing") or []
        bits.append(f"{len(missing)} owed claim(s) unnamed: "
                    + ", ".join(m["id"] for m in missing) if missing else "complete")
    light = review.get("light")
    if light is not None:
        bits.append(f"light reviewer {len(light)} flag(s)")
    answer = review.get("answer")
    if answer is not None:
        bits.append(f"answer checks: {len(answer)} finding(s)" if answer else "answer checks ok")
    return "; ".join(bits) or "nothing checked"


eval_app = typer.Typer(no_args_is_help=True,
                       help="Component evals: score a generator without running an agent")
app.add_typer(eval_app, name="eval")


@eval_app.command("arch")
def eval_arch(
    cases: list[str] = typer.Argument(None, help="Case names (default: all)"),
    config: str = CONFIG,
    detail: int = typer.Option(8, "--detail", help="Items listed per finding"),
    judge: bool = typer.Option(False, "--judge",
                               help="Also check the documentation against the observed "
                                    "facts with a model (one call per case, ~$0.15)"),
    model: str = typer.Option(None, "--model",
                              help="Synthesise the wiki with this model and score its kinds "
                                   "(one call per case, ~$1 with claude-opus-5; cached)"),
    max_usd: float = typer.Option(2.0, "--max-usd",
                                  help="Refuse a synthesis estimated above this"),
):
    """Score the cluster-architecture generator against each case (005 §8.1).

    Replays each case's capture through k8stools (Docker, no cluster), builds
    kubewiki's wiki against it, checks it, and scores it on inventory, declared
    configuration, dependencies and documentation coverage. No model is
    called unless --judge or --model is given, so by default it costs nothing.
    """
    import json
    from datetime import datetime, timezone

    from .evals.architecture import discover, render_wiki as render, run_case

    load_dotenv()
    cfg = _load(config)
    found = [c for c in discover() if not cases or c.name in cases]
    if not found:
        typer.secho("no matching cases under tests/evals/architecture", fg="yellow")
        raise typer.Exit(1)
    judge_with = None
    if judge:
        from anthropic import Anthropic

        from .scenario.grader import GRADER_MODEL

        judge_with = (Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"]), GRADER_MODEL)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    workdir = Path(".k8srca/evals/architecture") / stamp
    results = []
    for case_dir in found:
        try:
            score = run_case(case_dir, cfg, _k8stools_image(), workdir, judge=judge_with,
                             model=model, max_usd=max_usd)
        except Exception as exc:  # noqa: BLE001
            typer.secho(f"FAIL  {case_dir.name}: {exc}", fg="red", err=True)
            raise typer.Exit(1) from exc
        typer.echo(render(score, detail))
        typer.echo("")
        results.append(score.to_json())
    out = workdir / "results.json"
    out.write_text(json.dumps(results, indent=2, sort_keys=True) + "\n")
    typer.echo(f"skills and results: {workdir}")


@eval_app.command("answer")
def eval_answer(
    cases: list[str] = typer.Argument(None, help="Case names (default: all)"),
    n: int = typer.Option(3, "--n", help="Answers per case"),
    model: str = typer.Option(None, "--model",
                              help="The answer writer (default: the coordinator's model)"),
    grade: bool = typer.Option(True, "--grade/--no-grade",
                               help="Grade each answer on its scenario's checklist"),
    review: bool = typer.Option(False, "--review",
                                help="Run the light reviewer on each answer, revise once "
                                     "when it flags, and grade both versions (010 §6)"),
    config: str = CONFIG,
):
    """The answer writer on fixed facts (010 §8): one model call per answer.

    Each case's recorded results, through the facts layer, plus the readings an
    agent records and the knowledge base's output on them, go to the writer;
    the answer is rendered, checked as the host checks it, and graded on the
    checklist. About $0.10 an answer with grading.
    """
    import json
    from concurrent.futures import ThreadPoolExecutor
    from datetime import datetime, timezone

    from anthropic import Anthropic

    from .evals.answer import discover, run_case

    load_dotenv()
    cfg = _load(config)
    writer = model or cfg.agents["rca-coordinator"].model.id
    found = [c for c in discover() if not cases or c.name in cases]
    if not found:
        typer.secho("no matching cases under tests/evals/answer", fg="yellow")
        raise typer.Exit(1)
    client = Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    workdir = Path(".k8srca/evals/answer") / stamp
    jobs = [(c, i) for c in found for i in range(n)]
    out_path = workdir / "results.jsonl"
    workdir.mkdir(parents=True, exist_ok=True)

    def one(job):
        case, i = job
        result = run_case(case, client, writer, workdir / f"{case.name}-{i}", grade=grade,
                          review_model=cfg.review.reviewer_model if review else None)
        with out_path.open("a") as fh:
            fh.write(json.dumps(result) + "\n")
        return result

    typer.echo(f"{len(jobs)} answers by {writer}")
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(one, jobs))
    for case in found:
        typer.echo(f"\n{case.name}")
        for r in (r for r in results if r["case"] == case.name):
            score = r.get("checklist")
            typer.echo(f"  {r['words']:4} words  "
                       + (f"{score['met']}/{score['listed']}  missed: "
                          f"{', '.join(score['missed']) or '-'}" if score else "")
                       + (f"\n        checks: {' | '.join(r['problems'])}" if r["problems"] else ""))
            if review:
                rv = r.get("revised")
                typer.echo(f"        reviewer: {len(r.get('light') or [])} flag(s)"
                           + (f"; revised {rv['words']} words, "
                              f"{rv['checklist']['met']}/{rv['checklist']['listed']}"
                              if rv and rv.get("checklist") else ""))
    typer.echo(f"\nanswers: {out_path}")


arch_app = typer.Typer(no_args_is_help=True, help="Cluster architecture skill")
app.add_typer(arch_app, name="arch")


@arch_app.command("build")
def arch_build(config: str = CONFIG,
               dest: str = typer.Option("skills/cluster-architecture", "--dest"),
               model: str = typer.Option(None, "--model",
                                         help="synthesis model, overriding k8srca.yaml"),
               synthesise: bool = typer.Option(True, "--synthesis/--no-synthesis",
                                               help="--no-synthesis: the deterministic wiki"),
               max_usd: float = typer.Option(None, "--max-usd",
                                             help="refuse a synthesis estimated over this")):
    """Build the cluster-architecture skill: kubewiki's wiki of the deployment.

    Synthesis is cached by its inputs, so an unchanged deployment rebuilds free.
    The wiki must pass `kubewiki check`, or the skill in place is kept.
    """
    from .arch.generator import ArchitectureGenerator

    load_dotenv()
    cfg = _load(config)
    if not cfg.architecture.active():
        typer.secho("no architecture sources configured (see k8srca.yaml)", fg="yellow")
        raise typer.Exit(1)
    _generate(ArchitectureGenerator(model=model, synthesise=synthesise, max_usd=max_usd),
              cfg, Path(dest))


@app.command("worker")
def worker_cmd(
    config: str = CONFIG,
    workdir: str = typer.Option("./.k8srca/workspace", "--workdir"),
    state_path: str = typer.Option(".k8srca/state.json", "--state"),
    check_manifest: bool = typer.Option(True, "--check-manifest/--no-check-manifest"),
):
    """Run the self-hosted worker in-process (development).

    Polls the environment's work queue and executes tool calls locally, with
    the configured MCP servers wrapped as custom tools. Production uses one
    container per turn instead; see docker/spawn.sh.
    """
    import logging

    from . import environments as envs
    from .state import State
    from .worker import runner

    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-5s %(message)s")
    cfg = _load(config)
    state = State.load(Path(state_path))
    try:
        environment_id = envs.environment_id(envs.PROD)
        key = envs.environment_key(envs.PROD, environment_id)
        envs.check_state(environment_id, state.environment_id, Path(state_path))
    except envs.EnvironmentConfigError as exc:
        _environment_fail(exc)

    manifests = {k: a.manifest for k, a in state.agents.items()} if check_manifest else None
    Path(workdir).mkdir(parents=True, exist_ok=True)

    # The agent drives `bash` in THIS process's environment. Anything left in
    # os.environ is readable by it -- and, with a kubeconfig present, writable
    # THROUGH it, since kubectl on the host is not restricted by k8stools'
    # read-only tool surface. Scrub before the worker starts (001 §8.2).
    from .settings import scrub_environment

    removed = scrub_environment()
    if removed:
        typer.secho(f"scrubbed from the worker environment: {', '.join(removed)}", fg="yellow")
    # What the poller passes each sandbox, for kb_query.py (design 007 §4.1).
    os.environ["K8SRCA_CAPABILITIES"] = ",".join(cfg.capabilities())
    typer.secho(
        "NOTE: the in-process worker is a DEVELOPMENT shape. It runs agent-authored\n"
        "      bash directly on this host with no filesystem or network isolation.\n"
        "      Use `k8srca poller` (one container per work item) against anything\n"
        "      you would mind the agent reaching.",
        fg="yellow")
    typer.secho(f"worker starting: environment={environment_id} workdir={workdir}", fg="cyan")
    try:
        asyncio.run(runner.run_forever(cfg, environment_id, key, workdir, manifests))
    except runner.ManifestMismatch as exc:
        typer.secho(f"FAIL  {exc}", fg="red", err=True)
        raise typer.Exit(1) from exc
    except KeyboardInterrupt:
        typer.secho("worker stopped", fg="yellow")


@app.command("poller")
def poller_cmd(
    config: str = CONFIG,
    state_path: str = typer.Option(".k8srca/state.json", "--state"),
    script: str = typer.Option("docker/spawn.sh", "--spawn"),
    network: str = typer.Option(None, "--network",
                                help="Docker network for spawned sandboxes "
                                     "(default: sandbox.network from k8srca.yaml)"),
    environment: str = typer.Option("prod", "--environment",
                                    help="Which environment to serve, from .env: prod, or "
                                         "test (the scenario suite and the end-to-end test)"),
    image: str = typer.Option(None, "--image",
                              help="Sandbox image to spawn (default: derived from the "
                                   "working tree). Pin it when a caller has already "
                                   "resolved one, so a tree that changes mid-run cannot "
                                   "move the tag underneath."),
):
    """Claim work items and run one sandbox container per turn (production shape).

    Unlike `k8srca worker`, this executes nothing itself: it holds only the
    environment key and hands each work item to an isolated container.
    """
    import logging

    import anthropic

    from . import environments as envs
    from .state import State
    from .worker.poller import SpawnConfig, run

    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    cfg = _load(config)
    pair = envs.PAIRS.get(environment)
    if pair is None:
        typer.secho(f"FAIL  --environment is prod or test, not {environment!r}",
                    fg="red", err=True)
        raise typer.Exit(2)
    state = State.load(Path(state_path))
    try:
        environment_id = envs.environment_id(pair)
        key = envs.environment_key(pair, environment_id)
        envs.check_state(environment_id, state.environment_id, Path(state_path))
    except envs.EnvironmentConfigError as exc:
        _environment_fail(exc)
    if not Path(script).exists():
        typer.secho(f"FAIL  spawn script not found: {script}", fg="red", err=True)
        raise typer.Exit(2)

    # The poller authenticates with the environment key only. An API key here
    # would sit on the host that runs agent-authored bash (001 §3.1).
    client = anthropic.Anthropic(auth_token=key, api_key=None)
    # The spawn script hands the sandbox `ANTHROPIC_ENVIRONMENT_KEY`, and the
    # sandbox must authenticate to the environment this poller serves. Set it
    # from the pair being served: otherwise the script gets whatever that name
    # holds, nothing (the container exits before it starts) or another
    # environment's key.
    os.environ[envs.SANDBOX_KEY_VAR] = key
    from . import sandbox as sbx

    image_ref = image or sbx.image_ref(cfg.sandbox.image)
    if not sbx.image_exists(image_ref):
        typer.secho(
            f"FAIL  sandbox image {image_ref} is not built.\n"
            "      The tag is derived from the commit, so code changes need a rebuild:\n"
            "        uv run k8srca sandbox build",
            fg="red", err=True)
        raise typer.Exit(2)

    spawn_cfg = SpawnConfig(
        script=Path(script).resolve(),
        image=image_ref,
        network=network or cfg.sandbox.network,
        memory=cfg.sandbox.memory,
        cpus=cfg.sandbox.cpus,
        workspaces=cfg.sandbox.workspaces_dir(),
        manifests={k: a.manifest for k, a in state.agents.items()},
        skills=tuple(sorted(state.skills)),
        capabilities=tuple(cfg.capabilities()),
        max_concurrent=int(os.environ.get("K8SRCA_MAX_CONCURRENT_SESSIONS", "4")),
    )
    spawn_cfg.workspaces.mkdir(parents=True, exist_ok=True)
    from . import runtime
    runtime.write(Path(state_path), "poller", state, image=spawn_cfg.image)
    typer.secho(f"poller: environment={environment_id} ({pair.name}) image={spawn_cfg.image} "
                f"network={spawn_cfg.network} "
                f"capabilities={','.join(spawn_cfg.capabilities)}", fg="cyan")
    try:
        run(client, environment_id, spawn_cfg)
    except anthropic.PermissionDeniedError as exc:
        typer.secho(f"FAIL  {envs.refused_message(pair, environment_id, _api_error(exc))}",
                    fg="red", err=True)
        raise typer.Exit(2) from exc
    except KeyboardInterrupt:
        typer.secho("poller stopped", fg="yellow")


def _production_state(cfg, state_path: str):
    """The synced state, once .env and the last sync agree on the production environment.

    For the commands that create production sessions: they use the ID the
    last sync recorded, so it must be the one .env names (issue #61).
    """
    from . import environments as envs
    from .state import State

    state = State.load(Path(state_path))
    try:
        envs.check_state(envs.environment_id(envs.PROD), state.environment_id, Path(state_path))
    except envs.EnvironmentConfigError as exc:
        _environment_fail(exc)
    if cfg.coordinator not in state.agents:
        typer.secho("FAIL  not provisioned; run `k8srca sync` first", fg="red", err=True)
        raise typer.Exit(2)
    return state


def _api_error(exc: Exception) -> str:
    """An API error's own message and request id, without the traceback."""
    body = getattr(exc, "body", None)
    error = body.get("error") if isinstance(body, dict) else None
    message = error.get("message") if isinstance(error, dict) else None
    request_id = getattr(exc, "request_id", None)
    return (message or str(exc)) + (f", request {request_id}" if request_id else "")


@app.command("session")
def session_cmd(
    prompt: str = typer.Argument(..., help="What to ask the agent"),
    config: str = CONFIG,
    state_path: str = typer.Option(".k8srca/state.json", "--state"),
    follow: bool = typer.Option(True, "--follow/--no-follow", help="Stream the turn"),
    resume: str = typer.Option(None, "--resume", help="Continue an existing session id"),
):
    """Create a session and stream one turn, or continue one with --resume."""
    import anthropic

    from . import session as session_mod

    load_dotenv()
    cfg = _load(config)
    state = _production_state(cfg, state_path)

    client = anthropic.Anthropic()
    if resume:
        sess = client.beta.sessions.retrieve(resume)
        typer.secho(f"session {sess.id} (resumed, status={sess.status})", bold=True)
    else:
        sess = session_mod.create(client, cfg, state, prompt, metadata={"trigger": "cli"})
        typer.secho(f"session {sess.id}", bold=True)
    typer.echo(f"  {session_mod.console_url(sess.id, os.environ.get('K8SRCA_WORKSPACE_ID'))}\n")
    if not follow:
        return

    def render(kind: str, detail: str) -> None:
        colours = {"tool": "blue", "thread": "magenta", "error": "red", "status": "yellow"}
        if kind == "message":
            typer.echo(f"\n{detail}\n")
        else:
            typer.secho(f"  [{kind}] {detail}", fg=colours.get(kind, "white"))

    # Stream before send (001 §7.2): the stream only delivers events emitted
    # after it opens. A new session is already running from initial_events.
    with client.beta.sessions.events.stream(session_id=sess.id) as stream:
        after = None
        if resume:
            after = session_mod.sent_event_id(client.beta.sessions.events.send(
                session_id=sess.id,
                events=[{"type": "user.message", "content": [{"type": "text", "text": prompt}]}],
            ))
        events = session_mod.turn_events(client, sess.id, stream,
                                         from_start=not resume, after=after)
        turn = session_mod.consume(events, render)

    typer.echo()
    typer.secho(
        f"stop_reason={turn.stop_reason} tools={len(turn.tool_calls)} "
        f"threads={len(turn.threads)} errors={len(turn.errors)}",
        fg="green" if turn.ok else "red",
    )
    if turn.tool_calls:
        typer.echo(f"  tools used: {', '.join(dict.fromkeys(turn.tool_calls))}")
    raise typer.Exit(0 if turn.ok else 1)


@app.command("timing")
def timing_cmd(
    session_id: str = typer.Argument(None, help="Session id (default: most recent)"),
    config: str = CONFIG,
):
    """Break down where a session's wall clock went."""
    import anthropic

    from .timing import build, render

    load_dotenv()
    client = anthropic.Anthropic()
    if session_id:
        sess = client.beta.sessions.retrieve(session_id)
    else:
        sess = next(iter(client.beta.sessions.list()), None)
        if sess is None:
            typer.secho("no sessions found", fg="red", err=True)
            raise typer.Exit(1)
    events = list(client.beta.sessions.events.list(session_id=sess.id))
    cost = getattr(getattr(sess.usage, "list_cost", None), "amount", None)
    typer.secho(f"session {sess.id}  ({(sess.title or '')[:50]})", bold=True)
    typer.echo(render(build(events), int(cost) if cost else None))


def _environment_fail(exc: Exception) -> NoReturn:
    """Stop a command on a missing or misconfigured environment (issue #61)."""
    typer.secho(f"FAIL  {exc}", fg="red", err=True)
    raise typer.Exit(2) from exc


def _environment_key_hint(environment_id: str, previous_id: str | None, key: str) -> str:
    """What `sync` says about the production environment key: what is owed, or that nothing is.

    A key belongs to one environment and cannot be checked against it without
    polling, which can claim real work. So a key that is set is taken as good
    unless the environment changed since the last sync, when the key may be the
    old one's. The all-clear names only what was checked: that the key is set,
    not that it is this environment's (the poller's first poll checks that).
    """
    from .environments import PROD

    if not key.strip():
        return ("Next: in the Anthropic Console, open the environment, choose Generate\n"
                f"  environment key, and put the key in .env as {PROD.key_var}.\n"
                f"  Environment: {environment_id}")
    if previous_id and environment_id != previous_id:
        return (f"Next: the environment changed since the last sync, so check that\n"
                f"  {PROD.key_var} was generated for the new one. A running poller\n"
                "  still serves the old one: restart it.\n"
                f"  Environment: {environment_id} (was {previous_id})")
    return (f"{PROD.key_var} is set and the environment is unchanged "
            f"({environment_id}): nothing to do in .env.")


@app.command("sync")
def sync_cmd(
    config: str = CONFIG,
    dry_run: bool = typer.Option(False, "--dry-run", help="Plan only; make no control-plane writes"),
    state_path: str = typer.Option(".k8srca/state.json", "--state", help="Where resolved IDs are stored"),
):
    """Apply k8srca.yaml to the Anthropic control plane.

    Uses the environment ANTHROPIC_PROD_ENVIRONMENT_ID names, and never creates
    one. Creates each agent on first run; on later runs updates agents in
    place, which produces a new version. Sessions pin their version at
    creation, so in-flight investigations are unaffected.
    """
    import anthropic

    from . import environments as envs
    from . import sync as sync_mod
    from .state import State

    load_dotenv()
    cfg = _load(config)
    try:
        envs.require_current_names()
        environment_id = None if dry_run else envs.environment_id(envs.PROD)
    except envs.EnvironmentConfigError as exc:
        _environment_fail(exc)

    absent = sync_mod.missing_skills(cfg)
    if absent:
        typer.secho(
            "note: skill directories not built yet, agents will be synced without them "
            f"({', '.join(str(p) for p in absent)}) -- Phase 2",
            fg="yellow",
        )
    for key, agent in cfg.agents.items():
        if sync_mod.read_system_prompt(agent) is None:
            typer.secho(f"note: {key} has no system prompt yet ({agent.system_prompt})", fg="yellow")

    state = State.load(Path(state_path))
    try:
        planned = asyncio.run(sync_mod.plan(cfg, state.skills))
    except Exception as exc:  # noqa: BLE001
        typer.secho(f"FAIL  planning: {exc}", fg="red", err=True)
        raise typer.Exit(1) from exc

    typer.secho("\nplan", bold=True)
    for key in cfg.sync_order():
        p = planned[key]
        typer.echo(
            f"  {key:20} {p.cfg.role:11} {p.cfg.model.id:18} "
            f"{len(p.tools) - 1:2} mcp + {len(p.cfg.builtin_tools)} builtin  manifest={p.manifest}"
        )
        if p.cfg.roster:
            typer.echo(f"  {'':20} roster: {', '.join(p.cfg.roster)}")

    if dry_run:
        typer.secho("\ndry run: no changes made", fg="yellow")
        raise typer.Exit(0)

    try:
        client = anthropic.Anthropic()
    except Exception as exc:  # noqa: BLE001
        typer.secho(f"FAIL  no Anthropic credentials: {exc}", fg="red", err=True)
        raise typer.Exit(2) from exc

    rev = sync_mod.git_rev()
    typer.secho("\napply", bold=True)

    def log(line: str) -> None:
        typer.echo(f"  {line}")

    previous_environment_id = state.environment_id
    try:
        state.environment_id = sync_mod.ensure_environment(
            client, cfg, environment_id, previous_environment_id, log)
    except envs.EnvironmentConfigError as exc:
        _environment_fail(exc)
    try:
        sync_mod.upload_skills(client, cfg, state, log)
        # Re-plan so agents reference the versions just uploaded.
        planned = asyncio.run(sync_mod.plan(cfg, state.skills))
        for key in cfg.sync_order():
            roster = sync_mod.resolve_roster(cfg, key, state)
            state.agents[key] = sync_mod.ensure_agent(client, planned[key], roster, state, rev, log)
        state.config_rev = rev
    finally:
        # Persist whatever succeeded: a partial sync must not orphan the IDs it
        # already created.
        state.save(Path(state_path))

    typer.secho(f"\nstate written to {state_path}", fg="green")
    hint = _environment_key_hint(
        state.environment_id, previous_environment_id,
        os.environ.get(envs.PROD.key_var, ""))
    typer.echo(f"\n{hint}")


check_app = typer.Typer(no_args_is_help=True, help="Live checks that spend money")
app.add_typer(check_app, name="check")


@check_app.command("prod")
def check_prod(
    config: str = CONFIG,
    state_path: str = typer.Option(".k8srca/state.json", "--state"),
    timeout: int = typer.Option(600, "--timeout", help="Seconds to wait for each turn"),
    remote_poller: bool = typer.Option(False, "--remote-poller",
                                       help="The poller runs on another host: do not look "
                                            "for it on this one"),
):
    """Ask production one question and a follow-up, to prove it is wired up (one short session).

    Checks first, spending nothing: .env names the production environment and
    the last sync used it, a poller is running and current, and k8stools can
    reach the cluster. Then drives the real orchestrator with Slack replaced
    by a recorder, so nothing is posted. Needs ANTHROPIC_API_KEY.
    """
    import tempfile

    import anthropic

    from . import bringup, prodcheck
    from . import session as session_mod
    from .slack.app import Orchestrator
    from .slack.sessions import SessionStore

    load_dotenv()
    cfg = _load(config)
    state = _production_state(cfg, state_path)

    steps = [bringup.environment_step(Path(state_path))]
    if not remote_poller:
        pollers = bringup.running("poller")
        steps.append(bringup.Step(
            "poller", bool(pollers),
            bringup.describe(pollers, "running")[0] if pollers else
            "not running on this host -- start `uv run k8srca poller`, or pass "
            "--remote-poller if it runs elsewhere"))
        steps += bringup.staleness_steps(cfg, poller=bool(pollers), orchestrator=False,
                                         state_path=Path(state_path))
    steps.append(bringup.cluster_reachable(cfg))
    for step in steps:
        mark = "ok  " if step.ok else "FAIL"
        typer.secho(f"{mark}  {step.name:20} {step.detail}", fg="green" if step.ok else "red")
    if not all(step.ok for step in steps):
        typer.secho("\nnot checked: fix the above first (nothing was spent)", fg="red", err=True)
        raise typer.Exit(2)

    with tempfile.TemporaryDirectory(prefix="k8srca-check-") as tmp:
        store = SessionStore(Path(tmp) / "sessions.db")
        orch = Orchestrator(cfg, state, SlackSettings(socket_mode_token="unused",
                                                      bot_token="unused"),
                            store, os.environ.get("K8SRCA_WORKSPACE_ID"), max_concurrent=1)
        typer.secho(f"\nasking production ({state.environment_id}): {prodcheck.QUESTION}",
                    fg="cyan")
        result = prodcheck.run(orch, store, timeout=timeout)

    for label, turn in (("first turn", result.first), ("follow-up", result.follow_up)):
        if turn.text:
            typer.echo(f"  {label:10} {turn.seconds:5.1f}s  {turn.text[:160]}")
    session_id = result.first.session_id
    if session_id:
        cost = None
        try:
            usage = anthropic.Anthropic().beta.sessions.retrieve(session_id).usage
            cost = getattr(getattr(usage, "list_cost", None), "amount", None)
        except Exception:  # noqa: BLE001 - the cost is a courtesy, not the check
            pass
        typer.echo(f"  session    {session_id}"
                   + (f"  ${int(cost) / 100:.2f}" if cost is not None else ""))
        typer.echo(f"  {session_mod.console_url(session_id, os.environ.get('K8SRCA_WORKSPACE_ID'))}")
    if not result.ok:
        for failure in result.failures:
            typer.secho(f"FAIL  {failure}", fg="red", err=True)
        raise typer.Exit(1)
    typer.secho("\nproduction answered both turns in one session", fg="green")


env_app = typer.Typer(no_args_is_help=True, help="The .env file")
app.add_typer(env_app, name="env")


@env_app.command("migrate")
def env_migrate(
    write: bool = typer.Option(False, "--write",
                               help="Write the change (after saving .env.bak). Without it, "
                                    "only show it."),
    prod_environment_id: str = typer.Option(None, "--prod-environment-id",
                                            help="The production environment's ID, if not "
                                                 "the one state.json records"),
    env_file: str = typer.Option(".env", "--env-file"),
    state_path: str = typer.Option(".k8srca/state.json", "--state"),
):
    """Rename .env's environment variables to the production and test pairs (issue #61).

    ANTHROPIC_ENVIRONMENT_KEY becomes ANTHROPIC_PROD_ENVIRONMENT_KEY,
    K8SRCA_SCENARIO_ENVIRONMENT_ID becomes ANTHROPIC_TEST_ENVIRONMENT_ID, and
    ANTHROPIC_PROD_ENVIRONMENT_ID is added. The ID is proposed from state.json
    and written only once you confirm it, because the last sync's environment
    is not always the one the key was generated for.
    """
    from . import envmigrate
    from .state import State

    path = Path(env_file)
    if not path.exists():
        typer.secho(f"FAIL  {path} does not exist", fg="red", err=True)
        raise typer.Exit(2)
    load_dotenv(path)   # ANTHROPIC_API_KEY, to describe the proposed environment
    result = envmigrate.plan(path.read_text(),
                             state_environment=State.load(Path(state_path)).environment_id,
                             given_prod_id=prod_environment_id)
    for problem in result.problems:
        typer.secho(f"FAIL  {problem}", fg="red", err=True)
    if result.problems:
        raise typer.Exit(2)
    for note in result.notes:
        typer.secho(f"note  {note}", fg="yellow")
    if not result.needed:
        typer.secho(f"{path} already uses the current names: nothing to migrate", fg="green")
        return
    for change in result.changes:
        typer.echo(f"  {change}")
    if not write:
        typer.secho("\ndry run: nothing changed. Run again with --write.", fg="yellow")
        return

    if result.prod_id_source == "state.json":
        typer.echo(f"\n{envmigrate.PROD.id_var} will be {result.prod_id}, "
                   f"the environment the last sync used:")
        typer.echo(f"  {_describe_environment(result.prod_id)}")
        typer.echo(f"Check that {envmigrate.PROD.key_var} was generated for it.")
        if not typer.confirm("Use this environment for production?", default=False):
            typer.secho("nothing written. Pass --prod-environment-id to choose another.",
                        fg="yellow")
            raise typer.Exit(1)

    backup = path.with_name(path.name + ".bak")
    if backup.exists():
        typer.secho(f"FAIL  {backup} already exists; move it away first", fg="red", err=True)
        raise typer.Exit(2)
    backup.write_text(path.read_text())
    backup.chmod(path.stat().st_mode)
    path.write_text(result.text)
    typer.secho(f"\n{path} migrated; the previous version is {backup}", fg="green")


def _describe_environment(environment_id: str) -> str:
    """An environment's name and creation date, to recognise it by, or why they are unknown."""
    import anthropic

    try:
        env = anthropic.Anthropic().beta.environments.retrieve(environment_id)
    except Exception as exc:  # noqa: BLE001 - shown to the user, who decides
        return f"{environment_id}: could not look it up ({type(exc).__name__}: {exc})"
    archived = ", ARCHIVED" if getattr(env, "archived_at", None) else ""
    return (f"{env.id}: name {getattr(env, 'name', None)!r}, "
            f"created {getattr(env, 'created_at', 'unknown')}{archived}")


@slack_app.command("run")
def slack_run(
    config: str = CONFIG,
    state_path: str = typer.Option(".k8srca/state.json", "--state"),
    db: str = typer.Option(".k8srca/sessions.db", "--db"),
):
    """Run the Slack orchestrator (Socket Mode).

    Needs a worker or poller running separately -- this process drives
    sessions but executes no tools.
    """
    import logging

    from .slack.app import run as run_orchestrator
    from .slack.sessions import SessionStore

    load_dotenv()
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)-5s %(name)s %(message)s")
    cfg = _load(config)
    state = _production_state(cfg, state_path)
    try:
        settings = SlackSettings.from_env()
    except MissingCredential as exc:
        typer.secho(f"FAIL  {exc}", fg="red", err=True)
        raise typer.Exit(2) from exc

    store = SessionStore(Path(db))
    pruned = store.prune_events()
    if pruned:
        typer.echo(f"pruned {pruned} old event ids")
    from . import runtime
    runtime.write(Path(state_path), "slack", state)
    typer.secho(
        f"orchestrator starting: agent={state.agents[cfg.coordinator].id} "
        f"channels={sorted(settings.allowed_channels) or 'ALL'}", fg="cyan")
    try:
        run_orchestrator(cfg, state, settings, store, os.environ.get("K8SRCA_WORKSPACE_ID"))
    except KeyboardInterrupt:
        typer.secho("orchestrator stopped", fg="yellow")


@slack_app.command("check")
def slack_check(
    channel: str = typer.Option(None, "--channel", help="Channel id (default: first of SLACK_ALLOWED_CHANNELS)"),
    listen_seconds: int = typer.Option(45, "--listen", help="Seconds to wait for an inbound event; 0 to skip"),
    post: bool = typer.Option(True, "--post/--no-post", help="Post a test message to the channel"),
):
    """Verify the Slack app is configured correctly, end to end."""
    from slack_sdk import WebClient

    from .slack import check as chk

    load_dotenv()
    try:
        settings = SlackSettings.from_env()
    except MissingCredential as exc:
        typer.secho(f"FAIL  {exc}", fg="red", err=True)
        raise typer.Exit(2) from exc

    channel_id = channel or next(iter(sorted(settings.allowed_channels)), None)
    client = WebClient(token=settings.bot_token)
    failed = False

    def report(label: str, result: chk.CheckResult) -> None:
        nonlocal failed
        mark, colour = ("PASS", "green") if result.ok else ("FAIL", "red")
        typer.secho(f"{mark}  {label:22} {result.detail}", fg=colour)
        failed = failed or not result.ok

    auth, granted = chk.check_auth(client)
    report("bot token", auth)
    if not auth.ok:
        raise typer.Exit(1)
    report("scopes", chk.check_scopes(granted))

    if not channel_id:
        typer.secho("SKIP  channel                 no channel: pass --channel or set SLACK_ALLOWED_CHANNELS",
                    fg="yellow")
    else:
        report("channel membership", chk.check_channel(client, channel_id))
        if post and not failed:
            result, _ = chk.post_test_message(
                client, channel_id,
                ":wave: k8srca connectivity check - if you can see this, the bot token and channel are good.",
            )
            report("send", result)

    if listen_seconds > 0:
        typer.secho(
            f"\n  Listening {listen_seconds}s via Socket Mode. "
            f"Mention the app or post in {channel_id or 'a channel it is in'} now...",
            fg="cyan",
        )
        try:
            events = chk.listen(settings, channel_id, listen_seconds)
        except Exception as exc:  # noqa: BLE001 - surfaced verbatim
            typer.secho(f"FAIL  socket mode           {exc}", fg="red")
            raise typer.Exit(1) from exc
        if events:
            typer.secho(f"PASS  receive                {len(events)} event(s):", fg="green")
            for e in events:
                typer.echo(f"        {e['type']:18} user={e['user']} text={e['text'][:60]!r}")
        else:
            typer.secho(
                "FAIL  receive                socket mode connected but no events arrived.\n"
                "        Check: Event Subscriptions -> app_mention, message.channels, message.im\n"
                "        and that the bot is invited to the channel.",
                fg="red",
            )
            failed = True

    raise typer.Exit(1 if failed else 0)


archive_app = typer.Typer(no_args_is_help=True,
                          help="The shared archive of scenario runs and session workspaces (#71)")
app.add_typer(archive_app, name="archive")


def _archive_settings():
    from .archive import ArchiveError, ArchiveSettings

    load_dotenv()
    try:
        settings = ArchiveSettings.from_env()
    except ArchiveError as exc:
        typer.secho(f"FAIL  {exc}", fg="red", err=True)
        raise typer.Exit(2) from exc
    if settings is None:
        typer.secho("no archive: set K8SRCA_ARCHIVE_DIR and K8SRCA_ARCHIVE_GROUP in .env "
                    "(docs/run-archive.md)", fg="yellow", err=True)
        raise typer.Exit(2)
    return settings


@archive_app.command("push")
def archive_push(
    dry_run: bool = typer.Option(False, "--dry-run", help="Say what would be copied; copy nothing"),
    min_age: int = typer.Option(600, "--min-age",
                                help="Seconds since a run file or workspace last changed "
                                     "before it counts as finished"),
    config_path: str = typer.Option("k8srca.yaml", "--config"),
):
    """Copy finished run files and session workspaces to the archive.

    Only adds: a file already there with the same bytes is skipped, and one with
    different bytes is reported, never overwritten. Hold-out runs and symbolic
    links are refused. Everything created is readable by the archive's group only.
    """
    from .archive import ArchiveError, host_name, push

    settings = _archive_settings()
    cfg = config_mod.load(config_path)
    try:
        report = push(Path(".k8srca"), cfg.sandbox.workspaces_dir(), settings,
                      min_age=min_age, dry_run=dry_run)
    except ArchiveError as exc:
        typer.secho(f"FAIL  {exc}", fg="red", err=True)
        raise typer.Exit(2) from exc
    dest = settings.root / host_name()
    verb = "would copy" if dry_run else "copied"
    typer.echo(f"{verb} {len(report.copied)} files to {dest}; {report.unchanged} already there")
    if report.too_recent:
        typer.echo(f"left for later, changed in the last {min_age}s: "
                   f"{', '.join(report.too_recent)}")
    for line in report.refused:
        typer.secho(f"refused  {line}", fg="yellow")
    for line in report.conflicts:
        typer.secho(f"CONFLICT {line}: the archive holds different bytes; not overwritten",
                    fg="red")
    raise typer.Exit(1 if report.conflicts else 0)


@archive_app.command("status")
def archive_status(config_path: str = typer.Option("k8srca.yaml", "--config")):
    """The archive's settings, whether this user can push, and what each host holds."""
    from .archive import ArchiveError, check_group, host_name

    settings = _archive_settings()
    typer.echo(f"archive  {settings.root}  group {settings.group}  this host {host_name()}")
    failed = False
    try:
        check_group(settings.group)
        typer.secho("ok    you can push", fg="green")
    except ArchiveError as exc:
        typer.secho(f"FAIL  {exc}", fg="red")
        failed = True
    if not settings.root.is_dir():
        typer.secho(f"FAIL  {settings.root} is not a directory: is it mounted?", fg="red")
        raise typer.Exit(1)
    for host in sorted(p for p in settings.root.iterdir() if p.is_dir()):
        runs = len(list((host / "runs").glob("*.jsonl")))
        workspaces = len(list((host / "workspaces").glob("sesn_*")))
        typer.echo(f"  {host.name:20} {runs:5} run files  {workspaces:5} workspaces")
    raise typer.Exit(1 if failed else 0)


if __name__ == "__main__":
    app()
