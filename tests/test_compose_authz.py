"""Authorization wiring in the compose file.

The engine verifies tokens against a key the lab mounts, runs in a named
authorization mode and answers only enumerated browser origins. Each of the
three is a value on one service that has to agree with something else in the
same file, which is what these assertions pin.
"""

import pathlib
import re

LAB_DIR = pathlib.Path(__file__).resolve().parents[1]
COMPOSE = (LAB_DIR / "docker-compose.yml").read_text()
PORT_VAR = r"\$\{(LAB_[A-Z]+_PORT):\?[^}]*\}"

# src/config.ts rejects anything else at load, naming the accepted values.
AUTHZ_MODES = ("enforce", "permissive", "disabled")


def _service(name):
    """Return the lines of one compose service, its `<name>:` header excluded."""
    lines = COMPOSE.splitlines()
    start = lines.index(f"  {name}:")
    block = []
    for line in lines[start + 1 :]:
        if line.strip() and not line.startswith("    "):
            break
        block.append(line)
    assert block, f"service {name} is empty"
    return block


def _env(block, key):
    """Return an environment value, from either the list or the mapping form."""
    for line in block:
        match = re.match(rf"\s*-?\s*{re.escape(key)}\s*[:=]\s*(.*)", line)
        if match:
            return match.group(1).strip().strip('"')
    raise AssertionError(f"{key} is not set on this service")


def _host_ports(block):
    """The port variables a service publishes on, e.g. `LAB_WEB_PORT`."""
    return [var for line in block for var in re.findall(rf'- "{PORT_VAR}:\d+"', line)]


def _published_ports():
    return set(re.findall(rf'^\s*- "{PORT_VAR}:\d+"', COMPOSE, re.MULTILINE))


def test_engine_mounts_the_key_it_verifies_against():
    """NEOPS_JWT_PUBLIC_KEY_PATH names a path the engine service mounts."""
    engine = _service("workflow_engine")
    key_path = _env(engine, "NEOPS_JWT_PUBLIC_KEY_PATH")
    mounts = [line for line in engine if line.strip().endswith(f":{key_path}:ro")]
    assert mounts, f"no read-only mount targets {key_path}"


def test_engine_authz_mode_is_one_the_engine_accepts():
    assert _env(_service("workflow_engine"), "NEOPS_AUTHZ_MODE") in AUTHZ_MODES


def test_cors_origins_name_published_ports():
    """Each allowed origin points at a port this compose file publishes.

    The browser reaches the engine from the web client, so
    an origin naming a port no service publishes can never be an origin the
    engine is called from.
    """
    published = _published_ports()
    origins = _env(_service("workflow_engine"), "NEOPS_CORS_ORIGINS").split(",")
    assert origins
    for origin in origins:
        match = re.fullmatch(rf"http://localhost:{PORT_VAR}", origin)
        assert match, f"{origin} names no published port variable"
        assert match.group(1) in published, f"{origin} names {match.group(1)}, which no service publishes"


def test_web_client_calls_the_engine_this_lab_publishes():
    """The web client's Workflow Manager calls the engine from the browser, so
    its address is the host port the engine service publishes on."""
    url = _env(_service("web_client"), "FRONTEND_WORKFLOW_ENGINE_URL")
    match = re.fullmatch(rf"http://localhost:{PORT_VAR}", url)
    assert match, f"{url} names no published port variable"
    assert match.group(1) in _host_ports(_service("workflow_engine")), f"workflow_engine publishes no {match.group(1)}"


def test_engine_answers_the_web_client_origin():
    """Those calls carry the web client's origin, and the engine answers only
    the origins NEOPS_CORS_ORIGINS lists."""
    origins = _env(_service("workflow_engine"), "NEOPS_CORS_ORIGINS").split(",")
    web_ports = _host_ports(_service("web_client"))
    assert web_ports, "web_client publishes no port"
    allowed = [var for origin in origins for var in re.findall(rf"^http://localhost:{PORT_VAR}$", origin)]
    assert web_ports[0] in allowed, f"NEOPS_CORS_ORIGINS lists no origin on {web_ports[0]}"
