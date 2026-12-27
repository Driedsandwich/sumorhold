"""Run the local Warden scenarios and handle human decisions."""

import argparse
from pathlib import Path

from warden import run_scenario
from warden.model import CommandModel, ModelError
from warden.scenarios import SCENARIOS, control_patch, load_scenario
from warden.state import current_rules, decide, save_run


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run")
    run.add_argument("--scenario", choices=SCENARIOS, required=True)
    run.add_argument("--control-patch", action="store_true")
    approve = commands.add_parser("approve")
    reject = commands.add_parser("reject")
    evaluate = commands.add_parser("eval")
    for command in (approve, reject):
        command.add_argument("run_id")
    for command in (run, approve, reject, evaluate):
        command.add_argument("--output-dir", type=Path, default=Path.cwd())
    args = parser.parse_args()
    if args.command == "run" and args.control_patch and args.scenario != "heading_rename":
        parser.error("--control-patch requires the heading_rename scenario")
    try:
        if args.command == "eval":
            from warden.evaluation import evaluate as score

            print(score(args.output_dir), end="")
        elif args.command in ("approve", "reject"):
            action = "approved" if args.command == "approve" else "rejected"
            print(decide(args.output_dir, args.run_id, action).model_dump_json(indent=2))
        else:
            scenario = load_scenario(args.scenario)
            rules = current_rules(args.output_dir, scenario.name)
            control = control_patch(rules) if args.control_patch else None
            result = run_scenario(scenario, rules, CommandModel.from_env(), control=control)
            print(save_run(args.output_dir, result))
            print(result.steps[-1].output.get("status", result.stop_reason or result.status))
            return int(result.status == "failed")
    except (OSError, ValueError, ModelError) as exc:
        parser.exit(1, f"{exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
