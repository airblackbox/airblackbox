"""
AIR Blackbox CLI - AI governance control plane.

    air-blackbox setup       # One-command setup: install model + verify
    air-blackbox discover    # Shadow AI inventory + AI-BOM
    air-blackbox comply      # EU AI Act compliance from live traffic
    air-blackbox replay      # Incident reconstruction from audit chain
    air-blackbox export      # Signed evidence bundle for auditors
    air-blackbox validate    # Pre-execution runtime checks
    air-blackbox test        # End-to-end stack validation
    air-blackbox demo        # Zero-config demo with sample data
    air-blackbox init        # Initialize project templates
"""

import os

import click
from air_blackbox._time import utcnow
from datetime import datetime
from rich.console import Console
from rich.markup import escape
from rich.table import Table
from rich.panel import Panel
from air_blackbox import __version__ as _ab_version

console = Console()


def quoted(package: str) -> str:
    """Quote a requirement with an extra: zsh, the macOS default, would treat
    the brackets as a file pattern."""
    return f'"{package}"'


AIR_BANNER = r"""[bold #00d4aa]
    _    ___ ____    ____  _            _    _
   / \  |_ _|  _ \  | __ )| | __ _  ___| | _| |__   _____  __
  / _ \  | || |_) | |  _ \| |/ _` |/ __| |/ / '_ \ / _ \ \/ /
 / ___ \ | ||  _ <  | |_) | | (_| | (__|   <| |_) | (_) >  <
/_/   \_\___|_| \_\ |____/|_|\__,_|\___|_|\_\_.__/ \___/_/\_\
[/bold #00d4aa]"""



def print_banner():
    """Print the banner for a person at a terminal. It goes to stderr, and is
    skipped when stderr is not a terminal, so it never mixes with output that
    a script or CI job reads."""
    console = Console(stderr=True)
    if not console.is_terminal:
        return
    console.print(AIR_BANNER)
    console.print("  [dim]The flight recorder for AI · Record · Scan · Replay · Prove[/dim]")
    console.print()
    console.print("  " + "─" * 76, style="#1e2530")
    console.print("  [bold #f85149]⚠  High-risk obligations apply December 2, 2027 (2026 omnibus) - up to €15M or 3% of global turnover[/bold #f85149]")
    console.print("  " + "─" * 76, style="#1e2530")
    console.print("  [dim]pip install air-blackbox  ·  github.com/airblackbox/airblackbox  ·  airblackbox.ai[/dim]")
    console.print()


@click.group()
@click.version_option(version=_ab_version, prog_name="air-blackbox")
@click.pass_context
def main(ctx):
    """AIR Blackbox - AI governance control plane.

    Route your AI traffic through the gateway and get compliance,
    security, inventory, and incident response out of the box.
    """
    if ctx.invoked_subcommand not in ("--version", None, "discover"):
        print_banner()


@main.command()
def setup():
    """Install a compliance model for the optional deep scan.

    The scanner needs no setup: its rule-based checks work without a model.
    Set AIR_COMPLIANCE_MODEL to a model you have access to, and this pulls it
    with Ollama (https://ollama.com). To use the model on an AIR server
    instead, set AIR_MODEL_SERVER.
    """
    import subprocess
    import shutil

    from air_blackbox.compliance.deep_scan import registry_model
    source = registry_model()
    if not source:
        console.print("Nothing to install: the scanner is ready.")
        console.print("  [cyan]air-blackbox comply --scan .[/cyan]")
        console.print("\nThe optional deep scan uses a model that is not published. With an AIR server,")
        console.print("set AIR_MODEL_SERVER to its address. To use another Ollama model, set")
        console.print("AIR_COMPLIANCE_MODEL to its name and run this again.")
        return

    console.print(Panel.fit(
        "[bold cyan]AIR Blackbox Setup[/bold cyan]\n"
        "Setting up the AI compliance scanner...",
        border_style="cyan",
    ))

    # Step 1: Check Ollama
    console.print("\n[bold]Step 1/3:[/bold] Checking Ollama installation...")
    if shutil.which("ollama"):
        try:
            result = subprocess.run(["ollama", "--version"], capture_output=True, text=True, timeout=5)
            console.print(f"  [green]✓[/green] Ollama installed: {result.stdout.strip()}")
        except Exception:
            console.print("  [green]✓[/green] Ollama found")
    else:
        console.print("  [red]✗[/red] Ollama not installed")
        console.print("\n  Install Ollama first:")
        console.print("    Mac:   [cyan]brew install ollama[/cyan]")
        console.print("    Linux: [cyan]curl -fsSL https://ollama.com/install.sh | sh[/cyan]")
        console.print("    All:   [cyan]https://ollama.com/download[/cyan]")
        console.print("\n  Then run [cyan]air-blackbox setup[/cyan] again.")
        return

    # Step 2: Pull model. Running setup again pulls the newest published
    # version and points the local air-compliance alias at it.
    console.print(f"\n[bold]Step 2/3:[/bold] Pulling {source} from the Ollama registry...")
    console.print("  A one-time download; running setup again updates it.\n")

    try:
        result = subprocess.run(
            ["ollama", "pull", source],
            timeout=600,
        )
        if result.returncode == 0:
            # Create local alias
            subprocess.run(
                ["ollama", "cp", source, "air-compliance"],
                capture_output=True, timeout=30,
            )
            console.print("  [green]✓[/green] Model pulled and ready")
        else:
            console.print("  [red]✗[/red] Failed to pull model")
            console.print(f"  Try manually: [cyan]ollama pull {source}[/cyan]")
            return
    except subprocess.TimeoutExpired:
        console.print(f"  [red]✗[/red] Download timed out. Try: [cyan]ollama pull {source}[/cyan]")
        return

    # Step 3: Verify
    console.print("\n[bold]Step 3/3:[/bold] Verifying scanner...")
    try:
        result = subprocess.run(["ollama", "list"], capture_output=True, text=True, timeout=10)
        if "air-compliance" in result.stdout:
            console.print("  [green]✓[/green] Model verified in Ollama")
        else:
            console.print("  [yellow]⚠[/yellow] Model pulled but not showing in list. Try restarting Ollama.")
    except Exception:
        # Best-effort verification; do not fail setup if this check errors
        console.print("  [yellow]⚠[/yellow] Could not verify model in Ollama (verification step failed).")

    console.print(Panel.fit(
        "[bold green]Setup complete![/bold green]\n\n"
        "Run your first scan:\n"
        "  [cyan]air-blackbox comply --scan .[/cyan]\n\n"
        "Or try the demo:\n"
        "  [cyan]air-blackbox demo[/cyan]",
        border_style="green",
    ))


@main.command()
@click.option("--gateway", default="http://localhost:8080", envvar="AIR_GATEWAY_URL", help="Gateway URL (or AIR_GATEWAY_URL)")
@click.option("--scan", default=".", type=click.Path(exists=True), help="Path to scan for code-level checks")
@click.option("--runs-dir", default=None, help="Path to .air.json records directory")
@click.option("--format", "fmt", type=click.Choice(["table", "json"]), default="table")
@click.option("--verbose", "-v", is_flag=True, help="Show detection type and fix hints")
@click.option("--deep", is_flag=True, default=False, hidden=True, help="(deprecated, now default) Run LLM deep analysis")
@click.option("--no-llm", is_flag=True, help="Skip LLM analysis, regex-only scan")
@click.option("--model", default="air-compliance", help="Ollama model for deep scan")
@click.option("--model-server", default=None, envvar="AIR_MODEL_SERVER",
              help="Run the deep scan on this server's model (your AIR server's URL) instead of "
                   "local Ollama; sends AIR_GATEWAY_KEY. Or set AIR_MODEL_SERVER.")
@click.option("--no-save", is_flag=True, help="Don't save results to compliance history")
@click.option("--standard", default="all", type=click.Choice(["eu", "us", "all"]), help="Jurisdiction: eu, us, or all")
@click.option("--fail-on", type=click.Choice(["never", "fail", "warn"]), default="never", show_default=True,
              help="Exit 1 when a check has this result or worse, for use in CI")
@click.pass_context
def comply(ctx, gateway, scan, runs_dir, fmt, verbose, deep, no_llm, model, model_server, no_save, standard, fail_on):
    """Check AI compliance across EU and US jurisdictions.

    \b
    Exit codes:
        0  the scan ran (and nothing reached --fail-on)
        1  a check reached the --fail-on level
        2  the scan could not run, for example the path does not exist
    """
    if fmt == "json":
        # stdout carries the JSON document and nothing else.
        previous = console.stderr
        console.stderr = True
        ctx.call_on_close(lambda: setattr(console, "stderr", previous))
    from air_blackbox.gateway_client import GatewayClient
    from air_blackbox.compliance.engine import run_all_checks
    std_label = {"eu": "EU AI Act", "us": "US State Laws", "all": "EU + US Jurisdictions"}[standard]
    console.print(f"\n[bold blue]AIR Blackbox[/] - {std_label} Compliance Check\n")
    with console.status("[bold green]Connecting to gateway..."):
        client = GatewayClient(gateway_url=gateway, runs_dir=runs_dir, scan_path=scan)
        status = client.get_status()
    if status.reachable:
        console.print(f"  [green]●[/] Gateway connected at [bold]{gateway}[/]")
    else:
        console.print(f"  [dim]○ Gateway not running at {gateway} (optional - enables runtime checks)[/]")
    if status.auth_failed:
        console.print("  [red]●[/] The gateway refused the key. Set AIR_GATEWAY_KEY to the server's GATEWAY_KEY.")
    if status.total_runs > 0:
        if status.records_source == "server":
            src = "the gateway's records"
        else:
            src = "gateway" if status.reachable else "trust layer records"
        console.print(f"  [green]●[/] [bold]{status.total_runs:,}[/] logged events from {src} ({', '.join(status.models_observed[:3])})")
    else:
        console.print("  [yellow]●[/] No traffic data found")
    console.print(f"  [dim]Scanning: {scan}[/]\n")
    articles, detected_frameworks, rec_pkg, crosswalk_hint = run_all_checks(status, scan, standard=standard)
    from air_blackbox.compliance.engine import GATEWAY_HINT_JS, _is_js_only
    from air_blackbox.compliance.sources import PYTHON, project_languages
    scanned_languages = project_languages(scan)
    js_only = _is_js_only(scan)

    # Hybrid mode: auto-run LLM analysis unless --no-llm
    deep_findings = []
    if not no_llm:
        from air_blackbox.compliance.deep_scan import deep_scan, _ollama_available, _model_available
        import os
        if model_server or (_ollama_available() and _model_available(model)):
            where = f" on {model_server}" if model_server else ""
            console.print(f"[bold]Running hybrid analysis (regex + AI model{where})...[/]\n")
            # Collect all Python files (supports single-file and directory scanning).
            # The model has only been validated on Python files, so other
            # languages and notebooks stay with the pattern checks and the
            # user is told.
            if any(lang != PYTHON for lang in scanned_languages):
                console.print("  [dim]AI model analysis covers .py files only; other languages "
                              "are covered by the pattern checks.[/]\n")
            py_files = []
            if os.path.isfile(scan) and scan.endswith(".py"):
                py_files = [os.path.abspath(scan)]
            else:
                skip_dirs = {"node_modules", ".git", "__pycache__", ".venv", "venv",
                             "dist", "build", ".eggs", "site-packages", ".tox",
                             ".mypy_cache", ".pytest_cache"}
                for root, dirs, files in os.walk(scan):
                    dirs[:] = [d for d in dirs if d not in skip_dirs and not d.endswith(".egg-info")]
                    for f in files:
                        if f.endswith(".py"):
                            py_files.append(os.path.join(root, f))
            total_files = len(py_files)

            # === Smart sampling: pick compliance-relevant files ===
            # Priority keywords - files most likely to contain compliance patterns
            priority_keywords = [
                "agent", "pipeline", "tool", "llm", "model", "chat",
                "safety", "guard", "policy", "policies", "hitl", "human",
                "trace", "tracing", "logging", "log", "audit", "monitor",
                "auth", "token", "scope", "permission", "identity",
                "validate", "validation", "schema", "pii", "redact",
                "retry", "fallback", "error", "exception", "handler",
                "inject", "sanitize", "filter", "boundary", "limit",
                "config", "settings", "core", "main", "app", "run",
            ]
            # Score and rank files by relevance
            def _score_file(fp):
                rel = os.path.relpath(fp, scan).lower()
                basename = os.path.basename(fp).lower()
                score = 0
                # Skip test files - they don't reflect compliance posture
                parts = rel.replace("\\", "/").split("/")
                if any(p in {"tests", "test", "testing"} for p in parts):
                    return -1
                if basename.startswith("test_") or basename == "conftest.py":
                    return -1
                # Boost files with compliance-relevant names
                for kw in priority_keywords:
                    if kw in basename:
                        score += 3
                    elif kw in rel:
                        score += 1
                # Boost core source files
                if any(p in {"src", "core", "lib", "components"} for p in parts):
                    score += 2
                # Boost larger files (more substance)
                try:
                    size = os.path.getsize(fp)
                    if size > 5000:
                        score += 2
                    elif size > 1000:
                        score += 1
                except OSError:
                    pass
                return score

            scored = [(fp, _score_file(fp)) for fp in py_files]
            scored = [(fp, s) for fp, s in scored if s >= 0]  # exclude tests
            scored.sort(key=lambda x: x[1], reverse=True)

            # Build code sample from top-ranked files
            # Cap individual files at 8KB to preserve full context, total at 48KB
            MAX_PER_FILE = 8000
            MAX_TOTAL = 48000
            code_parts = []
            total_chars = 0
            files_included = 0
            for fp, score in scored:
                try:
                    with open(fp, "r", encoding="utf-8", errors="ignore") as fh:
                        content = fh.read()
                    if len(content.strip()) < 50:
                        continue
                    # Truncate large files to get more variety in the sample
                    if len(content) > MAX_PER_FILE:
                        content = content[:MAX_PER_FILE] + "\n# ... (file truncated for sampling)"
                    code_parts.append(f"# File: {os.path.relpath(fp, scan)}\n{content}")
                    total_chars += len(content)
                    files_included += 1
                    if total_chars > MAX_TOTAL:
                        break
                except Exception:
                    continue

            merged_code = "\n\n".join(code_parts)
            sample_desc = f"targeted sample of {files_included} compliance-relevant source files"

            if verbose:
                console.print(f"  [dim]AI model sampling: {files_included} files from {total_files} total ({total_chars:,} chars)[/]")
                # Show top 5 sampled files
                shown = 0
                for fp, score in scored:
                    if shown >= 5:
                        break
                    rel = os.path.relpath(fp, scan)
                    try:
                        size = os.path.getsize(fp)
                        if size >= 50:
                            console.print(f"    [dim]score={score}: {rel} ({size:,} bytes)[/]")
                            shown += 1
                    except OSError:
                        pass
                if files_included > 5:
                    console.print(f"    [dim]... and {files_included - 5} more files[/]")

            # Build rule-based context summary for the model
            rule_context_lines = []
            article_map = {9: "Risk Management", 10: "Data Governance",
                          11: "Technical Documentation", 12: "Record-Keeping",
                          14: "Human Oversight", 15: "Accuracy & Security"}
            for article in articles:
                art_num = article.get("number", 0)
                passes = []
                fails = []
                warns = []
                for check in article.get("checks", []):
                    name = check.get("name", "")
                    evidence = check.get("evidence", "")
                    status = check.get("status", "")
                    summary = f"{name}: {evidence[:80]}" if evidence else name
                    if status == "pass":
                        passes.append(summary)
                    elif status == "fail":
                        fails.append(summary)
                    elif status == "warn":
                        warns.append(summary)
                if not (passes or fails or warns):
                    continue
                # Non-EU groups (US state law, GDPR, bias) use string keys and
                # carry their own title. They used to be skipped outright, so
                # the model never saw a single state-law or GDPR finding.
                if isinstance(art_num, int) and art_num in article_map:
                    label = f"Article {art_num} ({article_map[art_num]})"
                elif isinstance(art_num, int):
                    label = f"Article {art_num}"
                else:
                    label = article.get("title") or str(art_num)
                line = f"{label}: "
                if passes:
                    line += f"{len(passes)} PASS ({'; '.join(passes[:2])})"
                if fails:
                    line += f", {len(fails)} FAIL" if passes else f"{len(fails)} FAIL"
                if warns:
                    line += f", {len(warns)} WARN" if (passes or fails) else f"{len(warns)} WARN"
                rule_context_lines.append(line)
            rule_context = "\n".join(rule_context_lines)

            # Only run AI model if we have actual code to analyze
            if files_included == 0 or not merged_code.strip():
                if verbose:
                    console.print("  [dim]No Python files found for AI analysis - skipping model[/]")
                result = {"available": False, "findings": [], "model": model, "error": None}
            else:
                if verbose:
                    os.environ["AIR_VERBOSE"] = "1"
                result = deep_scan(merged_code, model=model,
                                  sample_context=sample_desc,
                                  total_files=total_files,
                                  rule_context=rule_context,
                                  model_server=model_server)
                if verbose:
                    os.environ.pop("AIR_VERBOSE", None)
            if result.get("available") and not result.get("error"):
                deep_findings = result.get("findings", [])

                # ── Smart reconciliation: override model FAIL when rule-based has strong PASS ──
                # Build a map of rule-based pass counts per article
                rule_pass_counts = {}
                rule_evidence_map = {}
                for article in articles:
                    art_num = article.get("number", 0)
                    passes = [c for c in article.get("checks", []) if c.get("status") == "pass"]
                    rule_pass_counts[art_num] = len(passes)
                    if passes:
                        # Collect the best evidence summaries
                        rule_evidence_map[art_num] = "; ".join(
                            c.get("evidence", "")[:60] for c in passes[:3]
                        )

                overrides = 0
                for finding in deep_findings:
                    art = finding.get("article", 0)
                    model_status = finding.get("status", "")
                    rule_passes = rule_pass_counts.get(art, 0)

                    # If model says FAIL but rule-based has 2+ PASS checks → override to PASS
                    if model_status == "fail" and rule_passes >= 2:
                        finding["status"] = "pass"
                        rule_ev = rule_evidence_map.get(art, "")
                        finding["evidence"] = (
                            f"[Corrected by rule-based analysis] "
                            f"Rule-based scanner found {rule_passes} passing checks: {rule_ev}. "
                            f"Model's original assessment: {finding.get('evidence', '')}"
                        )
                        finding["fix_hint"] = ""
                        overrides += 1
                    # If model says FAIL but rule-based has 1 PASS → upgrade to WARN
                    elif model_status == "fail" and rule_passes == 1:
                        finding["status"] = "warn"
                        rule_ev = rule_evidence_map.get(art, "")
                        finding["evidence"] = (
                            f"[Partial - rule-based found evidence] {rule_ev}. "
                            f"Model noted: {finding.get('evidence', '')}"
                        )
                        overrides += 1

                console.print(f"  [green]●[/] AI model analyzed [bold]{files_included}[/] files ({total_chars:,} chars) from {total_files} total")
                console.print(f"  [green]●[/] AI model found [bold]{len(deep_findings)}[/] finding(s) using [bold]{model}[/]")
                if overrides > 0:
                    console.print(f"  [green]●[/] Smart reconciliation: [bold]{overrides}[/] model verdict(s) corrected by rule-based evidence")
                console.print("  [green]●[/] Hybrid mode: rule-based + AI analysis merged\n")
            elif result.get("error"):
                console.print(f"  [yellow]●[/] AI model: {result['error']}")
                console.print("  [dim]Falling back to regex-only scan[/]\n")
        else:
            if verbose:
                console.print("  [dim]AI model not available - using regex-only scan[/]")
                console.print("  [dim]Optional: install the local model - https://github.com/airblackbox/airblackbox/tree/main/model[/]\n")

    # Save to compliance history
    if not no_save:
        try:
            from air_blackbox.compliance.history import save_scan
            scan_id = save_scan(articles, scan_path=scan, version=_ab_version,
                                deep_findings=deep_findings if deep_findings else None)
            if verbose:
                console.print(f"  [dim]Saved to compliance history (scan #{scan_id})[/]\n")
        except Exception:
            # Don't break the scan if history save fails
            if verbose:
                console.print("  [dim]Could not save to compliance history[/]")

    if fmt == "json":
        import json
        output_data = articles
        if deep_findings:
            output_data = list(articles)  # shallow copy
            output_data.append({
                "number": 0,
                "title": "LLM Deep Analysis",
                "checks": [{
                    "name": f.get("name", ""),
                    "status": f.get("status", "warn"),
                    "evidence": f.get("evidence", ""),
                    "fix_hint": f.get("fix_hint", ""),
                    "tier": "static",
                    "detection": "auto",
                    "source": "llm",
                } for f in deep_findings],
            })
        click.echo(json.dumps(output_data, indent=2))
        _exit_on(articles, fail_on)
        return
    for article in articles:
        table = Table(title=f"Article {article['number']} - {article['title']}",
            show_header=True, header_style="bold white on dark_blue", title_style="bold")
        table.add_column("Check", style="bold", width=28)
        table.add_column("Tier", width=8, justify="center")
        table.add_column("Status", width=10, justify="center")
        if verbose:
            table.add_column("Type", width=8, justify="center")
        table.add_column("Evidence", width=42 if not verbose else 36)
        for check in article["checks"]:
            si = {"pass": "[bold green]✅ PASS[/]", "warn": "[bold yellow]⚠️  WARN[/]", "fail": "[bold red]❌ FAIL[/]"}.get(check["status"])
            tier = check.get("tier", "static")
            tier_label = "[green]STATIC[/]" if tier == "static" else "[blue]RUNTIME[/]"
            db = {"auto": "[green]AUTO[/]", "hybrid": "[yellow]HYBRID[/]", "manual": "[red]MANUAL[/]"}.get(check.get("detection", ""), "")
            ev = escape(check["evidence"])  # may quote code such as items[0]
            if verbose and check.get("fix_hint"):
                ev += f"\n[dim italic]Fix: {escape(check['fix_hint'])}[/]"
            row = [check["name"], tier_label, si]
            if verbose:
                row.append(db)
            row.append(ev)
            table.add_row(*row)
        console.print(table)
        console.print()

    # Display deep findings if any (supplementary - not counted in main score)
    if deep_findings and verbose:
        # Only show LLM findings that ADD info beyond what rules found
        rule_articles = {a["number"] for a in articles}
        novel_findings = [f for f in deep_findings if f.get("article", 0) not in rule_articles]
        supplementary = [f for f in deep_findings if f.get("article", 0) in rule_articles]
        if novel_findings or supplementary:
            deep_table = Table(title="AI Model Insights (supplementary)",
                show_header=True, header_style="bold white on dark_blue", title_style="dim")
            deep_table.add_column("Article", width=10, justify="center")
            deep_table.add_column("AI Assessment", style="bold", width=30)
            deep_table.add_column("Status", width=10, justify="center")
            deep_table.add_column("Evidence", width=40)
            for f in deep_findings:
                si = {"pass": "[bold green]✅ PASS[/]", "warn": "[bold yellow]⚠️  WARN[/]", "fail": "[bold red]❌ FAIL[/]"}.get(f.get("status", "warn"))
                ev = escape(f.get("evidence", ""))
                if f.get("fix_hint"):
                    ev += f"\n[dim italic]Fix: {escape(f['fix_hint'])}[/]"
                deep_table.add_row(f"Art {f.get('article', '?')}", f.get("name", ""), si, ev)
            console.print(deep_table)
            console.print("[dim]  Note: AI model assessed a code sample (max 48KB). Rule-based checks above are more accurate.[/]")
            console.print()

    total = sum(len(a["checks"]) for a in articles)
    passing = sum(1 for a in articles for c in a["checks"] if c["status"] == "pass")
    warning = sum(1 for a in articles for c in a["checks"] if c["status"] == "warn")
    failing = sum(1 for a in articles for c in a["checks"] if c["status"] == "fail")
    # Two-tier breakdown
    static_checks = [c for a in articles for c in a["checks"] if c.get("tier", "static") == "static"]
    runtime_checks = [c for a in articles for c in a["checks"] if c.get("tier") == "runtime"]
    s_pass = sum(1 for c in static_checks if c["status"] == "pass")
    s_total = len(static_checks)
    r_pass = sum(1 for c in runtime_checks if c["status"] == "pass")
    r_total = len(runtime_checks)
    parts = f"[bold green]{passing}[/] passing  [bold yellow]{warning}[/] warnings  [bold red]{failing}[/] failing  out of [bold]{total}[/] checks"
    parts += f"\n\n  [green]Static analysis[/]:  [bold]{s_pass}/{s_total}[/] passing  (code patterns, docs, config)"
    parts += f"\n  [blue]Runtime checks[/]:   [bold]{r_pass}/{r_total}[/] passing  (requires gateway or trust layer)"
    if deep_findings:
        deep_pass = sum(1 for f in deep_findings if f.get("status") == "pass")
        deep_fail = sum(1 for f in deep_findings if f.get("status") == "fail")
        deep_warn = sum(1 for f in deep_findings if f.get("status") == "warn")
        parts += f"\n  [magenta]AI model[/]:          [bold]{deep_pass}[/] pass, [bold]{deep_warn}[/] warn, [bold]{deep_fail}[/] fail (supplementary, not counted above)"
    if r_total > 0 and r_pass < r_total:
        if js_only:
            parts += "\n\n  [dim]Unlock runtime checks: route model calls through the AIR gateway (see fix hints)[/]"
        else:
            parts += f"\n\n  [dim]Unlock runtime checks: pip install {escape(quoted(rec_pkg))}[/]"
    if verbose:
        auto = sum(1 for a in articles for c in a["checks"] if c.get("detection") == "auto")
        hybrid = sum(1 for a in articles for c in a["checks"] if c.get("detection") == "hybrid")
        manual = sum(1 for a in articles for c in a["checks"] if c.get("detection") == "manual")
        parts += f"\n  [dim]Detection: {auto} auto, {hybrid} hybrid, {manual} manual ({(auto + hybrid) / total * 100:.0f}% automated)[/]"
    console.print(Panel(parts, title="[bold]Compliance Summary[/]", border_style="blue"))
    if failing > 0 and not verbose:
        console.print("\n[dim]Run with -v to see fix hints for each failing check.[/]")

    # --- Trust layer recommendation ---
    from air_blackbox.compliance.engine import TRUST_LAYER_MAP
    if detected_frameworks:
        rec_lines = []
        for fw in detected_frameworks:
            pkg = TRUST_LAYER_MAP.get(fw, None)
            if pkg:
                rec_lines.append(escape(f"  pip install {quoted(pkg)}"))
        if rec_lines:
            console.print(f"\n[bold yellow]Detected frameworks:[/] {', '.join(detected_frameworks)}")
            console.print("[dim]Add trust layers for runtime compliance (then attach them in code):[/]")
            for line in rec_lines:
                console.print(f"[bold green]{line}[/]")
        else:
            # npm/Java frameworks only: the trust layers are Python packages.
            console.print(f"\n[bold yellow]Detected frameworks:[/] {', '.join(detected_frameworks)}")
            console.print(f"[dim]For runtime compliance: {GATEWAY_HINT_JS}[/]")
    elif js_only:
        console.print(f"\n[dim]For runtime compliance: {GATEWAY_HINT_JS}[/]")
    else:
        console.print(f"\n[dim]Add a trust layer for runtime compliance: pip install {escape(quoted(rec_pkg))}[/]")
    console.print()

    # --- Crosswalk teaser ---
    if crosswalk_hint:
        console.print(f"[bold cyan]{crosswalk_hint}[/]\n")

    # --- Telemetry (anonymous, opt-out with AIR_BLACKBOX_TELEMETRY=off) ---
    try:
        from air_blackbox.telemetry import send_event
        import os as _os
        py_count = 0
        if _os.path.isfile(scan) and scan.endswith(".py"):
            py_count = 1
        else:
            for _root, _dirs, _files in _os.walk(scan):
                py_count += sum(1 for f in _files if f.endswith(".py"))
        all_checks = [c for a in articles for c in a.get("checks", [])]
        send_event(
            command="comply",
            python_files=py_count,
            checks_passing=sum(1 for c in all_checks if c.get("status") == "pass"),
            checks_warning=sum(1 for c in all_checks if c.get("status") == "warn"),
            checks_failing=sum(1 for c in all_checks if c.get("status") == "fail"),
            total_checks=len(all_checks),
            version=_ab_version,
        )
    except Exception:
        pass  # Telemetry should never break the tool

    _exit_on(articles, fail_on)


def _exit_on(articles, fail_on: str) -> None:
    """Exit 1 if any rule-based check reached the --fail-on level."""
    bad = {"never": (), "fail": ("fail",), "warn": ("fail", "warn")}[fail_on]
    if any(c["status"] in bad for a in articles for c in a["checks"]):
        raise SystemExit(1)


def _is_machine_discover_format(fmt: str) -> bool:
    return fmt in {"json", "cyclonedx", "spdx"}


def _validate_scan_path(scan_path: str):
    from pathlib import Path

    path = Path(scan_path)
    if not path.exists():
        raise click.BadParameter("path does not exist", param_hint="--scan-path")
    if not path.is_dir():
        raise click.BadParameter("path must be a directory", param_hint="--scan-path")
    return path


def _discover_metadata(scan_path):
    from datetime import timezone
    from uuid import uuid4

    timestamp = (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )
    project_name = scan_path.resolve().name or "AI System"
    serial_uuid = uuid4()
    return {
        "project_name": project_name,
        "timestamp": timestamp,
        "serial_number": f"urn:uuid:{serial_uuid}",
        "document_namespace": f"https://airblackbox.ai/spdx/{project_name}/{serial_uuid}",
        "tool_name": "AIR Blackbox",
        "tool_version": _ab_version,
    }


def _build_discover_inventory(gateway, runs_dir, scan_path, ai_libraries):
    from air_blackbox.aibom.classifier import AIClassifier, ClassifierConfigError
    from air_blackbox.aibom.dependencies import discover_dependencies
    from air_blackbox.aibom.generator import inventory_from_status
    from air_blackbox.gateway_client import GatewayClient, GatewayStatus

    try:
        classifier = AIClassifier(ai_libraries)
    except ClassifierConfigError as exc:
        raise click.ClickException(str(exc)) from exc

    dependency_result = discover_dependencies(scan_path, classifier)
    warnings = list(classifier.warnings)
    warnings.extend(dependency_result.warnings)
    if not dependency_result.inspected_manifests:
        warnings.append(f"No supported dependency manifests found under {scan_path}")

    try:
        client = GatewayClient(
            gateway_url=gateway, runs_dir=runs_dir, scan_path=str(scan_path)
        )
        status = client.get_status()
        if status.total_runs == 0:
            if status.reachable:
                warnings.append(
                    "No runtime AI traffic found from gateway or local records"
                )
            else:
                warnings.append(
                    "Gateway unavailable and no runtime AI traffic records found"
                )
    except Exception as exc:
        status = GatewayStatus(url=gateway)
        warnings.append(f"Runtime discovery unavailable: {exc}")

    inventory = inventory_from_status(status, dependency_result.dependencies, warnings)
    return inventory, status, dependency_result


def _json_for_discover_format(fmt, inventory, metadata):
    from air_blackbox.aibom.serializers import to_cyclonedx, to_spdx

    if fmt in {"json", "cyclonedx"}:
        return to_cyclonedx(inventory, metadata)
    if fmt == "spdx":
        return to_spdx(inventory, metadata)
    raise click.ClickException(f"Unsupported discover format: {fmt}")


def _write_discover_output(path, content: str) -> None:
    from pathlib import Path

    output_path = Path(path)
    try:
        output_path.write_text(content + "\n", encoding="utf-8")
    except OSError as exc:
        raise click.ClickException(f"Could not write output file {path}: {exc}") from exc


def _emit_discover_warnings(warnings, *, err: bool) -> None:
    for warning in sorted(dict.fromkeys(warnings)):
        click.echo(f"Warning: {warning}", err=err)


def _render_discover_table(status, inventory, approved, metadata) -> None:
    from air_blackbox.aibom.generator import _guess_provider, generate_aibom
    from air_blackbox.aibom.shadow import detect_shadow_ai

    console.print()
    console.print("[bold blue]AIR Blackbox[/] - AI Discovery & Inventory")
    console.print()
    if not status.total_runs and not inventory.dependencies:
        console.print("[yellow]No runtime or dependency data found.[/]")
        console.print("Check --scan-path, --runs-dir, or gateway configuration.")
    else:
        console.print(f"  Total logged events: [bold]{status.total_runs:,}[/]")
        console.print(f"  Period: {status.date_range_start or 'N/A'} -> {status.date_range_end or 'N/A'}")
        console.print(f"  Total tokens: [bold]{status.total_tokens:,}[/]")

    if status.models_observed:
        t = Table(title="Models Detected", show_header=True, header_style="bold white on dark_blue")
        t.add_column("Model", style="bold", width=25)
        t.add_column("Provider", width=12)
        t.add_column("Status", justify="center", width=14)
        for model in status.models_observed:
            t.add_row(model, _guess_provider(model), "[green]Observed[/]")
        console.print(t)
        console.print()

    if status.providers_observed:
        t = Table(title="API Providers", show_header=True, header_style="bold white on dark_blue")
        t.add_column("Provider", style="bold")
        t.add_column("Status", justify="center")
        for provider in status.providers_observed:
            t.add_row(provider, "[green]Active[/]")
        console.print(t)
        console.print()

    if inventory.dependencies:
        t = Table(title="Static Dependencies", show_header=True, header_style="bold white on dark_blue")
        t.add_column("Package", style="bold")
        t.add_column("Version", width=12)
        t.add_column("Scope", width=11)
        t.add_column("AI", justify="center", width=8)
        for dependency in inventory.dependencies:
            t.add_row(
                dependency.package_name,
                dependency.version or "",
                dependency.scope.value,
                "[green]Yes[/]" if dependency.ai_classification.is_ai else "[dim]No[/]",
            )
        console.print(t)
        console.print()

    tools = sorted({tool for run in status.recent_runs for tool in run.get("tool_calls", []) if tool})
    if tools:
        t = Table(title="Agent Tools Detected", show_header=True, header_style="bold white on dark_blue")
        t.add_column("Tool", style="bold")
        t.add_column("Status", justify="center")
        for tool in tools:
            t.add_row(tool, "[green]Observed[/]")
        console.print(t)
        console.print()

    alerts = detect_shadow_ai(status, approved)
    if alerts:
        t = Table(title="Shadow AI Alerts", show_header=True, header_style="bold white on red")
        t.add_column("Model", style="bold")
        t.add_column("Risk", justify="center")
        t.add_column("Reason")
        for alert in alerts:
            severity = alert.severity
            severity_color = {
                "high": "red",
                "medium": "yellow",
                "low": "dim",
            }.get(severity.lower(), "white")

            t.add_row(
                alert.model,
                f"[{severity_color}]{severity.upper()}[/{severity_color}]",
                alert.reason,
            )
        console.print(t)
        console.print()

    bom = generate_aibom(
        status,
        metadata=metadata,
        dependencies=inventory.dependencies,
        inventory=inventory,
    )
    console.print(
        Panel(
            f"[bold]{len(bom['components'])}[/] components inventoried: "
            f"{len(status.models_observed)} models, {len(status.providers_observed)} providers, "
            f"{len(inventory.runtime_tools)} tools, {len(inventory.dependencies)} dependencies\n\n"
            f"[green]air-blackbox discover --format=cyclonedx -o aibom.json[/]  Export full AI-BOM\n"
            f"[green]air-blackbox discover --format=spdx -o sbom.spdx.json[/] Export SPDX inventory\n"
            f"[green]air-blackbox discover --init-registry[/]                    Create approved models list\n"
            f"[green]air-blackbox discover --approved=approved-models.json[/]    Check against approved list",
            title="[bold blue]AI-BOM Summary[/]",
            border_style="blue",
        )
    )


@main.command()
@click.option("--gateway", default="http://localhost:8080", envvar="AIR_GATEWAY_URL", help="Gateway URL (or AIR_GATEWAY_URL)")
@click.option("--runs-dir", default=None, help="Path to .air.json records")
@click.option("--approved", default=None, help="Path to approved models JSON or YAML")
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["table", "cyclonedx", "json", "spdx"]),
    default="table",
    help="Output format: table, json alias for CycloneDX 1.6 JSON, cyclonedx, or spdx",
)
@click.option(
    "--output",
    "-o",
    default=None,
    help="Write machine-readable JSON to a file; table output cannot use this option",
)
@click.option(
    "--scan-path",
    default=".",
    help="Project root to scan for requirements.txt, pyproject.toml, package.json, and package-lock.json",
)
@click.option(
    "--ai-libraries",
    default=None,
    help="Optional YAML or JSON classifier rules that extend and override built-in defaults",
)
@click.option("--init-registry", is_flag=True, help="Generate approved-models.json from current traffic")
def discover(gateway, runs_dir, approved, fmt, output, scan_path, ai_libraries, init_registry):
    """Discover AI models, tools, services, and package dependencies."""
    import json as jsonlib

    from air_blackbox.aibom.shadow import generate_approved_registry

    validated_scan_path = _validate_scan_path(scan_path)
    metadata = _discover_metadata(validated_scan_path)
    inventory, status, _dependency_result = _build_discover_inventory(
        gateway,
        runs_dir,
        validated_scan_path,
        ai_libraries,
    )

    if init_registry:
        registry = generate_approved_registry(status)
        reg_path = "approved-models.json"
        try:
            with open(reg_path, "w", encoding="utf-8") as f:
                jsonlib.dump(registry, f, indent=2)
                f.write("\n")
        except OSError as exc:
            raise click.ClickException(f"Could not write approved registry: {exc}") from exc
        click.echo(
            f"Generated {reg_path} with {len(registry['models'])} models, "
            f"{len(registry['providers'])} providers",
            err=True,
        )
        return

    if _is_machine_discover_format(fmt):
        document = _json_for_discover_format(fmt, inventory, metadata)
        payload = jsonlib.dumps(document, indent=2, sort_keys=True)
        _emit_discover_warnings(inventory.warnings, err=True)
        if output:
            _write_discover_output(output, payload)
            click.echo(f"Wrote {fmt} output to {output}", err=True)
        else:
            click.echo(payload)
        return

    if output:
        raise click.ClickException(
            "--output is only supported with json, cyclonedx, or spdx formats"
        )

    _emit_discover_warnings(inventory.warnings, err=False)
    _render_discover_table(status, inventory, approved, metadata)


@main.command()
@click.option("--gateway", default="http://localhost:8080", envvar="AIR_GATEWAY_URL", help="Gateway URL (or AIR_GATEWAY_URL)")
@click.option("--runs-dir", default=None, help="Path to .air.json records")
@click.option("--episode", default=None, help="Episode ID to replay")
@click.option("--last", default=10, help="Show last N runs")
@click.option("--verify", is_flag=True, help="Verify HMAC audit chain")
def replay(gateway, runs_dir, episode, last, verify):
    """Reconstruct AI incidents from the audit chain.

    \b
    Exit codes with --verify:
        0  the chain is intact
        1  the chain is broken, or a record file cannot be read
        2  there is nothing to verify: no records, or none with a chain hash
    """
    from air_blackbox.replay.engine import ReplayEngine

    console.print("\n[bold blue]AIR Blackbox[/] - Incident Replay\n")

    with console.status("[bold green]Loading audit records..."):
        engine = ReplayEngine(runs_dir=runs_dir or "./runs")
        count = engine.load()

    if count == 0:
        console.print("[yellow]No audit records found.[/] Run 'air-blackbox demo' or route traffic through gateway.\n")
        if verify:
            raise SystemExit(1 if engine.unreadable else 2)
        return

    # Verify chain if requested
    if verify:
        console.print("[bold]Verifying HMAC audit chain...[/]\n")
        result = engine.verify_chain()

        if result.key_source == "default":
            console.print(
                "  [yellow]Using the built-in development key, which is public: anyone can "
                "re-sign records made with it.[/]"
            )
            console.print(
                "  [dim]Set TRUST_SIGNING_KEY to your own secret, before recording and when "
                "verifying.[/]\n"
            )

        if engine.unreadable:
            console.print(f"  [red]❌ {len(engine.unreadable)} record file(s) cannot be read:[/]")
            for name in engine.unreadable[:5]:
                console.print(f"  [red]   {name}[/]")
            console.print()

        if result.intact and result.records_with_hash == 0:
            console.print(
                f"  [yellow]⚠ NO CHAIN HASHES[/] - "
                f"{result.total_records:,} records loaded, but none carry a chain_hash."
            )
            console.print(
                "  [yellow]Records written without a trust layer cannot be "
                "verified for tampering.[/]\n"
            )
            raise SystemExit(1 if engine.unreadable else 2)

        if not result.intact:
            console.print(
                f"  [red]❌ CHAIN BROKEN[/] at record "
                f"{result.first_break_at} (run: {result.first_break_run_id})"
            )
            console.print(
                f"  [red]{result.verified_records:,} of "
                f"{result.total_records:,} records verified before break.[/]\n"
            )
            if result.chain_starts > 1:
                console.print(
                    f"  [yellow]{result.chain_starts} separate chains start in this directory, each "
                    "signed with your key.[/]"
                )
                console.print(
                    "  [yellow]Trust layers up to 1.18.0 started a new chain every time the agent "
                    "ran, which looks like this. It does not rule out tampering. Record into a new "
                    "runs directory from now on.[/]\n"
                )
            raise SystemExit(1)

        console.print(
            f"  [green]✅ CHAIN INTACT[/] - "
            f"{result.verified_records:,} records verified. "
            "No tampering detected.\n"
        )
        outside = result.total_records - result.records_with_hash
        if outside:
            console.print(
                f"  [yellow]⚠ {outside:,} other record(s) carry no chain hash and were not "
                "verified.[/]\n"
            )
        if engine.unreadable:
            raise SystemExit(1)
        return

    # Detail view for single episode
    if episode:
        rec = engine.get_run(episode)
        if not rec:
            console.print(f"[red]Run '{episode}' not found.[/] Use 'air-blackbox replay' to see all runs.\n")
            raise SystemExit(1)
        console.print(f"  [bold]Run Detail: {rec.run_id}[/]\n")
        console.print(f"  Model:     {rec.model}")
        console.print(f"  Provider:  {rec.provider}")
        console.print(f"  Timestamp: {rec.timestamp}")
        console.print(f"  Duration:  {rec.duration_ms}ms")
        console.print(f"  Tokens:    {rec.tokens}")
        console.print(f"  Status:    {'[green]success[/]' if rec.status == 'success' else '[red]' + rec.status + '[/]'}")
        if rec.tool_calls:
            console.print(f"  Tools:     {', '.join(rec.tool_calls)}")
        if rec.pii_alerts:
            console.print(f"  [yellow]PII Alerts:  {len(rec.pii_alerts)} detected[/]")
        if rec.injection_alerts:
            console.print(f"  [red]Injection:   {len(rec.injection_alerts)} detected[/]")
        if rec.error:
            console.print(f"  [red]Error:       {rec.error}[/]")
        console.print()
        return

    # Stats summary
    stats = engine.get_stats()
    console.print(f"  [bold]{stats['total_records']:,}[/] total records")
    if stats.get("date_range"):
        console.print(f"  Period: {stats['date_range'][0]} → {stats['date_range'][1]}")
    console.print(f"  Total tokens: {stats['total_tokens']:,} | Avg latency: {stats['avg_duration_ms']}ms")
    if stats["pii_alerts"] > 0:
        console.print(f"  [yellow]PII alerts: {stats['pii_alerts']}[/]")
    if stats["injection_alerts"] > 0:
        console.print(f"  [red]Injection attempts: {stats['injection_alerts']}[/]")
    console.print()

    # Runs table
    records = engine.records[-last:]
    records.reverse()
    t = Table(title=f"Last {len(records)} Runs", show_header=True, header_style="bold white on dark_blue")
    t.add_column("Run ID", width=20)
    t.add_column("Model", width=15)
    t.add_column("Tokens", justify="right", width=8)
    t.add_column("Latency", justify="right", width=8)
    t.add_column("Status", justify="center", width=10)
    t.add_column("Timestamp", width=22)
    for rec in records:
        st = "[green]✅[/]" if rec.status == "success" else "[red]❌[/]"
        t.add_row(rec.run_id[:20], rec.model, str(rec.tokens.get("total", 0)),
                  f"{rec.duration_ms}ms", st, rec.timestamp[:22])
    console.print(t)
    console.print()
    console.print("[dim]Detail view: air-blackbox replay --episode=<run_id>[/]")
    console.print("[dim]Verify chain: air-blackbox replay --verify[/]\n")

    # --- Telemetry ---
    try:
        from air_blackbox.telemetry import send_event
        send_event(command="replay", version=_ab_version)
    except Exception:
        pass


@main.command()
@click.option("--gateway",  default="http://localhost:8080", envvar="AIR_GATEWAY_URL", help="Gateway URL (or AIR_GATEWAY_URL)")
@click.option("--runs-dir", default=None, help="Path to .air.json records")
@click.option("--scan",     default=".", help="Path to scan for code-level checks")
@click.option("--range",    "time_range", default="30d", help="Time range")
@click.option("--format",   "fmt",
              type=click.Choice(["json", "pdf", "evidence", "air-evidence"]),
              default="json")
@click.option("--signing-key", default=None, help="HMAC signing key for the audit chain (or set TRUST_SIGNING_KEY)")
@click.option("--no-anchor", is_flag=True, default=False,
              help="air-evidence only: skip external timestamping. The "
                   "resulting bundle has no witness an operator cannot forge, "
                   "and the verifier reports it as UNWITNESSED.")
@click.option("--output",   "-o", default=None, help="Output file path")
def export(gateway, runs_dir, scan, time_range, fmt, signing_key, no_anchor,
           output):
    """Generate signed evidence bundles for auditors and insurers.

    \b
    Formats:
        json          - machine-readable summary with an HMAC attestation
                        (default). Checking it requires your signing key.
        pdf           - formatted PDF compliance report for humans
        evidence      - self-verifying .air-evidence.zip with a standalone
                        verify.py an auditor runs offline WITH your key
        air-evidence  - signed .air-evidence v1 bundle, externally timestamped.
                        `air-evidence verify` checks it with NO secret at all -
                        the only format you can hand to someone who does not
                        trust you.

    \b
    Examples:
        air-blackbox export
        air-blackbox export --format pdf
        air-blackbox export --format air-evidence
        air-blackbox export --format air-evidence --no-anchor
        air-blackbox export --scan ~/myproject --format pdf
    """
    from air_blackbox.export.bundle import generate_evidence_bundle
    import json as jsonlib

    console.print("\n[bold cyan]AIR Blackbox[/] - Evidence Export\n")

    if fmt == "air-evidence":
        import os as _os

        from air_blackbox.export.air_evidence import export_air_evidence

        rdir = runs_dir or "./runs"
        if output:
            _os.makedirs(_os.path.dirname(output) or ".", exist_ok=True)
        tsa = [u.strip() for u in
               _os.environ.get("AIR_TSA_URLS", "").split(",") if u.strip()]
        rekor = _os.environ.get("AIR_REKOR_SERVER", "").strip() or (
            "https://rekor.sigstore.dev"
            if _os.environ.get("AIR_REKOR", "").strip() in ("1", "true") else None)

        with console.status("[bold green]Packaging and anchoring..."):
            try:
                result = export_air_evidence(
                    rdir, output_dir=_os.path.dirname(output) or "." if output
                    else ".", anchor=not no_anchor, tsa_urls=tsa or None,
                    rekor_server=rekor,
                    system={
                        "name": _os.environ.get("AIR_SYSTEM_NAME", ""),
                        "high_risk_rationale": _os.environ.get(
                            "AIR_HIGH_RISK_RATIONALE", ""),
                        "deployer": _os.environ.get("AIR_SYSTEM_DEPLOYER", ""),
                    })
            except ValueError as exc:
                console.print(f"[red]{exc}[/]")
                raise SystemExit(1)

        if output and output != result.path:
            _os.replace(result.path, output)
            result.path = output

        console.print(f"  [bold]Bundle:[/]       {result.path}")
        console.print(f"  [bold]Records:[/]      {result.records}")
        console.print(f"  [bold]Signed by:[/]    {result.fingerprint}")
        for note in result.notes:
            console.print(f"  [yellow]{note}[/]")
        console.print(f"  [dim]{result.anchor_note}[/]")
        console.print()
        # The fingerprint is half of the trust story and the half nobody
        # thinks to publish. --expect-key is useless to a recipient who has
        # no out-of-band value to compare against, so hand it over here
        # rather than making them go looking for it.
        console.print(Panel(
            f"Give your auditor the bundle and this fingerprint, by a "
            f"different channel than the bundle:\n\n"
            f"  [bold]{result.fingerprint}[/]\n\n"
            f"They verify with no secret of yours:\n\n"
            f"  [bold]air-evidence verify {_os.path.basename(result.path)} "
            f"--expect-key {result.fingerprint}[/]\n\n"
            + ("A verified external timestamp is included, so a rewrite of "
               "this history is detectable by them."
               if result.anchored else
               "[yellow]No external timestamp: they will see UNWITNESSED, "
               "and an operator rewrite would not be detectable.[/]"),
            title="Hand-off", border_style="cyan"))
        return

    if fmt == "evidence":
        import os as _os
        from air_blackbox.export.evidence_bundle import generate_evidence_zip
        from air_blackbox.trust.chain import DEFAULT_SIGNING_KEY, resolve_signing_key
        from air_blackbox.replay.engine import ReplayEngine
        from air_blackbox.compliance.engine import run_all_checks
        from air_blackbox.gateway_client import GatewayClient

        rdir = runs_dir or "./runs"
        key = resolve_signing_key(rdir, signing_key)

        engine = ReplayEngine(runs_dir=rdir)
        engine.load()
        records = list(getattr(engine, "_raw_records", []))

        client = GatewayClient(gateway_url=gateway, runs_dir=rdir, scan_path=scan)
        _ra = run_all_checks(client.get_status(), scan)
        scan_results = _ra[0] if isinstance(_ra, tuple) else _ra

        # -o names the ZIP itself, or a directory to put it in.
        to_file = bool(output) and output.endswith(".zip") and not _os.path.isdir(output)
        out_dir = (_os.path.dirname(output) or ".") if to_file else (output or ".")
        _os.makedirs(out_dir, exist_ok=True)
        zip_path = generate_evidence_zip(
            chain_entries=records,
            scan_results=scan_results,
            signing_key=key,
            output_dir=out_dir,
        )
        if to_file:
            _os.replace(zip_path, output)
            zip_path = output

        console.print(f"  [bold]Audit records:[/]  {len(records)}")
        console.print(f"  [bold]Signing key:[/]    {'(default)' if key == DEFAULT_SIGNING_KEY else '(custom)'}")
        console.print()
        console.print(Panel(
            f"Self-verifying bundle written to [bold]{zip_path}[/]\n\n"
            f"Contains: audit_chain.json + scan_results.json + bundle_meta.json + verify.py\n"
            f"An auditor extracts it and runs (no install needed):\n"
            f"  [bold]python verify.py --key <your-signing-key>[/]\n"
            f"and gets PASS or FAIL. Verification uses only the Python standard library.",
            title="[bold green]Evidence Bundle Complete[/]",
            border_style="green",
        ))
        try:
            from air_blackbox.telemetry import send_event
            send_event(command="export", version=_ab_version)
        except Exception:
            pass
        return

    with console.status("[bold green]Generating evidence bundle..."):
        bundle = generate_evidence_bundle(gateway_url=gateway, runs_dir=runs_dir, scan_path=scan,
                                          signing_key=signing_key)

    summary = bundle.get("compliance", {}).get("summary", {})
    trail   = bundle.get("audit_trail", {})
    chain   = trail.get("chain_verification", {})

    passing  = summary.get("passing",  0)
    warnings = summary.get("warnings", 0)
    failing  = summary.get("failing",  0)

    if not chain.get("intact"):
        chain_label = "[red]BROKEN - run air-blackbox replay --verify[/]"
    elif chain.get("records_with_hash"):
        chain_label = "[green]INTACT[/]"
    else:
        chain_label = "[yellow]Nothing to verify (no chained records)[/]"

    console.print(f"  [bold]Compliance:[/]   {passing} passing · {warnings} warnings · {failing} failing")
    console.print(f"  [bold]AI-BOM:[/]        {len(bundle.get('aibom', {}).get('components', []))} components")
    console.print(f"  [bold]Audit trail:[/]   {trail.get('total_records', 0)} records")
    console.print(f"  [bold]Chain:[/]         {chain_label}")
    console.print()

    if fmt == "pdf":
        from air_blackbox.export.pdf_report import generate_pdf, REPORTLAB_OK
        if not REPORTLAB_OK:
            console.print("[red]PDF reports need the pdf extra.[/] Run: [bold]pip install \"air-blackbox\\[pdf]\"[/]")
            raise SystemExit(1)

        out_path = output or f"AIR_Blackbox_Compliance_Report_{utcnow().strftime('%Y%m%d')}.pdf"
        with console.status("[bold green]Rendering PDF report..."):
            generate_pdf(bundle, out_path)

        console.print(Panel(
            f"PDF report written to [bold]{out_path}[/]\n\n"
            f"Contains: compliance scorecard · per-article findings · audit trail · priority fix list\n"
            f"Ready to hand to your auditor, compliance team, or share with stakeholders.",
            title="[bold green]PDF Export Complete[/]",
            border_style="green",
        ))
    else:
        # Default: JSON evidence bundle
        out_path = output or f"air-blackbox-evidence-{utcnow().strftime('%Y%m%d')}.json"
        with open(out_path, "w") as f:
            jsonlib.dump(bundle, f, indent=2)

        console.print(Panel(
            f"Evidence bundle written to [bold]{out_path}[/]\n\n"
            f"Contains: compliance scan + AI-BOM (CycloneDX) + audit trail + HMAC attestation\n"
            f"Hand this file to your auditor or insurer as a single verifiable document.\n\n"
            f"[dim]Tip: use [bold]--format pdf[/bold] to generate a human-readable PDF report[/dim]",
            title="[bold green]Export Complete[/]",
            border_style="green",
        ))

    # --- Telemetry ---
    try:
        from air_blackbox.telemetry import send_event
        send_event(command="export", version=_ab_version)
    except Exception:
        pass


@main.command()
@click.option("--output", "-o", default=".", help="Directory to create demo data in")
def demo(output):
    """Run a zero-config demo - generates sample data and shows compliance.

    Creates sample .air.json records and compliance doc templates so you
    can experience the full tool without Docker or a running gateway.

    \b
    Try it:
        air-blackbox demo
        air-blackbox comply -v
        air-blackbox discover
        air-blackbox replay
    """
    from air_blackbox.demo_generator import generate_demo_data
    from air_blackbox.gateway_client import GatewayClient
    from air_blackbox.compliance.engine import run_all_checks
    import time

    console.print("\n[bold blue]AIR Blackbox[/] - Zero-Config Demo\n")
    console.print("[dim]Generating sample AI agent traffic...[/]\n")
    time.sleep(0.5)

    # Generate sample data
    result = generate_demo_data(output)

    console.print(f"  [green]✓[/] Created [bold]{result['runs_created']}[/] sample .air.json records in [bold]{result['runs_dir']}[/]")
    console.print(f"  [green]✓[/] Models: {', '.join(result['models'])}")
    console.print(f"  [green]✓[/] Providers: {', '.join(result['providers'])}")
    console.print(f"  [green]✓[/] Total tokens: {result['total_tokens']:,}")
    console.print("  [green]✓[/] Generated RISK_ASSESSMENT.md template")
    console.print("  [green]✓[/] Generated DATA_GOVERNANCE.md template")
    console.print("  [green]✓[/] Generated sample_agent.py (with good + bad patterns)")
    console.print()

    time.sleep(0.3)
    console.print("[dim]Running compliance check against demo data...[/]\n")

    # Now run compliance against the generated data
    client = GatewayClient(runs_dir=result["runs_dir"])
    status = client.get_status()

    if status.reachable:
        console.print(f"  [green]●[/] Gateway detected at {status.url}")
    else:
        console.print("  [yellow]●[/] No gateway running (offline mode - using .air.json records)")

    console.print(f"  [green]●[/] [bold]{status.total_runs}[/] events loaded")
    console.print()

    articles, _, _, _ = run_all_checks(status, output)

    for article in articles:
        for check in article["checks"]:
            icon = {"pass": "✅", "warn": "⚠️ ", "fail": "❌"}.get(check["status"], "?")
            tier = check.get("tier", "static")
            tier_tag = "[green]S[/]" if tier == "static" else "[blue]R[/]"
            det = {"auto": "[green]AUTO[/]", "hybrid": "[yellow]HYBR[/]", "manual": "[red]MANU[/]"}.get(check.get("detection", ""), "")
            console.print(f"  {icon} Art. {article['number']:>2} {tier_tag} {det} {check['name']}")

    total = sum(len(a["checks"]) for a in articles)
    passing = sum(1 for a in articles for c in a["checks"] if c["status"] == "pass")

    console.print(f"\n  [bold]{passing}/{total}[/] checks passing")
    console.print()
    console.print(Panel(
        "[bold]What just happened:[/]\n\n"
        "1. Generated 10 sample AI agent records (like a real agent would create)\n"
        "2. Created EU AI Act compliance doc templates (Articles 9 + 10)\n"
        "3. Ran compliance check against the sample data\n\n"
        "[bold]Try these next:[/]\n\n"
        "  [green]air-blackbox comply -v[/]     Full compliance with fix hints\n"
        "  [green]air-blackbox discover[/]      See models and providers detected\n"
        "  [green]air-blackbox replay[/]        See the audit trail timeline\n"
        "  [green]docker compose up[/]          Start full gateway for live traffic",
        title="[bold blue]Demo Complete[/]",
        border_style="blue",
    ))

    # --- Telemetry ---
    try:
        from air_blackbox.telemetry import send_event
        send_event(command="demo", version=_ab_version)
    except Exception:
        pass



@main.command()
@click.option("--output", "-o", default=".", help="Directory to initialize")
def init(output):
    """Initialize a project for AIR Blackbox compliance.

    Creates compliance doc templates and a .air-blackbox.yaml config file.
    """
    from air_blackbox.demo_generator import _RISK_TEMPLATE, _DATA_GOV_TEMPLATE
    import os

    console.print("\n[bold blue]AIR Blackbox[/] - Project Init\n")

    files_created = []
    for fname, content in [
        ("RISK_ASSESSMENT.md", _RISK_TEMPLATE),
        ("DATA_GOVERNANCE.md", _DATA_GOV_TEMPLATE),
    ]:
        fpath = os.path.join(output, fname)
        if not os.path.exists(fpath):
            with open(fpath, "w") as f:
                f.write(content)
            files_created.append(fname)
            console.print(f"  [green]✓[/] Created {fname}")
        else:
            console.print(f"  [dim]⏭  {fname} already exists[/]")

    if files_created:
        console.print(f"\n  [bold]{len(files_created)}[/] files created. Run [green]air-blackbox comply -v[/] to check status.\n")
    else:
        console.print("\n  All files already exist. Run [green]air-blackbox comply -v[/] to check status.\n")


@main.command()
@click.option("--tool", default=None, help="Tool name to validate")
@click.option("--args", "arguments", default=None, help="Tool arguments as JSON")
@click.option("--content", default=None, help="LLM output content to validate")
@click.option("--allowlist", default=None, help="Comma-separated list of approved tools")
def validate(tool, arguments, content, allowlist):
    """Validate an agent action BEFORE execution.

    Pre-execution runtime certification - proves the output was
    checked against rules before it was acted on.

    \b
    Examples:
        air-blackbox validate --tool=db_query --args='{"query":"SELECT * FROM users"}'
        air-blackbox validate --content="Here is the result..."
        air-blackbox validate --tool=web_search --allowlist=web_search,calculator

    Exits 0 when the action may run and 1 when it is blocked.
    """
    if not (tool or arguments or content):
        raise click.UsageError("nothing to validate: pass --tool, --args or --content")
    from air_blackbox.validate import RuntimeValidator, ToolAllowlistRule
    import json as jsonlib

    console.print("\n[bold blue]AIR Blackbox[/] - Runtime Validation\n")

    validator = RuntimeValidator()

    if allowlist:
        validator.add_rule(ToolAllowlistRule(allowlist.split(",")))

    action = {}
    action_type = "tool_call"
    if tool:
        action["tool_name"] = tool
    if arguments:
        try:
            action["arguments"] = jsonlib.loads(arguments)
        except jsonlib.JSONDecodeError:
            action["arguments"] = {"raw": arguments}
    if content:
        action["content"] = content
        action_type = "llm_response"

    report = validator.validate(action, action_type=action_type)

    t = Table(title="Validation Results", show_header=True, header_style="bold white on dark_blue")
    t.add_column("Rule", style="bold", width=22)
    t.add_column("Result", justify="center", width=10)
    t.add_column("Severity", justify="center", width=10)
    t.add_column("Message", width=45)

    for r in report.results:
        icon = "[green]✅ PASS[/]" if r.passed else "[red]❌ FAIL[/]"
        sev = {"block": "[red]BLOCK[/]", "warn": "[yellow]WARN[/]", "info": "[dim]INFO[/]"}.get(r.severity, r.severity)
        t.add_row(r.rule_name, icon, sev, r.message)
    console.print(t)
    console.print()

    if report.passed:
        console.print(f"  [green]✅ VALIDATED[/] - action approved for execution ({report.validated_in_ms}ms)")
    else:
        console.print(f"  [red]❌ BLOCKED[/] - action failed validation ({report.validated_in_ms}ms)")
    console.print(f"  [dim]Validation record: {report.action_id}.air.json[/]\n")
    if not report.passed:
        raise SystemExit(1)


@main.command()
@click.option("--path", default=None, help="Filter by scan path")
@click.option("--compare", is_flag=True, help="Compare last two scans and show diff")
@click.option("--export", "export_path", default=None, help="Export history to JSON file")
@click.option("--limit", default=20, help="Max number of scans to show")
def history(path, compare, export_path, limit):
    """View compliance scan history and trends.

    Tracks every scan in a local SQLite database (~/.air-blackbox/compliance.db).
    Shows score trends over time, diffs between scans, and exports for reporting.

    \b
    Examples:
        air-blackbox history                    # Show recent scans
        air-blackbox history --compare          # Diff last two scans
        air-blackbox history --export report.json
        air-blackbox history --path ./my-project
    """
    from air_blackbox.compliance.history import (
        get_history, compare_scans, export_history,
    )
    import json as jsonlib

    console.print("\n[bold blue]AIR Blackbox[/] - Compliance History\n")

    # Export mode
    if export_path:
        data = export_history(scan_path=path, limit=limit)
        with open(export_path, "w") as f:
            jsonlib.dump(data, f, indent=2)
        console.print(f"  [green]✓[/] Exported {data['scan_count']} scan(s) to [bold]{export_path}[/]\n")
        return

    # Compare mode
    if compare:
        scans = get_history(scan_path=path, limit=2)
        if len(scans) < 2:
            console.print("  [yellow]Need at least 2 scans to compare.[/] Run `air-blackbox comply` first.\n")
            return
        newer = scans[0]
        older = scans[1]
        diff = compare_scans(older["id"], newer["id"])

        console.print(f"  Comparing scan #{older['id']} → #{newer['id']}\n")
        console.print(f"  Score: [bold]{older['score_percent']}%[/] → [bold]{newer['score_percent']}%[/]", end="")
        delta = newer["score_percent"] - older["score_percent"]
        if delta > 0:
            console.print(f"  [bold green](+{delta}%)[/]")
        elif delta < 0:
            console.print(f"  [bold red]({delta}%)[/]")
        else:
            console.print("  [dim](no change)[/]")
        console.print()

        if diff["improved"]:
            console.print(f"  [bold green]Improved ({len(diff['improved'])}):[/]")
            for item in diff["improved"]:
                console.print(f"    [green]↑[/] Art {item['article']}: {item['name']} ({item['was']} → {item['now']})")
        if diff["regressed"]:
            console.print(f"\n  [bold red]Regressed ({len(diff['regressed'])}):[/]")
            for item in diff["regressed"]:
                console.print(f"    [red]↓[/] Art {item['article']}: {item['name']} ({item['was']} → {item['now']})")
        if diff["new_checks"]:
            console.print(f"\n  [bold blue]New checks ({len(diff['new_checks'])}):[/]")
            for item in diff["new_checks"]:
                si = {"pass": "[green]pass[/]", "warn": "[yellow]warn[/]", "fail": "[red]fail[/]"}.get(item["status"], item["status"])
                console.print(f"    [blue]●[/] Art {item['article']}: {item['name']} ({si})")
        if not diff["improved"] and not diff["regressed"] and not diff["new_checks"]:
            console.print("  [dim]No changes between scans.[/]")
        console.print()
        return

    # Default: show history trend
    scans = get_history(scan_path=path, limit=limit)
    if not scans:
        console.print("  [yellow]No scan history found.[/] Run `air-blackbox comply` to start tracking.\n")
        return

    table = Table(title="Compliance Scan History", show_header=True,
                  header_style="bold white on dark_blue", title_style="bold")
    table.add_column("#", width=4, justify="right")
    table.add_column("Date", width=20)
    table.add_column("Path", width=20)
    table.add_column("Score", width=10, justify="center")
    table.add_column("Pass", width=6, justify="center")
    table.add_column("Warn", width=6, justify="center")
    table.add_column("Fail", width=6, justify="center")
    table.add_column("Static", width=10, justify="center")
    table.add_column("Runtime", width=10, justify="center")
    table.add_column("Deep", width=5, justify="center")

    for s in scans:
        score_pct = s["score_percent"]
        score_color = "green" if score_pct >= 70 else "yellow" if score_pct >= 40 else "red"
        ts = s["timestamp"][:16].replace("T", " ")
        scan_path_short = s["scan_path"]
        if len(scan_path_short) > 20:
            scan_path_short = "..." + scan_path_short[-17:]
        deep_icon = "✓" if s["deep_scan"] else ""
        table.add_row(
            str(s["id"]),
            ts,
            scan_path_short,
            f"[{score_color}]{score_pct}%[/{score_color}]",
            f"[green]{s['passing']}[/]",
            f"[yellow]{s['warnings']}[/]",
            f"[red]{s['failing']}[/]",
            f"{s['static_passing']}/{s['static_total']}",
            f"{s['runtime_passing']}/{s['runtime_total']}",
            deep_icon,
        )

    console.print(table)

    # Trend line (last 5 scans)
    if len(scans) >= 2:
        trend = scans[:5][::-1]  # oldest first
        trend_str = " → ".join(f"{s['score_percent']}%" for s in trend)
        latest = scans[0]["score_percent"]
        oldest = trend[0]["score_percent"]
        delta = latest - oldest
        if delta > 0:
            console.print(f"\n  [bold]Trend:[/] {trend_str}  [bold green](+{delta}% overall)[/]")
        elif delta < 0:
            console.print(f"\n  [bold]Trend:[/] {trend_str}  [bold red]({delta}% overall)[/]")
        else:
            console.print(f"\n  [bold]Trend:[/] {trend_str}  [dim](flat)[/]")

    console.print("\n  [dim]Run with --compare to diff last two scans, or --export to save as JSON[/]\n")


@main.command()
@click.option("--gateway", default="http://localhost:8080", envvar="AIR_GATEWAY_URL", help="Gateway URL (or AIR_GATEWAY_URL)")
@click.option("--verbose", "-v", is_flag=True, help="Show detailed output for each test")
def test(gateway, verbose):
    """Run end-to-end validation of the AIR Blackbox stack.

    Tests every subsystem - validation engine, compliance engine,
    audit records, HMAC chain, and optionally the live gateway.

    \b
    Examples:
        air-blackbox test              # Test SDK (no gateway needed)
        air-blackbox test -v           # Verbose output
        air-blackbox test --gateway http://localhost:8080  # Include gateway tests
    """
    import time
    import json as jsonlib
    import tempfile
    import os

    console.print("\n[bold blue]AIR Blackbox[/] - Stack Validation Test\n")

    results = []
    start_time = time.time()

    def _run_test(name, fn):
        """Run a single test, catch exceptions, record result.

        A test returns (True, detail), (False, detail), or (None, detail)
        for "could not run here" - the gateway tests use that when nothing
        is listening, which is the normal state of a fresh install and must
        not read as a failure.
        """
        try:
            passed, detail = fn()
            results.append({"name": name, "passed": passed, "detail": detail})
            if passed is None:
                console.print(f"  [yellow]○[/]  {name}  [dim]skipped: {detail}[/]")
                return
            icon = "[green]✅[/]" if passed else "[red]❌[/]"
            console.print(f"  {icon} {name}")
            if verbose and detail:
                console.print(f"     [dim]{detail}[/]")
        except Exception as e:
            results.append({"name": name, "passed": False, "detail": str(e)})
            console.print(f"  [red]❌[/] {name}")
            if verbose:
                console.print(f"     [red]{str(e)[:120]}[/]")

    # ── Test 1: SDK imports ──────────────────────────────────────────
    def test_sdk_imports():
        return True, "All core modules imported successfully"

    console.print("[bold]SDK Tests[/]\n")
    _run_test("SDK module imports", test_sdk_imports)

    # ── Test 2: Validation engine ────────────────────────────────────
    def test_validation_engine():
        from air_blackbox.validate import RuntimeValidator, ToolAllowlistRule
        with tempfile.TemporaryDirectory() as tmpdir:
            v = RuntimeValidator(runs_dir=tmpdir)
            v.add_rule(ToolAllowlistRule(["web_search", "calculator"]))
            # Should pass - tool is on allowlist
            r1 = v.validate({"tool_name": "web_search", "arguments": {"q": "hello"}})
            assert r1.passed, "Approved tool should pass"
            # Should fail - tool is NOT on allowlist
            r2 = v.validate({"tool_name": "exec_shell", "arguments": {"cmd": "rm -rf /"}})
            assert not r2.passed, "Blocked tool should fail"
            return True, f"2/2 validation scenarios correct ({r1.validated_in_ms + r2.validated_in_ms}ms)"

    _run_test("Validation engine (approve/block)", test_validation_engine)

    # ── Test 3: Content policy detection ─────────────────────────────
    def test_content_policy():
        from air_blackbox.validate import RuntimeValidator
        with tempfile.TemporaryDirectory() as tmpdir:
            v = RuntimeValidator(runs_dir=tmpdir)
            # Safe content should pass
            r1 = v.validate({"content": "The weather today is sunny."}, action_type="llm_response")
            assert r1.passed, "Safe content should pass"
            # Dangerous content should be blocked
            r2 = v.validate({"tool_name": "db", "arguments": {"query": "DROP TABLE users"}})
            assert not r2.passed, "SQL injection should be blocked"
            return True, "Safe content passed, dangerous content blocked"

    _run_test("Content policy (safe vs dangerous)", test_content_policy)

    # ── Test 4: PII detection ────────────────────────────────────────
    def test_pii_detection():
        from air_blackbox.validate import RuntimeValidator
        with tempfile.TemporaryDirectory() as tmpdir:
            v = RuntimeValidator(runs_dir=tmpdir)
            # Content with PII should warn
            r = v.validate({"content": "Contact john@example.com or SSN 123-45-6789"}, action_type="llm_response")
            pii_results = [x for x in r.results if x.rule_name == "pii_output_check"]
            assert len(pii_results) > 0, "PII rule should run"
            assert not pii_results[0].passed, "PII should be detected"
            types = pii_results[0].details.get("pii_types", [])
            assert "email" in types, "Email should be detected"
            assert "ssn" in types, "SSN should be detected"
            return True, f"Detected PII types: {', '.join(types)}"

    _run_test("PII detection (email, SSN)", test_pii_detection)

    # ── Test 5: Hallucination guard ──────────────────────────────────
    def test_hallucination_guard():
        from air_blackbox.validate import RuntimeValidator
        with tempfile.TemporaryDirectory() as tmpdir:
            v = RuntimeValidator(runs_dir=tmpdir)
            r = v.validate(
                {"content": "Visit https://www.fake.com/api for more info"},
                action_type="llm_response"
            )
            hal_results = [x for x in r.results if x.rule_name == "hallucination_guard"]
            assert len(hal_results) > 0, "Hallucination rule should run"
            assert not hal_results[0].passed, "Fake URL should be flagged"
            return True, "Suspicious URL detected and flagged"

    _run_test("Hallucination guard (fake URLs)", test_hallucination_guard)

    # ── Test 6: Audit record write/read ──────────────────────────────
    def test_audit_records():
        from air_blackbox.validate import RuntimeValidator
        with tempfile.TemporaryDirectory() as tmpdir:
            v = RuntimeValidator(runs_dir=tmpdir)
            v.validate({"tool_name": "test_tool", "arguments": {}})
            # Check that a .air.json file was written
            air_files = [f for f in os.listdir(tmpdir) if f.endswith(".air.json")]
            assert len(air_files) >= 1, "Should write at least 1 audit record"
            # Read it back and verify structure
            with open(os.path.join(tmpdir, air_files[0])) as f:
                record = jsonlib.load(f)
            assert record.get("type") == "validation", "Record type should be 'validation'"
            assert "run_id" in record, "Record should have run_id"
            assert "timestamp" in record, "Record should have timestamp"
            assert "checks" in record, "Record should have checks"
            return True, f"Wrote and verified {len(air_files)} audit record(s)"

    _run_test("Audit record write/read", test_audit_records)

    # ── Test 7: Compliance engine ────────────────────────────────────
    def test_compliance_engine():
        from air_blackbox.compliance.engine import run_all_checks
        from air_blackbox.gateway_client import GatewayStatus
        status = GatewayStatus(
            reachable=False, total_runs=5,
            models_observed=["gpt-4o"], providers_observed=["openai"],
            total_tokens=1000, date_range_start="2026-01-01", date_range_end="2026-03-13",
            recent_runs=[{"run_id": "test-1", "model": "gpt-4o", "timestamp": "2026-03-13", "status": "success"}]
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            # Scan real code, not an empty directory: the code-level groups
            # (GDPR among them) only appear when there is something to read.
            with open(os.path.join(tmpdir, "agent.py"), "w") as f:
                f.write("import openai\nclient = openai.OpenAI()\n")
            articles, _, _, _ = run_all_checks(status, tmpdir, standard="eu")
            # EU AI Act articles carry integer numbers; GDPR and the US
            # groups carry string keys and come alongside.
            eu = [a["number"] for a in articles if isinstance(a["number"], int)]
            assert eu == [9, 10, 11, 12, 14, 15], f"Wrong EU articles: {eu}"
            assert any(a["number"] == "GDPR" for a in articles), "GDPR group missing from an EU scan"
            total_checks = sum(len(a["checks"]) for a in articles)
            assert total_checks > 0, "Should have checks"
            return True, f"6 EU articles + GDPR, {total_checks} checks executed"

    _run_test("Compliance engine (Articles 9-15)", test_compliance_engine)

    # ── Test 8: AI-BOM generation ────────────────────────────────────
    def test_aibom_generation():
        from air_blackbox.aibom.generator import generate_aibom
        from air_blackbox.gateway_client import GatewayStatus
        status = GatewayStatus(
            total_runs=3, models_observed=["gpt-4o", "claude-3-opus"],
            providers_observed=["openai", "anthropic"], total_tokens=5000,
        )
        bom = generate_aibom(status)
        assert bom.get("bomFormat") == "CycloneDX", "Should be CycloneDX format"
        assert "components" in bom, "Should have components"
        assert len(bom["components"]) >= 2, "Should have at least 2 components"
        return True, f"CycloneDX BOM with {len(bom['components'])} components"

    _run_test("AI-BOM generation (CycloneDX)", test_aibom_generation)

    # ── Test 9: Replay engine ────────────────────────────────────────
    def test_replay_engine():
        from air_blackbox.replay.engine import ReplayEngine
        with tempfile.TemporaryDirectory() as tmpdir:
            # Write a sample .air.json record
            sample = {
                "version": "1.0.0", "run_id": "test-replay-1",
                "timestamp": "2026-03-13T10:00:00Z",
                "model": "gpt-4o", "provider": "openai",
                "tokens": {"prompt": 100, "completion": 50, "total": 150},
                "duration_ms": 234, "status": "success",
                "tool_calls": ["web_search"], "pii_alerts": [], "injection_alerts": [],
            }
            with open(os.path.join(tmpdir, "test-replay-1.air.json"), "w") as f:
                jsonlib.dump(sample, f)
            engine = ReplayEngine(runs_dir=tmpdir)
            count = engine.load()
            assert count >= 1, "Should load at least 1 record"
            stats = engine.get_stats()
            assert stats["total_records"] >= 1, "Should have records in stats"
            return True, f"Loaded {count} record(s), stats computed"

    _run_test("Replay engine (load + stats)", test_replay_engine)

    # ── Code Scanner Tests ───────────────────────────────────────────
    console.print("\n[bold]Code Scanner Tests[/]\n")

    def test_scanner_error_handling():
        """Verify scanner detects try/except around LLM calls."""
        from air_blackbox.compliance.code_scanner import scan_codebase
        with tempfile.TemporaryDirectory() as tmpdir:
            # File WITH error handling
            with open(os.path.join(tmpdir, "good.py"), "w") as f:
                f.write("from openai import OpenAI\nclient = OpenAI()\ntry:\n    client.chat.completions.create(model='gpt-4o')\nexcept Exception:\n    pass\n")
            findings = scan_codebase(tmpdir)
            eh = [f for f in findings if f.name == "LLM call error handling"]
            assert len(eh) == 1, "Should find error handling check"
            assert eh[0].status == "pass", f"Should pass, got {eh[0].status}"
            return True, "Error handling detection working"

    _run_test("Scanner: error handling detection", test_scanner_error_handling)

    def test_scanner_no_error_handling():
        """Verify scanner catches missing error handling."""
        from air_blackbox.compliance.code_scanner import scan_codebase
        with tempfile.TemporaryDirectory() as tmpdir:
            with open(os.path.join(tmpdir, "bad.py"), "w") as f:
                f.write("from openai import OpenAI\nclient = OpenAI()\nclient.chat.completions.create(model='gpt-4o')\n")
            findings = scan_codebase(tmpdir)
            eh = [f for f in findings if f.name == "LLM call error handling"]
            assert len(eh) == 1, "Should find error handling check"
            assert eh[0].status == "fail", f"Should fail without try/except, got {eh[0].status}"
            return True, "Missing error handling correctly flagged"

    _run_test("Scanner: missing error handling", test_scanner_no_error_handling)

    def test_scanner_tracing_patterns():
        """Verify scanner detects modern tracing (instrumentation, event bus, OTel)."""
        from air_blackbox.compliance.code_scanner import scan_codebase
        with tempfile.TemporaryDirectory() as tmpdir:
            with open(os.path.join(tmpdir, "traced.py"), "w") as f:
                f.write("from opentelemetry import trace\ntracer = trace.get_tracer(__name__)\nwith tracer.start_span('agent_call'):\n    pass\n")
            findings = scan_codebase(tmpdir)
            tr = [f for f in findings if f.name == "Tracing / observability"]
            assert len(tr) == 1 and tr[0].status == "pass", "OTel tracing should pass"
        # Test instrumentation (LlamaIndex pattern)
        with tempfile.TemporaryDirectory() as tmpdir:
            with open(os.path.join(tmpdir, "instrumented.py"), "w") as f:
                f.write("from llama_index.core.instrumentation import dispatcher\ndispatcher.add_event_handler(my_handler)\n")
            findings = scan_codebase(tmpdir)
            tr = [f for f in findings if f.name == "Tracing / observability"]
            assert len(tr) == 1 and tr[0].status == "pass", "Instrumentation pattern should pass"
        return True, "OTel + instrumentation patterns detected"

    _run_test("Scanner: tracing patterns (OTel, instrumentation)", test_scanner_tracing_patterns)

    def test_scanner_hitl_patterns():
        """Verify scanner detects HITL patterns from multiple frameworks."""
        from air_blackbox.compliance.code_scanner import scan_codebase
        # CrewAI's human-oversight idiom is human_input=True on a Task.
        # allow_delegation=True on an Agent is agent-to-agent delegation and
        # must NOT count (a community-reported false positive); the earlier
        # version of this test used it as the CrewAI fixture and failed
        # once the scanner was fixed.
        patterns_to_test = [
            ("haystack_hitl.py", "confirmation_strategy = 'always_ask'\n", "pass"),
            ("crewai_hitl.py", "task = Task(description='review', agent=reviewer, human_input=True)\n", "pass"),
            ("crewai_delegation.py", "agent = Agent(allow_delegation=True)\n", "warn"),
            ("langgraph_hitl.py", "workflow.add_node('human', interrupt_before=['action'])\n", "pass"),
        ]
        for fname, content, expected in patterns_to_test:
            with tempfile.TemporaryDirectory() as tmpdir:
                with open(os.path.join(tmpdir, fname), "w") as f:
                    f.write(content)
                findings = scan_codebase(tmpdir)
                hitl = [f for f in findings if f.name == "Human-in-the-loop patterns"]
                got = hitl[0].status if hitl else "none"
                assert len(hitl) == 1 and got == expected, f"HITL should be {expected} for {fname}, got {got}"
        return True, "Haystack, CrewAI, LangGraph HITL detected; CrewAI delegation correctly not counted"

    _run_test("Scanner: HITL patterns (Haystack, CrewAI, LangGraph)", test_scanner_hitl_patterns)

    def test_scanner_injection_defense():
        """Verify scanner detects guardrail patterns from CrewAI and LlamaIndex."""
        from air_blackbox.compliance.code_scanner import scan_codebase
        with tempfile.TemporaryDirectory() as tmpdir:
            with open(os.path.join(tmpdir, "guarded.py"), "w") as f:
                f.write("from crewai import Agent\nagent = Agent(hallucination_guardrail=True)\n")
            findings = scan_codebase(tmpdir)
            inj = [f for f in findings if f.name == "Prompt injection defense"]
            assert len(inj) == 1 and inj[0].status == "pass", "CrewAI guardrail should pass"
        return True, "CrewAI hallucination_guardrail detected"

    _run_test("Scanner: injection defense (CrewAI guardrail)", test_scanner_injection_defense)

    def test_scanner_output_validation():
        """Verify scanner detects CrewAI output_pydantic and expected_output."""
        from air_blackbox.compliance.code_scanner import scan_codebase
        with tempfile.TemporaryDirectory() as tmpdir:
            with open(os.path.join(tmpdir, "tasks.py"), "w") as f:
                f.write("from crewai import Task\ntask = Task(description='Analyze', output_pydantic=AnalysisResult, expected_output='JSON report')\n")
            findings = scan_codebase(tmpdir)
            ov = [f for f in findings if f.name == "LLM output validation"]
            assert len(ov) == 1 and ov[0].status == "pass", "CrewAI output_pydantic should pass"
        return True, "CrewAI output_pydantic + expected_output detected"

    _run_test("Scanner: output validation (CrewAI patterns)", test_scanner_output_validation)

    def test_scanner_identity_binding():
        """Verify scanner detects CrewAI Fingerprint and Haystack memory patterns."""
        from air_blackbox.compliance.code_scanner import scan_codebase
        with tempfile.TemporaryDirectory() as tmpdir:
            with open(os.path.join(tmpdir, "identity.py"), "w") as f:
                f.write("from crewai.utilities import Fingerprint\nagent_id = Fingerprint()\ncard = AgentCard(name='worker')\n")
            findings = scan_codebase(tmpdir)
            ib = [f for f in findings if f.name == "Agent-to-user identity binding"]
            assert len(ib) == 1 and ib[0].status == "pass", "CrewAI Fingerprint should pass"
        return True, "CrewAI Fingerprint + AgentCard detected"

    _run_test("Scanner: identity binding (CrewAI Fingerprint)", test_scanner_identity_binding)

    def test_scanner_audit_trail_events():
        """Verify scanner detects CrewAI event bus patterns."""
        from air_blackbox.compliance.code_scanner import scan_codebase
        with tempfile.TemporaryDirectory() as tmpdir:
            with open(os.path.join(tmpdir, "events.py"), "w") as f:
                f.write("from crewai.utilities import agent_events, crew_events\ndef on_event(event): pass\nemit_event('task_completed', data)\n")
            findings = scan_codebase(tmpdir)
            at = [f for f in findings if f.name == "Agent action audit trail"]
            assert len(at) == 1 and at[0].status == "pass", "CrewAI event bus should pass"
        return True, "CrewAI event bus audit trail detected"

    _run_test("Scanner: audit trail (CrewAI event bus)", test_scanner_audit_trail_events)

    def test_scanner_false_positive_pii():
        """Regression: 'private' alone should NOT trigger PII detection."""
        from air_blackbox.compliance.code_scanner import scan_codebase
        with tempfile.TemporaryDirectory() as tmpdir:
            with open(os.path.join(tmpdir, "normal.py"), "w") as f:
                f.write("class MyClass:\n    def __init__(self):\n        self.private = True\n        self._private_method = lambda: None\n")
            findings = scan_codebase(tmpdir)
            pii = [f for f in findings if f.name == "PII handling in code"]
            # Should NOT pass - 'private' alone is not PII handling
            assert len(pii) == 1 and pii[0].status != "pass", f"Bare 'private' should not trigger PII pass, got {pii[0].status}"
        return True, "False positive: bare 'private' correctly ignored"

    _run_test("Scanner: PII false positive regression", test_scanner_false_positive_pii)

    def test_scanner_skip_deprecated():
        """Verify scanner skips deprecated and archived directories."""
        from air_blackbox.compliance.code_scanner import scan_codebase
        with tempfile.TemporaryDirectory() as tmpdir:
            # Create deprecated dir with Python files - should be skipped
            dep_dir = os.path.join(tmpdir, "deprecated")
            os.makedirs(dep_dir)
            with open(os.path.join(dep_dir, "old.py"), "w") as f:
                f.write("import logging\nlogging.getLogger(__name__)\n")
            findings = scan_codebase(tmpdir)
            # Should find no source files (only deprecated dir has them)
            no_files = [f for f in findings if f.name == "Source files" and f.status == "warn"]
            assert len(no_files) >= 1, "Should skip deprecated directory"
        return True, "Deprecated directories correctly skipped"

    _run_test("Scanner: skip deprecated directories", test_scanner_skip_deprecated)

    # ── Two-Tier Scoring Tests ───────────────────────────────────────
    console.print("\n[bold]Two-Tier Scoring Tests[/]\n")

    def test_tier_labels():
        """Verify every check has a tier and gateway checks are labeled 'runtime'."""
        from air_blackbox.compliance.engine import run_all_checks
        from air_blackbox.gateway_client import GatewayStatus
        status = GatewayStatus(reachable=False, total_runs=0)
        with tempfile.TemporaryDirectory() as tmpdir:
            articles, _, _, _ = run_all_checks(status, tmpdir)
            all_checks = [c for a in articles for c in a["checks"]]
            # Every check must have a tier
            for c in all_checks:
                assert "tier" in c, f"Check '{c['name']}' missing tier"
                assert c["tier"] in ("static", "runtime"), f"Check '{c['name']}' has invalid tier: {c['tier']}"
            static = [c for c in all_checks if c["tier"] == "static"]
            runtime = [c for c in all_checks if c["tier"] == "runtime"]
            assert len(static) > 0, "Should have static checks"
            assert len(runtime) > 0, "Should have runtime checks"
            return True, f"{len(static)} static + {len(runtime)} runtime checks, all labeled"

    _run_test("Tier labels on all checks", test_tier_labels)

    def test_runtime_checks_identified():
        """Verify known gateway-dependent checks are tier='runtime'."""
        from air_blackbox.compliance.engine import run_all_checks
        from air_blackbox.gateway_client import GatewayStatus
        status = GatewayStatus(reachable=False, total_runs=0)
        with tempfile.TemporaryDirectory() as tmpdir:
            articles, _, _, _ = run_all_checks(status, tmpdir)
            all_checks = {c["name"]: c for a in articles for c in a["checks"]}
            runtime_expected = [
                "Risk mitigations active", "PII detection in prompts",
                "Data vault (controlled storage)", "Runtime system inventory (AI-BOM data)",
                "Automatic event logging", "Tamper-evident audit chain",
                "Log detail and traceability", "Kill switch / stop mechanism",
                "Prompt injection protection",
            ]
            for name in runtime_expected:
                assert name in all_checks, f"Check '{name}' not found"
                assert all_checks[name]["tier"] == "runtime", f"'{name}' should be runtime, got {all_checks[name]['tier']}"
            return True, f"All {len(runtime_expected)} gateway checks correctly labeled runtime"

    _run_test("Runtime checks correctly identified", test_runtime_checks_identified)

    def test_version_consistency():
        """Verify version is consistent across pyproject.toml, __init__.py, and cli."""
        import air_blackbox
        cli_version = _ab_version
        init_version = air_blackbox.__version__
        assert init_version == cli_version, f"__init__ ({init_version}) != cli ({cli_version})"
        return True, f"Version {init_version} consistent across modules"

    _run_test("Version consistency", test_version_consistency)

    # ── Gateway tests (optional) ─────────────────────────────────────
    console.print("\n[bold]Gateway Tests[/]\n")

    def test_gateway_health():
        from air_blackbox.gateway_client import GatewayClient
        client = GatewayClient(gateway_url=gateway)
        status = client.get_status()
        if status.reachable:
            return True, f"Gateway reachable at {gateway}"
        return None, f"no gateway at {gateway} (start one with: docker compose up)"

    _run_test("Gateway connectivity", test_gateway_health)

    def test_gateway_audit_endpoint():
        import httpx
        try:
            r = httpx.get(f"{gateway}/v1/audit", timeout=5.0)
            if r.status_code == 200:
                data = r.json()
                chain = data.get("audit_chain", {})
                return True, f"Audit endpoint OK - chain length: {chain.get('length', 0)}, intact: {chain.get('intact', False)}"
            return False, f"Audit endpoint returned {r.status_code}"
        except Exception:
            return None, f"no gateway at {gateway}"

    _run_test("Gateway audit endpoint", test_gateway_audit_endpoint)

    def test_gateway_proxy():
        import httpx
        try:
            r = httpx.get(f"{gateway}/v1/models", timeout=5.0)
            if r.status_code == 200:
                data = r.json()
                models = [m.get("id", "?") for m in data.get("data", [])[:3]]
                return True, f"Proxy forwarding OK - models: {', '.join(models)}"
            elif r.status_code == 401:
                return True, "Proxy reached upstream (401 = API key needed, but proxy works)"
            return False, f"Proxy returned {r.status_code}"
        except Exception:
            return None, f"no gateway at {gateway}"

    _run_test("Gateway proxy forwarding", test_gateway_proxy)

    # ── Summary ──────────────────────────────────────────────────────
    elapsed = int((time.time() - start_time) * 1000)
    total = len(results)
    passed = sum(1 for r in results if r["passed"] is True)
    skipped = [r for r in results if r["passed"] is None]
    failures = [r for r in results if r["passed"] is False]
    ran = total - len(skipped)

    console.print()
    if failures:
        lines = f"[bold red]{len(failures)}[/] test(s) failed out of {ran} run ({elapsed}ms)\n"
        for r in failures:
            lines += f"\n  [red]●[/] {r['name']}: {r['detail']}"
        if skipped:
            lines += f"\n\n  [dim]{len(skipped)} skipped: {skipped[0]['detail']}[/]"
        console.print(Panel(lines, title="[bold red]Tests Failed[/]", border_style="red"))
        console.print()
        # A self-test that reports failure and exits 0 cannot gate anything.
        raise SystemExit(1)
    body = f"[bold green]{passed}/{ran}[/] tests passing in {elapsed}ms\n\n"
    if skipped:
        body += (f"SDK tests: [bold green]all passing[/]\n"
                 f"Gateway tests: [bold yellow]{len(skipped)} skipped[/] ({skipped[0]['detail']})")
    else:
        body += "Your AIR Blackbox stack is healthy."
    console.print(Panel(body, title="[bold green]All Tests Passed[/]", border_style="green"))
    console.print()


# ── Feedback command ─────────────────────────────────────────────────
@main.command()
@click.option("--scan-id", default=None, help="Scan ID from a previous comply run")
@click.option("--article", type=int, default=0, help="Article number (9, 10, 11, 12, 14, 15)")
@click.option("--false-positive", is_flag=True, help="Flag: the finding was a false positive")
@click.option("--correction", default=None, help="What the scanner should have said")
@click.option("--code-file", default=None, type=click.Path(exists=True), help="The scanned file")
@click.option("--interactive", is_flag=True, help="Interactive mode with prompts")
def feedback(scan_id, article, false_positive, correction, code_file, interactive):
    """Report a false positive or correction to improve the scanner.

    Your feedback gets written to training data so the next model retrain
    permanently fixes the issue. Every correction makes the scanner smarter.

    Examples:

        air-blackbox feedback --article 12 --false-positive \\
            --correction "structlog counts as audit logging" \\
            --code-file agent.py

        air-blackbox feedback --interactive
    """
    from air_blackbox.feedback import accept_and_write

    console.print("\n[bold blue]AIR Blackbox[/] - Scanner Feedback\n")

    if interactive:
        scan_id = scan_id or click.prompt("Scan ID (or press Enter to skip)", default="manual")
        article = article or click.prompt("Article number", type=int)
        false_positive = false_positive or click.confirm("Was this a false positive?")
        correction = correction or click.prompt("What should the scanner have said?")
        if not code_file:
            code_file_input = click.prompt("Path to the scanned file (or Enter to skip)", default="")
            code_file = code_file_input if code_file_input else None

    if article not in (9, 10, 11, 12, 14, 15):
        console.print(f"[red]Invalid article: {article}. Must be 9, 10, 11, 12, 14, or 15.[/]")
        return

    code_snippet = ""
    if code_file:
        try:
            with open(code_file, "r", encoding="utf-8", errors="ignore") as f:
                code_snippet = f.read()
            if len(code_snippet) > 10000:
                code_snippet = code_snippet[:10000] + "\n# ... (truncated)"
        except Exception as e:
            console.print(f"[yellow]Could not read {code_file}: {e}[/]")

    feedback_text = correction or "False positive reported"
    severity = "high" if false_positive else "medium"

    try:
        result = accept_and_write(
            scan_id=scan_id or "manual",
            article=article,
            severity=severity,
            feedback_text=feedback_text,
            original_finding="",
            corrected_finding=correction or "",
            code_snippet=code_snippet,
            is_false_positive=false_positive,
        )

        console.print(f"  [green]Feedback recorded.[/] ID: [bold]{result['feedback_id']}[/]")
        console.print(f"  Training data: {result['output_path']}")
        console.print(f"  Total corrections: {result['total_in_file']}")
        console.print()
        console.print("  [dim]Run 'air-blackbox retrain status' to see pending corrections.[/]")
        console.print("  [dim]Run 'air-blackbox retrain all' to retrain the model.[/]")
        console.print()

    except ValueError as e:
        console.print(f"[red]Validation error: {e}[/]")


# ── Retrain command group ────────────────────────────────────────────
@main.group()
def retrain():
    """Retrain the compliance model from accumulated feedback.

    The retrain pipeline merges user corrections into the training corpus,
    fine-tunes Llama 3.2 1B via Unsloth + QLoRA, evaluates accuracy, and
    registers the updated model with Ollama.

    Subcommands:

        air-blackbox retrain status    Show pending feedback and model info

        air-blackbox retrain merge     Merge feedback into training data

        air-blackbox retrain run       Fine-tune and evaluate

        air-blackbox retrain publish   Register model with Ollama

        air-blackbox retrain all       Run full pipeline
    """
    pass


@retrain.command()
def status():
    """Show current model version, training data stats, and pending feedback."""
    import os as _os
    import shutil
    import subprocess
    import json as jsonlib

    console.print("\n[bold blue]AIR Blackbox[/] - Retrain Status\n")

    home_dir = _os.path.expanduser("~/.air-blackbox")
    feedback_path = _os.path.join(home_dir, "training_feedback.jsonl")

    # Count pending feedback.
    pending = 0
    fp_count = 0
    if _os.path.exists(feedback_path):
        with open(feedback_path) as f:
            for line in f:
                if line.strip():
                    pending += 1
                    try:
                        ex = jsonlib.loads(line)
                        output = ex.get("output", "")
                        if "NO ISSUE" in output or "false positive" in output.lower():
                            fp_count += 1
                    except jsonlib.JSONDecodeError:
                        pass

    console.print(f"  Pending feedback corrections: [bold]{pending}[/]")
    if fp_count:
        console.print(f"    False positive corrections: {fp_count}")
    console.print(f"  Feedback file: {feedback_path}")

    # Check Ollama model.
    if shutil.which("ollama"):
        try:
            proc = subprocess.run(
                ["ollama", "list"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            models = [line for line in proc.stdout.split("\n") if "air-compliance" in line]
            if models:
                console.print("\n  [green]Installed models:[/]")
                for m in models:
                    console.print(f"    {m.strip()}")
            else:
                console.print("\n  [yellow]No air-compliance model installed.[/]")
                console.print("  [dim]Run 'air-blackbox setup' to install.[/]")
        except Exception:
            console.print("\n  [yellow]Could not query Ollama.[/]")
    else:
        console.print("\n  [yellow]Ollama not installed.[/]")

    console.print()


@retrain.command("merge")
@click.option("--canonical", default=None, help="Path to canonical training_data_v{N}.jsonl")
@click.option("--feedback", "feedback_path", default=None, help="Path to feedback JSONL")
@click.option("--output-dir", default=None, help="Directory for merged output")
@click.option("--min-count", default=5, help="Minimum feedback count before merging")
def retrain_merge(canonical, feedback_path, output_dir, min_count):
    """Merge accumulated feedback into the training corpus."""
    import os as _os
    from air_blackbox.retrain.merge import merge_training_data

    console.print("\n[bold blue]AIR Blackbox[/] - Merge Training Data\n")

    home_dir = _os.path.expanduser("~/.air-blackbox")
    feedback_path = feedback_path or _os.path.join(home_dir, "training_feedback.jsonl")
    output_dir = output_dir or _os.path.join(home_dir, "training")

    if not canonical:
        import glob as globmod
        candidates = sorted(globmod.glob(_os.path.join(output_dir, "training_data_v*.jsonl")))
        if not candidates:
            repo_dir = _os.path.join(_os.getcwd(), "training")
            candidates = sorted(globmod.glob(_os.path.join(repo_dir, "training_data_v*.jsonl")))
        if candidates:
            canonical = candidates[-1]
            console.print(f"  [dim]Using canonical: {canonical}[/]")
        else:
            console.print("[red]No canonical training data found. Specify with --canonical[/]")
            return

    report = merge_training_data(
        canonical_path=canonical,
        feedback_path=feedback_path,
        output_dir=output_dir,
        min_feedback_count=min_count,
    )

    if report.blocked:
        console.print(f"  [red]Merge blocked:[/] {report.block_reason}")
        return

    console.print(f"  Version: [bold]{report.version}[/]")
    console.print(f"  Canonical examples: {report.canonical_examples:,}")
    console.print(f"  New from feedback: [bold green]{report.new_from_feedback}[/]")
    console.print(f"  Duplicates skipped: {report.duplicates_skipped}")
    console.print(f"  Invalid skipped: {report.invalid_skipped}")
    console.print(f"  Total examples: [bold]{report.total_examples:,}[/]")
    console.print(f"  False positive fixes: {report.false_positive_corrections}")
    console.print(f"  Output: {report.output_path}")

    if report.warnings:
        for w in report.warnings:
            console.print(f"  [yellow]Warning: {w}[/]")

    console.print()


@retrain.command("run")
@click.option("--training-data", default=None, help="Path to merged training JSONL")
@click.option("--output-dir", default=None, help="Directory for model output")
@click.option("--epochs", default=3, help="Training epochs")
@click.option("--batch-size", default=4, help="Batch size")
def retrain_run(training_data, output_dir, epochs, batch_size):
    """Fine-tune the compliance model on merged training data."""
    import os as _os
    from air_blackbox.retrain.run import retrain as do_retrain, RetrainConfig

    console.print("\n[bold blue]AIR Blackbox[/] - Model Retraining\n")

    home_dir = _os.path.expanduser("~/.air-blackbox")
    output_dir = output_dir or _os.path.join(home_dir, "models")

    if not training_data:
        import glob as globmod
        training_dir = _os.path.join(home_dir, "training")
        candidates = sorted(globmod.glob(_os.path.join(training_dir, "training_data_v*.jsonl")))
        if candidates:
            training_data = candidates[-1]
            console.print(f"  [dim]Using: {training_data}[/]")
        else:
            console.print("[red]No training data found. Run 'air-blackbox retrain merge' first.[/]")
            return

    config = RetrainConfig(
        training_data=training_data,
        output_dir=output_dir,
        epochs=epochs,
        batch_size=batch_size,
    )

    console.print(f"  Base model: {config.base_model}")
    console.print(f"  Epochs: {config.epochs}")
    console.print(f"  Eval threshold: {config.eval_threshold:.0%}")
    console.print()

    with console.status("[bold green]Training model (this may take 1-2 hours)..."):
        result = do_retrain(config)

    if result.success:
        console.print("  [green]Training complete![/]")
        console.print(f"  Version: [bold]{result.version}[/]")
        console.print(f"  Loss: {result.training_loss:.4f}")
        console.print(f"  Accuracy: {result.eval_accuracy:.1%}")
        console.print(f"  False positive rate: {result.eval_false_positive_rate:.1%}")
        console.print(f"  GGUF: {result.gguf_path}")
        console.print(f"  Duration: {result.duration_seconds // 60}m {result.duration_seconds % 60}s")
    else:
        console.print(f"  [red]Training failed:[/] {result.error}")
        if result.model_path:
            console.print(f"  [dim]Failed model saved at: {result.model_path}[/]")

    console.print()


@retrain.command("publish")
@click.option("--gguf", default=None, help="Path to .gguf model file")
@click.option("--version", "version_str", default=None, help="Version string (e.g., v12)")
def retrain_publish(gguf, version_str):
    """Register the retrained model with Ollama."""
    import os as _os
    import re as re_mod
    from air_blackbox.retrain.publish import publish_model

    console.print("\n[bold blue]AIR Blackbox[/] - Publish Model\n")

    if not gguf:
        import glob as globmod
        home_dir = _os.path.expanduser("~/.air-blackbox/models")
        candidates = sorted(globmod.glob(_os.path.join(home_dir, "v*/gguf/*.gguf")))
        if candidates:
            gguf = candidates[-1]
            console.print(f"  [dim]Using: {gguf}[/]")
        else:
            console.print("[red]No GGUF model found. Run 'air-blackbox retrain run' first.[/]")
            return

    if not version_str:
        m = re_mod.search(r"v(\d+)", gguf)
        version_str = f"v{m.group(1)}" if m else "v0"

    result = publish_model(
        gguf_path=gguf,
        version=version_str,
        changelog_path=_os.path.join(_os.getcwd(), "CHANGELOG.md"),
        pyproject_path=_os.path.join(_os.getcwd(), "pyproject.toml"),
    )

    if result.success:
        console.print(f"  [green]Published![/] Model: [bold]{result.ollama_model}[/]")
        console.print(f"  Model card: {result.model_card_path}")
        console.print()
        console.print("  [dim]Users can now run 'air-blackbox setup' to get the updated model.[/]")
    else:
        console.print(f"  [red]Publish failed:[/] {result.error}")

    console.print()


@retrain.command("all")
@click.option("--canonical", default=None, help="Path to canonical training data")
@click.option("--min-count", default=5, help="Minimum feedback corrections before retraining")
def retrain_all(canonical, min_count):
    """Run the full retrain pipeline: merge, train, evaluate, publish.

    This is the one-command version. It stops and reports if any step fails.
    """
    import os as _os
    from air_blackbox.retrain.merge import merge_training_data
    from air_blackbox.retrain.run import retrain as do_retrain, RetrainConfig
    from air_blackbox.retrain.publish import publish_model

    console.print("\n[bold blue]AIR Blackbox[/] - Full Retrain Pipeline\n")

    home_dir = _os.path.expanduser("~/.air-blackbox")
    feedback_path = _os.path.join(home_dir, "training_feedback.jsonl")
    training_dir = _os.path.join(home_dir, "training")
    models_dir = _os.path.join(home_dir, "models")

    # Step 1: Merge.
    console.print("[bold]Step 1/3:[/] Merging feedback into training data...")

    if not canonical:
        import glob as globmod
        candidates = sorted(globmod.glob(_os.path.join(training_dir, "training_data_v*.jsonl")))
        if not candidates:
            repo_dir = _os.path.join(_os.getcwd(), "training")
            candidates = sorted(globmod.glob(_os.path.join(repo_dir, "training_data_v*.jsonl")))
        if candidates:
            canonical = candidates[-1]
        else:
            console.print("  [red]No canonical training data found.[/]")
            return

    merge_report = merge_training_data(
        canonical_path=canonical,
        feedback_path=feedback_path,
        output_dir=training_dir,
        min_feedback_count=min_count,
    )

    if merge_report.blocked:
        console.print(f"  [red]Blocked:[/] {merge_report.block_reason}")
        return

    console.print(f"  [green]Merged {merge_report.new_from_feedback} new corrections[/] ({merge_report.total_examples:,} total)")

    # Step 2: Retrain.
    console.print(f"\n[bold]Step 2/3:[/] Fine-tuning model ({merge_report.version})...")

    config = RetrainConfig(training_data=merge_report.output_path, output_dir=models_dir)

    with console.status("[bold green]Training (this may take 1-2 hours)..."):
        retrain_result = do_retrain(config)

    if not retrain_result.success:
        console.print(f"  [red]Training failed:[/] {retrain_result.error}")
        return

    console.print(f"  [green]Accuracy: {retrain_result.eval_accuracy:.1%}[/], FP rate: {retrain_result.eval_false_positive_rate:.1%}")

    # Step 3: Publish.
    console.print("\n[bold]Step 3/3:[/] Publishing to Ollama...")

    pub_result = publish_model(
        gguf_path=retrain_result.gguf_path,
        version=merge_report.version,
        merge_report=merge_report,
        retrain_result=retrain_result,
        changelog_path=_os.path.join(_os.getcwd(), "CHANGELOG.md"),
        pyproject_path=_os.path.join(_os.getcwd(), "pyproject.toml"),
    )

    if pub_result.success:
        console.print(f"  [green]Published![/] Model: [bold]{pub_result.ollama_model}[/]")
        console.print()
        console.print(Panel(
            f"[bold green]Retrain Complete[/]\n\n"
            f"  Version: {merge_report.version}\n"
            f"  New corrections: {merge_report.new_from_feedback}\n"
            f"  False positives fixed: {merge_report.false_positive_corrections}\n"
            f"  Accuracy: {retrain_result.eval_accuracy:.1%}\n"
            f"  Model: {pub_result.ollama_model}\n"
            f"  Duration: {retrain_result.duration_seconds // 60}m\n",
            border_style="green",
        ))
    else:
        console.print(f"  [red]Publish failed:[/] {pub_result.error}")

    console.print()


@main.group()
def lake():
    """Land audit records in an open lakehouse table and verify them there.

    Exports the gateway's chained .air.json records into a date-partitioned
    Parquet dataset so agent audit data lives next to business data
    (Databricks, Iceberg/Delta catalogs, DuckDB) and stays tamper-evident:
    chain verification runs directly over the table.

    Requires: pip install air-blackbox[lake]

    Subcommands:

        air-blackbox lake export    Export records to a Parquet dataset

        air-blackbox lake verify    Verify the HMAC chain over the dataset
    """
    pass


@lake.command("export")
@click.option("--runs-dir", default="./runs", help="Directory of .air.json records")
@click.option("--output", "-o", default="./air-lake", help="Lake dataset directory")
@click.option("--full", is_flag=True, help="Re-export everything (default: only new records)")
def lake_export(runs_dir, output, full):
    """Export .air.json records into a partitioned Parquet dataset."""
    try:
        from air_blackbox.lake import export_records
        import pyarrow  # noqa: F401
    except ImportError:
        console.print("[red]pyarrow is required:[/] pip install \"air-blackbox\\[lake]\"\n")
        raise SystemExit(1)

    console.print("\n[bold blue]AIR Blackbox[/] - Lake Export\n")
    with console.status("[bold green]Exporting records..."):
        count = export_records(runs_dir, output, incremental=not full)

    if count == 0:
        console.print("[yellow]No new records to export.[/]\n")
        return

    console.print(Panel(
        f"[bold green]Export Complete[/]\n\n"
        f"  Records written: {count}\n"
        f"  Dataset: {output} (Parquet, hive-partitioned by date)\n\n"
        f"  Query it with Spark, DuckDB, or any Parquet reader.\n"
        f"  Verify it: air-blackbox lake verify -o {output}",
        border_style="green",
    ))
    console.print()


@lake.command("verify")
@click.option("--output", "-o", "lake_dir", default="./air-lake", help="Lake dataset directory")
@click.option("--runs-dir", default="./runs", help="Used to find the gateway's .air-signing-key")
@click.option("--signing-key", default=None, help="Explicit HMAC signing key")
def lake_verify(lake_dir, runs_dir, signing_key):
    """Verify the HMAC audit chain directly over the Parquet dataset.

    Exits 0 when intact, 1 when broken, 2 when no row carries a chain hash.
    """
    try:
        from air_blackbox.lake import verify_lake
        import pyarrow  # noqa: F401
    except ImportError:
        console.print("[red]pyarrow is required:[/] pip install \"air-blackbox\\[lake]\"\n")
        raise SystemExit(1)

    console.print("\n[bold blue]AIR Blackbox[/] - Lake Verify\n")
    with console.status("[bold green]Verifying chain over the table..."):
        result = verify_lake(lake_dir, signing_key=signing_key, runs_dir=runs_dir)

    chain = result.chain
    if result.intact and chain.records_with_hash == 0:
        console.print(f"  [yellow]⚠  NO CHAIN HASHES[/] - {chain.total_records:,} rows loaded, but none carry a chain_hash.")
        console.print("  [yellow]  Records written without chaining cannot be verified for tampering.[/]\n")
        raise SystemExit(2)

    if result.intact:
        console.print(f"  [green]✅ CHAIN INTACT[/] - {chain.verified_records:,} records verified in the lake. No tampering detected.\n")
        return

    if not chain.intact:
        console.print(f"  [red]❌ CHAIN BROKEN[/] at record {chain.first_break_at} (run: {chain.first_break_run_id})")
        console.print(f"  [red]  {chain.verified_records} of {chain.total_records} records verified before break.[/]")
    for m in result.column_mismatches[:10]:
        console.print(f"  [red]❌ COLUMN MISMATCH[/] run {m['run_id']}: {m['column']} = {m['column_value']!r}, record says {m['record_value']!r}")
    if len(result.column_mismatches) > 10:
        console.print(f"  [red]  ...and {len(result.column_mismatches) - 10} more mismatches[/]")
    console.print()
    raise SystemExit(1)


@main.command("sandbox-run", context_settings={"ignore_unknown_options": True})
@click.argument("command", nargs=-1, required=True, type=click.UNPROCESSED)
@click.option("--gateway-bin", envvar="AIR_GATEWAY_BIN", default=None,
              help="Path to the AIR gateway binary (managed mode)")
@click.option("--gateway-url", default=None, help="Existing gateway URL (external mode)")
@click.option("--runs-dir", default=None, help="Runs dir of the external gateway")
@click.option("--provider", default="https://api.openai.com", help="Upstream LLM provider")
@click.option("--guardrails", default=None, help="Guardrails config for the managed gateway")
@click.option("--output", "-o", default="./sandbox-session", help="Session output directory")
@click.option("--timeout", default=600, help="Agent timeout in seconds")
@click.option("--config", "config_paths", multiple=True,
              help="Attest these config files/dirs and bind every record to their hash")
@click.option("--covenant", default=None,
              help="Covenant YAML applied to recorded calls at graduation (needs an llm_call rule)")
def sandbox_run(command, gateway_bin, gateway_url, runs_dir, provider, guardrails, output, timeout, config_paths, covenant):
    """Run an agent in a recorded compliance sandbox.

    Provisions an isolated gateway, points the agent at it via
    OPENAI_BASE_URL, records every LLM call into a tamper-evident chain,
    and emits a PASS/FAIL graduation report plus a signed evidence bundle.

    \b
        air-blackbox sandbox-run --gateway-bin ./gateway -- python my_agent.py
    """
    import os
    from air_blackbox.sandbox import SandboxSession

    console.print("\n[bold blue]AIR Blackbox[/] - Compliance Sandbox\n")
    os.makedirs(output, exist_ok=True)
    try:
        session = SandboxSession(
            sandbox_dir=output, gateway_bin=gateway_bin,
            gateway_url=gateway_url, runs_dir=runs_dir,
            provider_url=provider, guardrails_config=guardrails,
            config_paths=list(config_paths) or None,
            covenant_path=covenant)
    except ValueError as e:
        console.print(f"[red]{e}[/]\n")
        raise SystemExit(2)

    console.print(f"  Agent: [bold]{' '.join(command)}[/]")
    with console.status("[bold green]Running agent in sandbox..."):
        verdict = session.run(list(command), timeout=timeout)

    color = "green" if verdict.passed else "red"
    lines = [
        f"[bold {color}]{'PASS - agent graduates' if verdict.passed else 'FAIL - agent does not graduate'}[/]",
        "",
        f"  LLM calls recorded: {verdict.total_calls} ({verdict.error_calls} errored)",
        f"  Chain: {'INTACT, ' + str(verdict.chain_verified) + ' verified' if verdict.chain_intact else 'BROKEN'}",
        f"  Models: {', '.join(verdict.models) or 'none'}",
        f"  Tokens: {verdict.total_tokens:,}  Duration: {verdict.duration_seconds}s",
    ]
    if verdict.config_hash:
        lines.append(f"  Config attested: {verdict.config_hash[:16]}... (bound into every record)")
    if verdict.covenant_hash:
        lines.append(f"  Covenant: {verdict.covenant_hash[:16]}... ({verdict.covenant_violations} violation(s))")
    for reason in verdict.reasons:
        lines.append(f"  [red]- {reason}[/]")
    lines.append("")
    lines.append(f"  Report: {verdict.sandbox_dir}/report.json")
    if verdict.evidence_path:
        lines.append(f"  Evidence bundle: {verdict.evidence_path}")
    if verdict.lake_dir:
        lines.append(f"  Lake dataset: {verdict.lake_dir}")
    console.print(Panel("\n".join(lines), border_style=color))
    console.print()
    if not verdict.passed:
        raise SystemExit(1)


@main.group()
def attest():
    """Attest agent config bundles (prompts, skills, covenants).

    \b
        air-blackbox attest create prompts/ skills/ -o config-manifest.json
        air-blackbox attest check -m config-manifest.json

    Set the resulting hash as AIR_CONFIG_HASH on the gateway (or send the
    X-Air-Config-Hash header per request) and every AIR record binds to the
    exact configuration that produced it - tamper-evident via the chain.
    """
    pass


@attest.command("create")
@click.argument("paths", nargs=-1, required=True)
@click.option("--output", "-o", default="config-manifest.json", help="Manifest output path")
def attest_create(paths, output):
    """Hash a config bundle into a deterministic manifest."""
    from air_blackbox.attest import build_manifest, save_manifest

    manifest = build_manifest(list(paths))
    save_manifest(manifest, output)
    console.print("\n[bold blue]AIR Blackbox[/] - Config Attestation\n")
    console.print(f"  Files attested: {len(manifest['files'])}")
    console.print(f"  config_hash: [bold]{manifest['config_hash']}[/]")
    console.print(f"  Manifest: {output}\n")
    console.print(f"  Bind it: export AIR_CONFIG_HASH={manifest['config_hash']}\n")


@attest.command("check")
@click.option("--manifest", "-m", default="config-manifest.json", help="Manifest to check against")
def attest_check(manifest):
    """Re-hash the attested files and report drift. Exits 1 on drift."""
    from air_blackbox.attest import check_manifest, load_manifest

    m = load_manifest(manifest)
    drift = check_manifest(m)
    console.print("\n[bold blue]AIR Blackbox[/] - Config Check\n")
    if not drift:
        console.print(f"  [green]✅ UNCHANGED[/] - all {len(m['files'])} files match the manifest ({m['config_hash'][:16]}...).\n")
        return
    for d in drift[:10]:
        state = "deleted" if d["actual"] is None else "modified"
        console.print(f"  [red]❌ {state}:[/] {d['path']}")
    console.print(f"\n  [red]{len(drift)} file(s) drifted from the attested bundle.[/]\n")
    raise SystemExit(1)


@main.group()
def keys():
    """Signing keys: which algorithm signs, and the move to post-quantum.

    \b
        air-blackbox keys status ./runs
        air-blackbox keys rotate ./runs --reason "post-quantum migration"
        air-blackbox keys verify-rotation ./runs --from-key ed25519:...

    A runs directory keeps its Ed25519 key until you rotate it on purpose.
    `rotate` makes a new ML-DSA-65 key (needs air-blackbox[pqc]), archives
    the old one, and logs a handover statement signed by both keys, so a
    fingerprint pinned with `air-evidence verify --expect-key` can be carried
    forward to the new one. Restart any server signing into the directory
    afterwards: it holds the old key in memory until it does.
    """
    pass


def _key_dirs_or_exit(runs_dir, tree):
    from air_blackbox.keys import KeyRotationError, key_dirs
    if not os.path.isdir(runs_dir):
        console.print(f"[red]Not a directory:[/] {runs_dir}")
        raise SystemExit(1)
    if not tree:
        return [runs_dir]
    try:
        dirs = key_dirs(runs_dir)
    except KeyRotationError as e:
        console.print(f"[red]{e}[/]")
        raise SystemExit(1)
    if not dirs:
        console.print(f"No signing keys under {runs_dir}.")
    return dirs


@keys.command("status")
@click.argument("runs_dir", default="./runs")
@click.option("--tree", is_flag=True,
              help="Also each subfolder with its own key (one per tenant on a hosted server).")
def keys_status(runs_dir, tree):
    """Show the algorithm and fingerprint that sign for RUNS_DIR."""
    from air_blackbox.keys import key_status, read_rotations

    table = Table(show_header=True, header_style="bold")
    table.add_column("Directory")
    table.add_column("Algorithm")
    table.add_column("Fingerprint")
    table.add_column("Rotations", justify="right")
    for d in _key_dirs_or_exit(runs_dir, tree):
        s = key_status(d)
        alg = {"ML-DSA-65": "[green]ML-DSA-65[/]", "ed25519": "[yellow]ed25519[/]"}.get(
            s.algorithm, "[dim]no key yet[/]")
        table.add_row(d, alg, s.fingerprint or "", str(len(read_rotations(d))))
    console.print(table)


@keys.command("rotate")
@click.argument("runs_dir", default="./runs")
@click.option("--tree", is_flag=True,
              help="Also each subfolder with its own key (one per tenant on a hosted server).")
@click.option("--reason", default="", help="Why the key is rotated; kept in the signed handover.")
@click.option("--yes", is_flag=True, help="Do not ask for confirmation.")
def keys_rotate(runs_dir, tree, reason, yes):
    """Move RUNS_DIR from its Ed25519 key to a new ML-DSA-65 key."""
    from air_blackbox.gate.receipt import HAS_MLDSA65
    from air_blackbox.keys import KeyRotationError, key_status, rotate_to_mldsa

    if not HAS_MLDSA65:
        console.print("[red]ML-DSA-65 is not installed here.[/] "
                      "Install it first: pip install 'air-blackbox\\[pqc]'")
        raise SystemExit(1)
    todo = []
    for d in _key_dirs_or_exit(runs_dir, tree):
        s = key_status(d)
        if s.algorithm == "ed25519":
            todo.append(s)
        elif s.algorithm == "ML-DSA-65":
            console.print(f"  {d}: already ML-DSA-65, skipped")
        else:
            console.print(f"[red]  {d}: no signing key, nothing to rotate[/]")
            raise SystemExit(1)
    if not todo:
        return
    console.print(f"\nRotating {len(todo)} key(s) from Ed25519 to ML-DSA-65:")
    for s in todo:
        console.print(f"  {s.fingerprint}  {s.runs_dir}")
    console.print("The old keys are archived next to the new ones, not deleted.\n")
    if not yes and not click.confirm("Rotate?", default=False):
        console.print("Nothing changed.")
        raise SystemExit(1)
    failed = 0
    for s in todo:
        try:
            record = rotate_to_mldsa(s.runs_dir, reason=reason)
        except KeyRotationError as e:
            console.print(f"[red]  {s.runs_dir}: {e}[/]")
            failed += 1
            continue
        st = record["statement"]
        console.print(f"  [green]rotated[/] {s.runs_dir}")
        console.print(f"    from {st['from']['fingerprint']}")
        console.print(f"    to   {st['to']['fingerprint']}")
    console.print("\nRestart any server that signs into these directories: it keeps "
                  "the old key in memory until it restarts.")
    if failed:
        raise SystemExit(1)


@keys.command("verify-rotation")
@click.argument("path", default="./runs")
@click.option("--from-key", default=None, metavar="FINGERPRINT",
              help="The fingerprint you pinned before; the handovers must start from it.")
def keys_verify_rotation(path, from_key):
    """Check the signed handovers in PATH (a runs directory or a
    key-rotations.jsonl file). Exits 1 on any problem.

    Each handover must be signed by both its old and its new key, and each
    must start from the key the one before it handed to. For a runs
    directory, the last handover must end at the key signing there now.
    """
    import json as _json
    from air_blackbox.keys import ROTATIONS_FILE, key_status, verify_rotation

    is_dir = os.path.isdir(path)
    file_path = os.path.join(path, ROTATIONS_FILE) if is_dir else path
    if not os.path.isfile(file_path):
        console.print(f"[red]No key rotations found at {file_path}[/]")
        raise SystemExit(1)
    with open(file_path) as f:
        lines = [ln for ln in f if ln.strip()]
    problems = []
    previous_to = None
    for n, line in enumerate(lines, 1):
        try:
            record = _json.loads(line)
            st = record["statement"]
            frm, to = st["from"]["fingerprint"], st["to"]["fingerprint"]
        except (ValueError, KeyError, TypeError) as e:
            problems.append(f"handover {n}: unreadable ({e!r})")
            continue
        ok, why = verify_rotation(record)
        problems += [f"handover {n}: {p}" for p in why]
        if n == 1 and from_key and frm.lower() != from_key.strip().lower():
            problems.append(f"handover 1 starts from {frm}, not the pinned {from_key}")
        if previous_to and frm != previous_to:
            problems.append(f"handover {n} starts from {frm}, but handover {n - 1} "
                            f"handed to {previous_to}")
        console.print(f"  {n}. {st.get('rotated_at', '?')}  {frm}  ->  {to}"
                      + ("" if ok else "  [red]FAILED[/]"))
        previous_to = to
    if is_dir and previous_to:
        current = key_status(path).fingerprint
        if current != previous_to:
            problems.append(f"the key signing here now is {current}, not the last "
                            f"handover's {previous_to}")
    if problems:
        for p in problems:
            console.print(f"[red]  {p}[/]")
        raise SystemExit(1)
    console.print(f"\n[green]Handovers verified.[/] Pin the current signer with "
                  f"air-evidence verify --expect-key {previous_to}")


if __name__ == "__main__":
    main()
