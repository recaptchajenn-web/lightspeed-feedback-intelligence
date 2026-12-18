"""Run the whole offline project in order: validation, pipeline and EDA, AI cache replay, reports, notebook.

Usage:
    python run_all.py                 # all five steps
    python run_all.py --with-audit    # also write the event-level private audit exports
    python run_all.py --skip-notebook

This script only calls the existing entry points in order. It makes no API calls and needs no
API key: GenAI results are rebuilt from the saved cache in private_ai_v4/. Live AI runs stay a
separate, approval-gated workflow (see "Authorized full workflow" in the README).
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def steps(with_audit, skip_notebook):
    plan = [
        ("Validation checks", ["validate.py"]),
        ("Pipeline and EDA report -> outputs/", ["pipeline.py", "--eda"]),
        ("GenAI results from the v4 cache (no API calls) -> replay_v4/",
         ["pipeline.py", "--ai-directory", "private_ai_v4", "--out", "replay_v4"]),
        ("Dashboard and slides from outputs_v4_full/", ["reports.py", "--metrics", "outputs_v4_full"]),
    ]
    if not skip_notebook:
        plan.append(("Notebook, executed and saved", ["execute_notebook.py"]))
    if with_audit:
        plan.append(("Private audit exports -> private_audit/", ["pipeline.py", "--local-audit", "private_audit"]))
    return plan


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--with-audit", action="store_true", help="Also write event-level audit exports (not committed)")
    parser.add_argument("--skip-notebook", action="store_true", help="Skip executing and saving the notebook")
    args = parser.parse_args()

    plan = steps(args.with_audit, args.skip_notebook)
    started = time.perf_counter()
    for number, (label, command) in enumerate(plan, 1):
        print(f"\n[{number}/{len(plan)}] {label}", flush=True)
        step_start = time.perf_counter()
        result = subprocess.run([sys.executable, *command], cwd=ROOT)
        if result.returncode != 0:
            print(f"\nStopped: step {number} ({label}) failed with exit code {result.returncode}.")
            sys.exit(result.returncode)
        print(f"    done in {time.perf_counter() - step_start:.0f}s", flush=True)

    print(f"\nAll {len(plan)} steps completed in {time.perf_counter() - started:.0f}s.")
    print("Open dashboard.html and outputs/EDA_Full_Report.html in a browser, and Lightspeed_Feedback_Insights.pptx in PowerPoint.")


if __name__ == "__main__":
    main()
