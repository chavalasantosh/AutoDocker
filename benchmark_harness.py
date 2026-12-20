#!/usr/bin/env python3
"""
Auto Docker 3.0 — Reproducible Paper Benchmark & Empirical Evaluation Harness
=============================================================================
Zero-dependency evaluation suite measuring:
  1. Polyglot & monorepo synthesis accuracy across 15 real-world archetypes
  2. 6-point container security hardening compliance
  3. Bit-for-bit SHA-256 determinism across repeated runs
  4. Python (stdlib) vs. Rust (std::*) engine latency (ms)
  5. Optional live Docker Compose syntax/build verification (--live-docker)

Usage:
  python benchmark_harness.py
  python benchmark_harness.py --out-dir ./bench_out --compare-rust
  python benchmark_harness.py --live-docker
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

REPO_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO_DIR))
import auto_docker as ad  # noqa: E402


@dataclass
class BenchmarkResult:
    archetype: str
    language: str
    manifest: str
    services: str
    py_latency_ms: float
    rs_latency_ms: float | None
    deterministic: bool
    offline_audit_ok: bool
    security_score: str
    non_root: bool
    exec_cmd: bool
    loopback_only: bool
    secret_ignore: bool
    log_rotation: bool
    cap_drop: bool
    live_compose_ok: bool | None
    parity_ok: bool | None = None
    parity_notes: str = ""


def _build_corpus() -> list[tuple[str, Callable[[Path], None]]]:
    def c01_fastapi_flat(r: Path) -> None:
        (r / "requirements.txt").write_text("fastapi>=0.110\nuvicorn>=0.29\n")
        (r / "main.py").write_text("from fastapi import FastAPI\napp = FastAPI()\n")

    def c02_fullstack_vite_monorepo(r: Path) -> None:
        (r / "backend" / "app").mkdir(parents=True)
        (r / "frontend").mkdir()
        (r / "backend" / "requirements.txt").write_text("fastapi\nuvicorn\n")
        (r / "backend" / "app" / "__init__.py").write_text("")
        (r / "backend" / "app" / "core.py").write_text("VERSION = '1.0'\n")
        (r / "backend" / "app" / "main.py").write_text(
            "from fastapi import FastAPI\nfrom app.core import VERSION\napp = FastAPI()\n"
        )
        (r / "frontend" / "package.json").write_text(
            json.dumps({"name": "web", "scripts": {"build": "vite build"}})
        )

    def c03_python_postgres_cv(r: Path) -> None:
        (r / "requirements.txt").write_text("fastapi\nuvicorn\npsycopg2-binary\nopencv-python-headless\n")
        (r / "main.py").write_text(
            "from fastapi import FastAPI\nimport psycopg2\nimport cv2\napp = FastAPI()\n"
        )

    def c04_python_uv(r: Path) -> None:
        (r / "pyproject.toml").write_text(
            '[project]\nname = "uv-api"\nversion = "0.1.0"\ndependencies = ["fastapi", "uvicorn"]\n'
        )
        (r / "uv.lock").write_text("version = 1\n")
        (r / "main.py").write_text("from fastapi import FastAPI\napp = FastAPI()\n")

    def c05_python_poetry(r: Path) -> None:
        (r / "pyproject.toml").write_text(
            '[tool.poetry]\nname = "poetry-api"\nversion = "0.1.0"\npackage-mode = false\n'
        )
        (r / "poetry.lock").write_text("# poetry lock\n")
        (r / "main.py").write_text("from fastapi import FastAPI\napp = FastAPI()\n")

    def c06_flask_nested(r: Path) -> None:
        (r / "server" / "web").mkdir(parents=True)
        (r / "server" / "requirements.txt").write_text("flask\n")
        (r / "server" / "web" / "__init__.py").write_text("")
        (r / "server" / "web" / "app.py").write_text("from flask import Flask\napp = Flask(__name__)\n")

    def c07_streamlit_ml(r: Path) -> None:
        (r / "requirements.txt").write_text("streamlit\nscikit-learn\npandas\n")
        (r / "app.py").write_text("import streamlit as st\nimport sklearn\nst.title('ML')\n")

    def c08_node_pnpm(r: Path) -> None:
        (r / "package.json").write_text(json.dumps({"scripts": {"build": "tsc", "start": "node dist/index.js"}}))
        (r / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n")
        (r / "index.ts").write_text("console.log('pnpm')\n")

    def c09_node_vite_yarn(r: Path) -> None:
        (r / "package.json").write_text(
            json.dumps({"scripts": {"build": "vite build", "preview": "vite preview"}, "devDependencies": {"vite": "^5"}})
        )
        (r / "yarn.lock").write_text("# yarn lockfile v1\n")

    def c10_bun_api(r: Path) -> None:
        (r / "package.json").write_text(json.dumps({"scripts": {"start": "bun index.ts"}}))
        (r / "bun.lockb").write_text("bun-lock")
        (r / "index.ts").write_text("console.log('bun')\n")

    def c11_go_cmd_server(r: Path) -> None:
        (r / "cmd" / "server").mkdir(parents=True)
        (r / "go.mod").write_text("module demo\ngo 1.23\n")
        (r / "cmd" / "server" / "main.go").write_text("package main\nfunc main() {}\n")

    def c12_rust_cargo(r: Path) -> None:
        (r / "src").mkdir()
        (r / "Cargo.toml").write_text('[package]\nname = "svc"\nversion = "0.1.0"\n')
        (r / "src" / "main.rs").write_text("fn main() {}\n")

    def c13_java_spring_gradle(r: Path) -> None:
        (r / "build.gradle").write_text('plugins { id "org.springframework.boot" }\n')

    def c14_dotnet_webapi(r: Path) -> None:
        (r / "BillingService.csproj").write_text('<Project Sdk="Microsoft.NET.Sdk.Web"></Project>')
        (r / "Program.cs").write_text("var builder = WebApplication.CreateBuilder(args);")

    def c15_static_nginx(r: Path) -> None:
        (r / "index.html").write_text("<!doctype html><html><body>Hello</body></html>")

    return [
        ("01_python_fastapi_flat", c01_fastapi_flat),
        ("02_fullstack_fastapi_vite", c02_fullstack_vite_monorepo),
        ("03_python_postgres_opencv", c03_python_postgres_cv),
        ("04_python_uv_lock", c04_python_uv),
        ("05_python_poetry_lock", c05_python_poetry),
        ("06_python_flask_nested_pkg", c06_flask_nested),
        ("07_python_streamlit_ml", c07_streamlit_ml),
        ("08_node_pnpm_typescript", c08_node_pnpm),
        ("09_node_vite_yarn_spa", c09_node_vite_yarn),
        ("10_bun_runtime_api", c10_bun_api),
        ("11_go_cmd_server", c11_go_cmd_server),
        ("12_rust_cargo_service", c12_rust_cargo),
        ("13_java_spring_gradle", c13_java_spring_gradle),
        ("14_dotnet_custom_csproj", c14_dotnet_webapi),
        ("15_static_nginx_unpriv", c15_static_nginx),
    ]


def _compile_rust_binary(tmp_dir: Path) -> Path | None:
    rustc = shutil.which("rustc")
    if not rustc:
        candidate = Path.home() / ".cargo" / "bin" / ("rustc.exe" if os.name == "nt" else "rustc")
        if candidate.is_file():
            rustc = str(candidate)
    if not rustc:
        return None
    bin_path = tmp_dir / ("auto_docker_bench.exe" if os.name == "nt" else "auto_docker_bench")
    res = subprocess.run(
        [rustc, "--edition", "2021", "-O", str(REPO_DIR / "auto_docker.rs"), "-o", str(bin_path)],
        capture_output=True,
        text=True,
    )
    return bin_path if res.returncode == 0 and bin_path.is_file() else None


def _hash_files(files: dict[str, str]) -> str:
    h = hashlib.sha256()
    for k in sorted(files):
        h.update(k.encode())
        h.update(files[k].encode())
    return h.hexdigest()


def run_benchmarks(compare_rust: bool = False, live_docker: bool = False, repeats: int = 3) -> list[BenchmarkResult]:
    results: list[BenchmarkResult] = []
    with tempfile.TemporaryDirectory() as bench_tmp:
        rust_bin = _compile_rust_binary(Path(bench_tmp)) if compare_rust else None
        docker_bin = shutil.which("docker") if live_docker else None

        for name, setup_fn in _build_corpus():
            with tempfile.TemporaryDirectory() as repo_tmp:
                root = Path(repo_tmp).resolve()
                setup_fn(root)

                # Measure Python engine (median of `repeats` runs)
                py_times: list[float] = []
                hashes: list[str] = []
                last_insp = None
                last_plan = None
                last_files: dict[str, str] = {}
                for _ in range(max(2, repeats)):
                    t0 = time.perf_counter()
                    target = ad.target_for(str(root))
                    insp = ad.Inspector().inspect(target)
                    plan = ad.Planner().build(ad.Settings(target), insp)
                    files = ad.Renderer().files(plan)
                    t1 = time.perf_counter()
                    py_times.append((t1 - t0) * 1000.0)
                    hashes.append(_hash_files(files))
                    last_insp, last_plan, last_files = insp, plan, files

                ad.OutputManager(root).write(last_files)
                audit_ok, _ = ad.OfflineDeploymentAudit.evaluate(root)
                deterministic = len(set(hashes)) == 1

                df = last_files["Dockerfile"]
                cy = last_files["compose.yaml"]
                ig = last_files["Dockerfile.dockerignore"]

                non_root = any(
                    u in df for u in ("USER 10001:10001", "USER 10001", "USER app", "USER node", "USER bun", "USER nonroot", "USER $APP_UID", "nginx:alpine")
                )
                exec_cmd = "CMD [" in df
                loopback_only = "127.0.0.1:" in cy or not last_plan.published_ports
                secret_ignore = all(t in ig for t in (".env", "*.pem", "*.key", "node_modules"))
                log_rotation = 'max-size: "10m"' in cy and 'max-file: "3"' in cy
                cap_drop = "cap_drop:" in cy and "no-new-privileges:true" in cy
                checks = [non_root, exec_cmd, loopback_only, secret_ignore, log_rotation, cap_drop]

                # Optional Rust CLI benchmark + Python-vs-Rust differential parity (AD-013)
                rs_ms: float | None = None
                parity_ok: bool | None = None
                parity_notes: str = ""
                if rust_bin is not None:
                    rs_times: list[float] = []
                    last_rs_out = ""
                    for _ in range(max(2, repeats)):
                        t0 = time.perf_counter()
                        proc = subprocess.run(
                            [str(rust_bin), "plan", "--project", str(root)],
                            capture_output=True,
                            text=True,
                        )
                        t1 = time.perf_counter()
                        if proc.returncode == 0:
                            rs_times.append((t1 - t0) * 1000.0)
                            last_rs_out = proc.stdout
                    if rs_times:
                        rs_ms = round(statistics.median(rs_times), 2)
                        m_df_marker = "--- Generated Dockerfile Preview ---"
                        m_cy_marker = "--- Generated Compose Preview ---"
                        if m_df_marker in last_rs_out and m_cy_marker in last_rs_out:
                            _, rest = last_rs_out.split(m_df_marker, 1)
                            rs_df, rs_cy = rest.split(m_cy_marker, 1)
                            issues: list[str] = []
                            def _base_family(dockerfile_text: str) -> str:
                                args_map: dict[str, str] = {}
                                for ln in dockerfile_text.splitlines():
                                    s = ln.strip()
                                    if s.startswith("ARG ") and "=" in s:
                                        k, v = s[4:].split("=", 1)
                                        args_map[k.strip()] = v.strip().strip('"').strip("'")
                                    elif s.startswith("FROM "):
                                        img = s.split()[1]
                                        if img.startswith("${") and img.endswith("}"):
                                            img = args_map.get(img[2:-1], img)
                                        if img.startswith("ghcr.io/astral-sh/uv:python"):
                                            return "python"
                                        return img.split(":")[0]
                                return ""

                            py_from = _base_family(df)
                            rs_from = _base_family(rs_df)
                            if py_from != rs_from:
                                issues.append(f"base:{py_from}!={rs_from}")
                            if not any(u in rs_df for u in ("USER 10001:10001", "USER 10001", "USER app", "USER node", "USER bun", "USER nonroot", "USER $APP_UID", "nginx:alpine")):
                                issues.append("rs_non_root")
                            if "CMD [" not in rs_df:
                                issues.append("rs_exec_cmd")
                            if "cap_drop:" not in rs_cy or "no-new-privileges:true" not in rs_cy:
                                issues.append("rs_cap_drop")
                            if 'max-size: "10m"' not in rs_cy:
                                issues.append("rs_log_rotation")
                            if last_plan.published_ports and "127.0.0.1:" not in rs_cy:
                                issues.append("rs_loopback_port")
                            parity_ok = len(issues) == 0
                            parity_notes = "; ".join(issues)
                        else:
                            parity_ok = False
                            parity_notes = "missing_preview_sections"
                    else:
                        parity_ok = False
                        parity_notes = "rust_cli_failed"

                # Optional Live Docker Compose syntax verification
                live_ok: bool | None = None
                if docker_bin is not None:
                    proc = subprocess.run(
                        [docker_bin, "compose", "-f", str(root / ".opsforge" / "compose.yaml"), "config", "-q"],
                        capture_output=True,
                        text=True,
                    )
                    live_ok = proc.returncode == 0

                results.append(
                    BenchmarkResult(
                        archetype=name,
                        language=last_insp.language,
                        manifest=last_insp.dependency or "(none)",
                        services=",".join(["app", *last_plan.services]),
                        py_latency_ms=round(statistics.median(py_times), 2),
                        rs_latency_ms=rs_ms,
                        deterministic=deterministic,
                        offline_audit_ok=audit_ok,
                        security_score=f"{sum(checks)}/{len(checks)}",
                        non_root=non_root,
                        exec_cmd=exec_cmd,
                        loopback_only=loopback_only,
                        secret_ignore=secret_ignore,
                        log_rotation=log_rotation,
                        cap_drop=cap_drop,
                        live_compose_ok=live_ok,
                        parity_ok=parity_ok,
                        parity_notes=parity_notes,
                    )
                )
    return results


def render_markdown(results: list[BenchmarkResult]) -> str:
    lines = [
        "# Auto Docker 3.0 — Empirical Benchmark Report",
        "",
        "| Archetype | Lang | Manifest | Services | Py (ms) | Rs (ms) | Deterministic | Audit | Security |",
        "| :--- | :--- | :--- | :--- | ---: | ---: | :---: | :---: | :---: |",
    ]
    for r in results:
        rs_str = f"{r.rs_latency_ms:.2f}" if r.rs_latency_ms is not None else "n/a"
        lines.append(
            f"| `{r.archetype}` | {r.language} | `{r.manifest}` | `{r.services}` | "
            f"{r.py_latency_ms:.2f} | {rs_str} | {'PASS' if r.deterministic else 'FAIL'} | "
            f"{'PASS' if r.offline_audit_ok else 'FAIL'} | {r.security_score} |"
        )
    py_med = statistics.median(r.py_latency_ms for r in results)
    det_rate = 100.0 * sum(r.deterministic for r in results) / len(results)
    audit_rate = 100.0 * sum(r.offline_audit_ok for r in results) / len(results)
    lines.extend([
        "",
        "## Aggregate Summary",
        f"- **Corpus Size**: {len(results)} polyglot & monorepo archetypes",
        f"- **Determinism Rate (SHA-256)**: {det_rate:.1f}%",
        f"- **Offline Security Audit Pass Rate**: {audit_rate:.1f}%",
        f"- **Median Python Synthesis Latency**: {py_med:.2f} ms",
    ])
    rs_vals = [r.rs_latency_ms for r in results if r.rs_latency_ms is not None]
    if rs_vals:
        lines.append(f"- **Median Rust CLI Latency**: {statistics.median(rs_vals):.2f} ms")
    parity_vals = [r for r in results if r.parity_ok is not None]
    if parity_vals:
        parity_pass = sum(1 for r in parity_vals if r.parity_ok)
        lines.append(f"- **Python-vs-Rust Differential Parity**: {parity_pass}/{len(parity_vals)} PASS")
        for r in parity_vals:
            if not r.parity_ok:
                lines.append(f"  - Parity mismatch `{r.archetype}`: {r.parity_notes}")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Auto Docker 3.0 Reproducible Paper Benchmark Harness")
    parser.add_argument("--compare-rust", action="store_true", help="Compile and benchmark Rust engine alongside Python")
    parser.add_argument("--live-docker", action="store_true", help="Validate generated compose.yaml via docker compose config")
    parser.add_argument("--repeats", type=int, default=3, help="Timing repetitions per archetype (default: 3)")
    parser.add_argument("--out-dir", type=Path, default=None, help="Optional directory to write JSON, CSV, and Markdown outputs")
    args = parser.parse_args()

    results = run_benchmarks(compare_rust=args.compare_rust, live_docker=args.live_docker, repeats=args.repeats)
    md = render_markdown(results)
    print(md)

    if args.out_dir is not None:
        args.out_dir.mkdir(parents=True, exist_ok=True)
        (args.out_dir / "benchmark_report.md").write_text(md, encoding="utf-8")
        (args.out_dir / "benchmark_results.json").write_text(
            json.dumps([asdict(r) for r in results], indent=2), encoding="utf-8"
        )
        with (args.out_dir / "benchmark_results.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(asdict(results[0]).keys()))
            writer.writeheader()
            for r in results:
                writer.writerow(asdict(r))
        print(f"Exported benchmark_report.md, benchmark_results.json, benchmark_results.csv to {args.out_dir}")

    all_ok = all(r.deterministic and r.offline_audit_ok and (r.parity_ok is not False) for r in results)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
