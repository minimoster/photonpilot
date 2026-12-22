# PhotonPilot CLI and MCP

Install the worker (no solver, database, or model key required):

```sh
python -m pip install -e workers/lumerical
photonpilot-cli preflight --spec spec.json
photonpilot-cli preflight --spec spec.json --mapping mapping.json --source device.fsp --output-dir .
photonpilot-cli gate --result result-with-spec.json
photonpilot-cli optimize --history history.json --budget 3 --seed 42
photonpilot-cli bench --suite mini --out-dir benchmarks/photonbench_mini/results
```

For development without installation, place `workers/lumerical/src` on
`PYTHONPATH` and use `python -m photonpilot_worker.cli`. Gate input is
`{"spec":...,"result":...}`; `--output` creates a new JSON file exclusively.
Optimizer history is an array of width, score and physics status, with width
only suggested against the frozen scientific conditions. Preflight validates
mapping and project layout inputs without loading Lumerical. A mapping used
directly by the CLI may include an explicit source path relative to itself.
No command executes uploaded scripts.

Start the local MCP server with `photonpilot-mcp` or
`python -m photonpilot_worker.mcp_server`. It speaks UTF-8 newline-delimited
[stdio MCP](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports).
No stdout channel other than JSON-RPC is used. It exposes only
`read_simulation_contract`, `preflight_check`, `run_physics_gates`,
`suggest_next_candidates`, and `run_compact_eval`. Tools accept inline typed
data. To allow native preflight, start the server with a reviewed
`--project-root <local-dir>`; project names must be simple filenames in that
directory. This preflight checks existence, mapping and path properties and
never reads project content or invokes the solver. MCP writes no files, does
not start subprocesses, and never returns environment values or credentials.
L1/FDTD live qualification remains separate.

For an explicit offline L1 run, install the physics extra in a dedicated virtual environment. PHOTONPILOT_L1_PYTHON may specify a host-approved interpreter for only the L1 child when the main worker uses a different Python. No model or spec can select arbitrary executables.
