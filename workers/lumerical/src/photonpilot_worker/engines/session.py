import importlib
import json
import os
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

HOSTS = {".fsp": "FDTD", ".lms": "MODE", ".ldev": "DEVICE", ".icp": "INTERCONNECT"}
ENGINES = {"fdtd": "FDTD", "mode_fde": "MODE", "mode_eme": "MODE",
           "mode_varfdtd": "MODE", "heat": "DEVICE", "interconnect": "INTERCONNECT"}


def load_api():
    path = os.getenv("LUMERICAL_PYTHON_PATH")
    if path and path not in sys.path:
        sys.path.insert(0, path)
    for name in ("ansys.lumerical.core", "lumapi"):
        try:
            return importlib.import_module(name)
        except (ImportError, OSError):
            continue
    raise ImportError("lumerical_unavailable")


@contextmanager
def session(host, project=None, api=None, *, edit=True):
    if host not in HOSTS.values() or (project and HOSTS.get(Path(project).suffix.lower()) != host):
        raise ValueError("Invalid host or project extension")
    app = getattr(api if api is not None else load_api(), host)(hide=True)
    try:
        if project:
            app.load(str(Path(project).resolve()))
        if edit:
            app.switchtolayout()
        yield app
    finally:
        app.close()


def isolated(module, argument, timeout):
    from ..worker import solver_environment, terminate_tree

    process = subprocess.Popen(
        [sys.executable, "-m", __package__ + "." + module, argument],
        env=solver_environment(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=os.name != "nt",
    )
    try:
        output, _ = process.communicate(timeout=timeout)
        if process.returncode:
            raise ValueError
        return json.loads(output.splitlines()[-1])
    except BaseException:
        terminate_tree(process)
        raise
    finally:
        process.stdout.close()


def _probe(host, api=None):
    try:
        if api is None:
            api = load_api()
        if not callable(getattr(api, host, None)):
            return "missing_constructor"
        with session(host, api=api, edit=False):
            return "opened"
    except ImportError:
        return "lumerical_unavailable"
    except Exception:
        return "open_failed"


def probe_capabilities(api=None, timeout=20):
    hosts = {}
    for host in HOSTS.values():
        try:
            hosts[host] = _probe(host, api) if api is not None else isolated("session", host, timeout)
        except subprocess.TimeoutExpired:
            hosts[host] = "timeout"
        except (ValueError, OSError, IndexError):
            hosts[host] = "probe_failed"
    return {"hosts": hosts, "engines": [e for e, h in ENGINES.items() if hosts[h] == "opened"]}


if __name__ == "__main__":
    print(json.dumps(_probe(sys.argv[1])))
