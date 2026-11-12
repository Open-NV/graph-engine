"""Explicit, runner-owned local Docker targets. No existing database bindings."""

import json
import os
import re
import secrets
import shutil
import subprocess
import time
import uuid

from .project_files import ProjectError

NEO4J_IMAGE = "neo4j:5.26.33-community@sha256:013031293100c2f74343d1e7099989dabfd73e9ae074676d1d10c493b705fc08"
OWNER_LABEL = "io.opennv.graph-engine.test-owner"


def fault(code, message):
    raise ProjectError(code, message, "neo4j-test")


def driver_api():
    try:
        import neo4j
    except ModuleNotFoundError:
        fault("NEO4J_EXTRA_REQUIRED", "Install the checkout with .[neo4j] to run database tests")
    return neo4j


class DisposableNeo4j:
    """Own one fresh Community container, including cleanup after setup/body failures."""

    def __init__(self):
        self.name = "graph-engine-test-" + uuid.uuid4().hex
        self._owner = secrets.token_hex(32)
        self._host = None
        self._docker = None
        self.driver = None
        self.active = False
        self._created = False
        self.versions = {}

    def _command(self, args, *, timeout=30, environment=None, missing_ok=False):
        env = {
            k: v
            for k, v in os.environ.items()
            if k not in {"DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"}
        }
        env.update(environment or {})
        command = [self._docker]
        if self._host:
            command += ["--host", self._host]
        try:
            result = subprocess.run(command + args, capture_output=True, timeout=timeout, env=env)
        except (OSError, subprocess.TimeoutExpired):
            fault("NEO4J_DOCKER_FAILED", "Docker operation failed or timed out; output suppressed")
        if result.returncode:
            if missing_ok and b"no such" in result.stderr.lower():
                return None
            fault("NEO4J_DOCKER_FAILED", "Docker operation failed; output suppressed")
        if len(result.stdout) > 64 * 1024:
            fault("NEO4J_DOCKER_FAILED", "Docker metadata exceeds its bounded response budget")
        return result.stdout.decode("utf-8").strip()

    def __enter__(self):
        if os.environ.get("GRAPH_ENGINE_RUNTIME") == "production":
            fault("NEO4J_TARGET_FORBIDDEN", "Disposable targets require the local runtime")
        api = driver_api()
        self._docker = shutil.which("docker")
        if not self._docker:
            fault("NEO4J_DOCKER_REQUIRED", "A running local Docker engine is required")
        try:
            host = json.loads(
                self._command(["context", "inspect", "--format", "{{json .Endpoints.docker.Host}}"])
            )
            if not isinstance(host, str) or not host.startswith("unix:///") or len(host) > 1024:
                fault(
                    "NEO4J_TARGET_FORBIDDEN", "Only a local Unix-socket Docker engine is supported"
                )
            self._host = host
            # Name/owner are known before create, so an uncertain create result can be cleaned up.
            self._created = True
            # neo4j-admin parses the initial password as a positional CLI argument.
            password = "ge_" + secrets.token_urlsafe(32)
            identifier = self._command(
                [
                    "create",
                    "--pull=missing",
                    "--name",
                    self.name,
                    "--label",
                    OWNER_LABEL + "=" + self._owner,
                    "--publish",
                    "127.0.0.1::7687",
                    "--memory",
                    "1g",
                    "--cpus",
                    "2",
                    "--tmpfs",
                    "/data:rw",
                    "--tmpfs",
                    "/logs:rw",
                    "--env",
                    "NEO4J_AUTH",
                    "--env",
                    "NEO4J_server_http_enabled=false",
                    "--env",
                    "NEO4J_server_https_enabled=false",
                    "--env",
                    "NEO4J_server_memory_heap_initial__size=128m",
                    "--env",
                    "NEO4J_server_memory_heap_max__size=256m",
                    "--env",
                    "NEO4J_server_memory_pagecache_size=128m",
                    "--env",
                    "NEO4J_dbms_usage__report_enabled=false",
                    NEO4J_IMAGE,
                ],
                timeout=240,
                environment={"NEO4J_AUTH": "neo4j/" + password},
            )
            if not re.fullmatch(r"[a-f0-9]{64}", identifier):
                fault("NEO4J_DOCKER_FAILED", "Docker did not return a container identifier")
            self._command(["start", self.name])
            ports = json.loads(
                self._command(
                    [
                        "inspect",
                        "--format",
                        '{{json (index .NetworkSettings.Ports "7687/tcp")}}',
                        self.name,
                    ]
                )
            )
            if (
                not isinstance(ports, list)
                or len(ports) != 1
                or ports[0].get("HostIp") != "127.0.0.1"
                or not str(ports[0].get("HostPort", "")).isdigit()
                or not 1 <= int(ports[0]["HostPort"]) <= 65535
            ):
                fault(
                    "NEO4J_TARGET_FORBIDDEN", "Test Bolt port must be bound only to IPv4 loopback"
                )
            self.driver = api.GraphDatabase.driver(
                "bolt://127.0.0.1:" + ports[0]["HostPort"],
                auth=("neo4j", password),
                connection_timeout=3,
                max_transaction_retry_time=5,
                max_connection_pool_size=2,
                telemetry_disabled=True,
                notifications_min_severity="OFF",
            )
            deadline = time.monotonic() + 90
            while True:
                try:
                    self.driver.verify_connectivity()
                    break
                except api.exceptions.ServiceUnavailable:
                    state = json.loads(
                        self._command(["inspect", "--format", "{{json .State}}", self.name])
                    )
                    if state.get("Status") in {"exited", "dead"}:
                        fault(
                            "NEO4J_START_FAILED",
                            f"Disposable Neo4j exited before readiness (exit={state.get('ExitCode')}, oom={state.get('OOMKilled')})",
                        )
                    if time.monotonic() >= deadline:
                        fault("NEO4J_START_FAILED", "Disposable Neo4j did not become ready")
                    time.sleep(0.5)
            with self.driver.session(database="neo4j") as session:
                component = session.run(
                    "CALL dbms.components() YIELD versions, edition RETURN versions[0] AS version, edition"
                ).single(strict=True)
            if component["version"] != "5.26.33" or component["edition"] != "community":
                fault(
                    "NEO4J_VERSION_UNSUPPORTED",
                    "Expected the pinned Neo4j 5.26.33 Community target",
                )
            self.versions = {
                "image": NEO4J_IMAGE,
                "server": component["version"],
                "edition": component["edition"],
                "driver": api.__version__,
            }
            self.active = True
            return self
        except BaseException:
            self.close()
            raise

    def close(self):
        self.active = False
        try:
            if self.driver:
                self.driver.close()
                self.driver = None
        finally:
            if self._created:
                labels = self._command(
                    ["inspect", "--format", "{{json .Config.Labels}}", self.name], missing_ok=True
                )
                if labels is not None:
                    if json.loads(labels).get(OWNER_LABEL) != self._owner:
                        fault(
                            "NEO4J_CLEANUP_FAILED", "Container ownership differs; cleanup refused"
                        )
                    self._command(["rm", "--force", "--volumes", self.name])
                self._created = False

    def __exit__(self, exc_type, exc, traceback):
        self.close()
