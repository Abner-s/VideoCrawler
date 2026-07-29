"""抖音 a_bogus 签名 - 直接调用 Node.js"""
import json
import os
import shutil
import subprocess
from pathlib import Path

_JS_FILE = Path(__file__).parent / "douyin.js"
_JS_CODE = _JS_FILE.read_text(encoding="utf-8-sig")

_NODE_EXE = r"C:\Program Files\nodejs\node.exe"
if not Path(_NODE_EXE).exists():
    _NODE_EXE = shutil.which("node") or shutil.which("node.exe") or "node"


def get_a_bogus(params_str: str, user_agent: str) -> str:
    """调用 Node.js 计算 a_bogus"""
    params_json = json.dumps(params_str)
    ua_json = json.dumps(user_agent)
    script = (
        _JS_CODE + "\n"
        + "process.stdout.write(sign_datail(" + params_json + ", " + ua_json + "));"
    )
    result = subprocess.run(
        [_NODE_EXE, "-e", script],
        capture_output=True,
        encoding="utf-8",
        timeout=30,
        env={**os.environ, "PYTHONUTF8": "1"},
    )
    if result.returncode != 0:
        raise RuntimeError(f"a_bogus signing failed: {result.stderr}")
    return result.stdout.strip().split("\n")[-1].strip()
