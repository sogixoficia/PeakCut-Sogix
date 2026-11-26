"""Exercise the TikTok review UI contract and parse the real browser script with Node."""
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
result = subprocess.run(["node", str(root / "tests" / "test_tiktok_compliance_ui.js")],
                        cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace")
print(result.stdout, end="")
print(result.stderr, file=sys.stderr, end="")
sys.exit(result.returncode)
