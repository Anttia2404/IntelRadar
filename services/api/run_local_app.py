"""Run the local FastAPI daily app and Next.js UI together in the foreground."""

from __future__ import annotations

import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services" / "api"))

import uvicorn
from intel_radar.local_daily import create_local_daily_app, daily_database_path_from_environment


API_HOST = "127.0.0.1"
API_PORT = 8000
WEB_HOST = "127.0.0.1"
WEB_PORT = 3000


def _require_free_port(host: str, port: int) -> None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind((host, port))
    except OSError as error:
        raise RuntimeError(
            f"127.0.0.1:{port} is already in use; stop the owning app yourself or choose another tool."
        ) from error


def _wait_for_api(server_thread: threading.Thread, server: uvicorn.Server) -> None:
    deadline = time.monotonic() + 10
    health_url = f"http://{API_HOST}:{API_PORT}/health"
    while time.monotonic() < deadline:
        if not server_thread.is_alive() or server.should_exit:
            raise RuntimeError("FastAPI stopped during startup.")
        try:
            with urllib.request.urlopen(health_url, timeout=0.5) as response:
                if response.status == 200:
                    return
        except (OSError, urllib.error.URLError):
            time.sleep(0.1)
    raise RuntimeError("FastAPI did not become ready within 10 seconds.")


def _stop_web(process: subprocess.Popen | None) -> None:
    if process is None or process.poll() is not None:
        return
    if os.name == "nt":
        try:
            process.send_signal(signal.CTRL_BREAK_EVENT)
            process.wait(timeout=8)
            return
        except (OSError, subprocess.TimeoutExpired):
            # This is only the process group started by this launcher.
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
    else:
        process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def main() -> int:
    web_dir = ROOT / "apps" / "web"
    node = shutil.which("node")
    next_cli = web_dir / "node_modules" / "next" / "dist" / "bin" / "next"
    if not node or not next_cli.is_file():
        print("Local web dependencies are missing. Install from apps/web/package-lock.json first.", file=sys.stderr)
        return 2

    if not (web_dir / ".next" / "BUILD_ID").is_file():
        print("Local production build is missing. From apps/web run npm.cmd run build, then retry.", file=sys.stderr)
        return 2

    try:
        _require_free_port(API_HOST, API_PORT)
        _require_free_port(WEB_HOST, WEB_PORT)
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        return 2

    api_app = create_local_daily_app(
        database_path=daily_database_path_from_environment(),
        allowed_web_origin=f"http://{WEB_HOST}:{WEB_PORT}",
        expected_host=f"{API_HOST}:{API_PORT}",
    )
    api_server = uvicorn.Server(
        uvicorn.Config(api_app, host=API_HOST, port=API_PORT, log_level="warning", access_log=False)
    )
    api_thread = threading.Thread(target=api_server.run, name="intel-radar-api", daemon=True)
    web_process: subprocess.Popen | None = None
    try:
        api_thread.start()
        _wait_for_api(api_thread, api_server)
        environment = os.environ.copy()
        environment["NEXT_TELEMETRY_DISABLED"] = "1"
        process_options = {}
        if os.name == "nt":
            process_options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            process_options["start_new_session"] = True
        web_process = subprocess.Popen(
            [node, str(next_cli), "start", "--hostname", WEB_HOST, "--port", str(WEB_PORT)],
            cwd=web_dir,
            env=environment,
            **process_options,
        )
        print(f"Intel Radar is starting at http://{WEB_HOST}:{WEB_PORT}/", flush=True)
        print(f"FastAPI is bound to http://{API_HOST}:{API_PORT}; refresh is manual only.", flush=True)
        print("Press Ctrl+C to stop both processes. No source is fetched at launch.", flush=True)
        while web_process.poll() is None:
            time.sleep(0.25)
        return int(web_process.returncode or 0)
    except KeyboardInterrupt:
        print("Stopping Intel Radar local app.", flush=True)
        return 0
    except OSError as error:
        print(f"Could not start the local web app ({type(error).__name__}).", file=sys.stderr)
        return 2
    finally:
        _stop_web(web_process)
        api_server.should_exit = True
        api_thread.join(timeout=8)


if __name__ == "__main__":
    raise SystemExit(main())
