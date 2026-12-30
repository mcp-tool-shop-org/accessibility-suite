"""CLI entry point for a11y-ci."""

from __future__ import annotations

import click
import json
import jsonschema
from pathlib import Path

from . import __version__, error_ids
from .allowlist import Allowlist, AllowlistError
from .gate import gate
from .render import CliMessage, render
from .scorecard import Scorecard

EXIT_PASS = 0
EXIT_INPUT_ERROR = 2
EXIT_FAIL = 3


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__)
def main():
    """a11y-ci: CI gate for a11y-lint scorecards."""
    pass


class GateCommand(click.Command):
    def parse_args(self, ctx, args):
        as_json = any(arg.lower() == "--format=json" for arg in args) or any(
            flag == "--format" and value.lower() == "json" for flag, value in zip(args, args[1:])
        )
        try:
            return super().parse_args(ctx, args)
        except click.UsageError as exc:
            if not as_json:
                raise
            click.echo(json.dumps({"status": "ERROR", "id": error_ids.INPUT_ARGUMENT_ERROR,
                                   "title": exc.format_message()}))
            raise SystemExit(EXIT_INPUT_ERROR) from exc


@main.command("gate", cls=GateCommand)
@click.option(
    "--current",
    "current_path",
    required=False,
    type=click.Path(exists=True, dir_okay=False),
    help="Path to current scorecard JSON. Can be omitted if --artifact-dir is provided.",
)
@click.option(
    "--baseline",
    "baseline_path",
    required=False,
    type=click.Path(exists=True, dir_okay=False),
    help="Path to baseline scorecard JSON (optional).",
)
@click.option(
    "--fail-on",
    "fail_on",
    default="serious",
    show_default=True,
    type=click.Choice(["info", "minor", "moderate", "serious", "critical"], case_sensitive=False),
    help="Minimum severity to fail on.",
)
@click.option(
    "--allowlist",
    "allowlist_path",
    required=False,
    type=click.Path(exists=True, dir_okay=False),
    help="Path to allowlist JSON (optional).",
)
@click.option(
    "--format",
    "output_format",
    default="text",
    type=click.Choice(["text", "json"], case_sensitive=False),
    help="Output format (default: text).",
)
@click.option(
    "--emit-mcp",
    "emit_mcp",
    is_flag=True,
    help="Emit MCP evidence payload.",
)
@click.option(
    "--mcp-out",
    "mcp_out",
    required=False,
    type=click.Path(dir_okay=False),
    help="Path to write MCP payload.",
)
@click.option(
    "--top",
    "top",
    default=10,
    type=int,
    help="Limit blocking findings in output (default: 10). Set to 0 for summary.",
)
@click.option(
    "--artifact-dir",
    "artifact_dir",
    type=click.Path(file_okay=False, writable=True),
    required=False,
    help="Directory to write unified artifacts (evidence, reports).",
)
def gate_cmd(
    current_path: str | None,
    baseline_path: str | None,
    fail_on: str,
    allowlist_path: str | None,
    output_format: str,
    emit_mcp: bool,
    mcp_out: str | None,
    top: int,
    artifact_dir: str | None,
):
    """Evaluate policy gate against scorecards."""
    def input_error(code, title, msg=None):
        if output_format == "json":
            click.echo(json.dumps({"status": "ERROR", "id": code, "title": title}))
        elif msg:
            click.echo(render(msg), nl=False)
        else:
            click.echo(f"Error: {title}", err=True)

    if top < 0:
        input_error(error_ids.INPUT_ARGUMENT_ERROR, "--top must be non-negative.")
        raise SystemExit(EXIT_INPUT_ERROR)

    # Resolve Default Paths
    if artifact_dir:
        art_path = Path(artifact_dir)
        
        # 1. Infer current if missing
        if not current_path:
            candidate = art_path / "current.scorecard.json"
            if candidate.exists():
                current_path = str(candidate)
                click.echo(f"Using current scorecard: {current_path}", err=True)
        
        # 2. Infer baseline if missing and file exists
        if not baseline_path:
            candidate = art_path / "baseline.scorecard.json"
            if candidate.exists():
                baseline_path = str(candidate)
                click.echo(f"Using baseline: {baseline_path}", err=True)

        # 3. Infer allowlist if missing and file exists
        if not allowlist_path:
            candidate = art_path / "allowlist.json"
            if candidate.exists():
                allowlist_path = str(candidate)
                click.echo(f"Using allowlist: {allowlist_path}", err=True)

    # Validation: Current is mandatory (either explicit or inferred)
    if not current_path:
        input_error(error_ids.INPUT_MISSING_FILE, "Missing current scorecard. Provide --current or --artifact-dir.")
        raise SystemExit(EXIT_INPUT_ERROR)

    try:
        current = Scorecard.load(current_path)
        baseline = Scorecard.load(baseline_path) if baseline_path else None
        allowlist = Allowlist.load(allowlist_path) if allowlist_path else None
    except jsonschema.ValidationError as e:
        msg = CliMessage(
            status="ERROR",
            id=error_ids.INPUT_SCHEMA_INVALID,
            title="Scorecard format invalid",
            what=[f"Schema validation error: {e.message}"],
            why=["The input JSON does not match the required schema."],
            fix=[
                f"Path: {' -> '.join(str(p) for p in e.path)}",
                "Ensure the JSON follows the current scorecard schema.",
            ],
        )
        input_error(msg.id, msg.title, msg)
        raise SystemExit(EXIT_INPUT_ERROR)
    except AllowlistError as e:
        msg = CliMessage(
            status="ERROR",
            id=error_ids.GATE_ALLOWLIST_INVALID,
            title="Allowlist is invalid",
            what=["The allowlist file failed schema validation."],
            why=[
                "The allowlist must include finding_id, expires, and reason for each entry."
            ],
            fix=[
                "Fix the allowlist JSON and re-run the gate.",
                f"Details: {str(e).splitlines()[0]}",
            ],
        )
        input_error(msg.id, msg.title, msg)
        raise SystemExit(EXIT_INPUT_ERROR)
    except Exception as e:
        msg = CliMessage(
            status="ERROR",
            id=error_ids.INPUT_INVALID_FORMAT,
            title="Could not read inputs",
            what=["One or more input files could not be parsed."],
            why=["The scorecard JSON may be malformed or missing required fields."],
            fix=[
                "Verify the JSON files exist and are valid.",
                f"Error: {type(e).__name__}: {e}",
            ],
        )
        input_error(msg.id, msg.title, msg)
        raise SystemExit(EXIT_INPUT_ERROR)

    result = gate(current=current, baseline=baseline, fail_on=fail_on, allowlist=allowlist)

    # Unified Artifact Logic
    if emit_mcp or mcp_out or artifact_dir:
        from .mcp_payload import build_mcp_payload

        artifacts = [{"kind": "scorecard", "path": current_path}]
        if baseline_path:
            artifacts.append({"kind": "baseline", "path": baseline_path})
        if allowlist_path:
            artifacts.append({"kind": "allowlist", "path": allowlist_path})

        payload = build_mcp_payload(result, current, fail_on, artifacts)
        payload_json = json.dumps(payload, indent=2)

        if mcp_out:
            with open(mcp_out, "w", encoding="utf-8") as f:
                f.write(payload_json)
        elif emit_mcp:
            click.echo(payload_json)
            
        if artifact_dir:
            out_dir = Path(artifact_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
            
            # 1. Evidence
            (out_dir / "evidence.json").write_text(payload_json, encoding="utf-8")
            
            # 2. Gate Result
            from .report import get_json_report
            (out_dir / "gate-result.json").write_text(json.dumps(get_json_report(result), indent=2), encoding="utf-8")
            
            # 3. Text Report
            from .report import render_text_report
            (out_dir / "report.txt").write_text(render_text_report(result, top=top), encoding="utf-8")

    if result.ok:
        if output_format == "json":
            from .report import print_json_report
            print_json_report(result)
        else:
            from .report import print_text_report
            print_text_report(result)
        raise SystemExit(EXIT_PASS)

    # Failure case
    if output_format == "json":
        from .report import print_json_report
        print_json_report(result)
    else:
        from .report import print_text_report
        print_text_report(result, top=top)
    
    raise SystemExit(EXIT_FAIL)


@main.command("comment")
@click.option(
    "--mcp",
    "mcp_path",
    required=True,
    type=click.Path(exists=True, dir_okay=False),
    help="Path to MCP evidence JSON.",
)
@click.option(
    "--platform",
    default="github",
    type=click.Choice(["github", "ado"], case_sensitive=False),
    help="Markdown flavor for PR comments.",
)
@click.option(
    "--top",
    default=10,
    type=int,
    help="Limit blocking findings in output (default: 10).",
)
def comment_cmd(mcp_path: str, platform: str, top: int):
    """Generate a PR comment from MCP evidence JSON."""
    from .pr_comment import render_pr_comment

    payload = json.loads(Path(mcp_path).read_text(encoding="utf-8"))
    click.echo(render_pr_comment(payload, platform=platform, top=top))
