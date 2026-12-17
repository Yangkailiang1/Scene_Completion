"""Build a local-only handoff of the same RR CLI, contract, skill and synthetic examples."""

from argparse import ArgumentParser
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
SKILL = "rr-exception-completion"
ENGINE = Path("src/scene_completion/workflow/rr_single")


def build(target: Path) -> None:
    # Do not traverse a workspace or include a customer's inputs, settings or run logs.
    files = {
        "SKILL.md": f".opencode/skills/{SKILL}/SKILL.md",
        "客户试跑提示词.md": "docs/reference/rr-agent-pilot.md",
        "references/rr-single-v2.md": "docs/reference/rr-single-v2.md",
        "references/rr-single-v2.schema.json": ENGINE / "schemas/rr-single-v2.schema.json",
    }
    runtime = [
        Path("tools/rr_single_pipeline.py"),
        Path("src/scene_completion/__init__.py"),
        ENGINE.parent / "__init__.py",
        *(
            ENGINE / f"{name}.py"
            for name in (
                "__init__",
                "food_demo",
                "llm_helper",
                "rr_v2",
                "stages",
                "trace",
                "validate",
            )
        ),
        *(ENGINE / f"schemas/rr-single-v{version}.schema.json" for version in (1, 2)),
    ]
    files.update({p.as_posix(): p for p in runtime})
    examples = ROOT / "examples/rr-single-v2"
    for sample in ("blog", "food"):
        for pattern in (
            "project.json",
            "specs/RR.md",
            "cases/*/case.json",
            "cases/*/existing.json",
        ):
            for path in sorted((examples / sample).glob(pattern)):
                files["references/examples/" + path.relative_to(examples).as_posix()] = path
    target.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(target, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr(f"{SKILL}/RULE_ONLY", "Offline rule engine only.\n")
        dependency = next(
            line
            for line in (ROOT / "requirements-windows.lock")
            .read_text(encoding="utf-8")
            .splitlines()
            if line.startswith("jsonschema==")
        )
        archive.writestr(f"{SKILL}/requirements.txt", dependency + "\n")
        for dest, src in files.items():
            archive.write(ROOT / src, f"{SKILL}/{dest}")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("zipfile", type=Path)
    build(parser.parse_args().zipfile)
