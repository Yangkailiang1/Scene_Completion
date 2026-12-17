"""The customer ZIP must run outside the checkout without the web or model stack."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile


def test_rr_customer_handoff(tmp_path):
    root = Path(__file__).resolve().parents[2]
    target = tmp_path / "offline.zip"
    subprocess.run(
        [sys.executable, root / "tools/package_rr_skill.py", target], check=True, cwd=tmp_path
    )
    with ZipFile(target) as package:
        package.extractall(tmp_path)
    skill = tmp_path / "rr-exception-completion"
    assert (skill / "SKILL.md").is_file() and (skill / "客户试跑提示词.md").is_file()
    assert not (skill / "src/scene_completion/models").exists()

    def cli(command, project, case, *extra, ok=True):
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "-X",
                "utf8",
                "tools/rr_single_pipeline.py",
                command,
                "--input-dir",
                f"references/examples/{project}",
                "--case",
                case,
                "--out-dir",
                "pilot",
                *extra,
            ],
            cwd=skill,
            capture_output=True,
            encoding="utf-8",
        )
        if ok:
            assert result.returncode == 0, result.stderr
        else:
            assert result.returncode == 2 and "客户试跑包" in result.stderr

    for project, case, count in [("blog", "BLOG-AUTO", 3), ("food", "UC-ORDER-PAY", 10)]:
        cli("run", project, case, "--mode", "rule-only", "--g-only")
        output = skill / "pilot" / case
        g = output / "06-generated.json"
        assert len(json.loads(g.read_bytes())["scenarios"]) == count
        assert json.loads((output / "run-meta.json").read_bytes())["model_calls"] == 0
        assert not (output / "07-diff.json").exists()
        if project == "food":
            before = hashlib.sha256(g.read_bytes()).hexdigest()
            cli("diff", project, case, "--mode", "rule-only")
            assert json.loads((output / "07-diff.json").read_bytes())["generated_sha256"] == before
            assert hashlib.sha256(g.read_bytes()).hexdigest() == before
    cli("run", "blog", "BLOG-UNKNOWN", "--mode", "ecnu-max", ok=False)
