"""
main.py
=======

Application entry point for the SAP HANA Schema Validation Tool.

Orchestrates the end-to-end workflow via :func:`validation_runner.run_validation`
so the CLI and web UI share one validation path.

Run with::

    python main.py
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from config import AppConfig, ConfigError, load_app_config
from llm_summary import LLMSummaryError
from validation_runner import ValidationRunError, run_validation


def force_utf8_output() -> None:
    """Force stdout/stderr to UTF-8.

    The AI summary contains Unicode characters (e.g. status emoji). On Windows
    the default console encoding is cp1252, which raises ``UnicodeEncodeError``
    when such characters are printed. Reconfiguring to UTF-8 avoids this.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            # Older interpreters / redirected streams may not support this.
            pass


def configure_logging() -> None:
    """Configure root logging for the application.

    Uses a concise, timestamped format written to stderr so that stdout is
    reserved for the formatted report itself.
    """
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        stream=sys.stderr,
    )


def print_report(
    config: AppConfig,
    comparison_report: Dict[str, Any],
    ai_summary: str,
) -> None:
    """Print the final, human-facing console report.

    Args:
        config: The application configuration (for table identifiers).
        comparison_report: The structured JSON comparison report.
        ai_summary: The AI-generated plain-text summary.
    """
    print("\n========== SOURCE TABLE ==========")
    print(f"Schema : {config.source.schema}")
    print(f"Table  : {config.source.table}")

    print("\n========== TARGET TABLE ==========")
    print(f"Schema : {config.target.schema}")
    print(f"Table  : {config.target.table}")

    print("\n========== RAW COMPARISON ==========")
    print(json.dumps(comparison_report, indent=2, sort_keys=True, default=str))

    print("\n========== AI SUMMARY ==========")
    print(ai_summary)
    print()


def _resolve_report_path(config: AppConfig) -> Path:
    """Determine where the Markdown report document should be written.

    Uses ``REPORT_OUTPUT_PATH`` when provided, otherwise generates a
    timestamped filename in the current working directory.

    Args:
        config: The application configuration.

    Returns:
        The resolved output :class:`~pathlib.Path`.
    """
    if config.report_output_path:
        return Path(config.report_output_path)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = (
        f"schema_validation_report_"
        f"{config.source.schema}_{config.source.table}__vs__"
        f"{config.target.schema}_{config.target.table}_{timestamp}.md"
    )
    return Path(filename)


def _build_markdown_document(
    config: AppConfig,
    comparison_report: Dict[str, Any],
    ai_summary: str,
) -> str:
    """Build the full Markdown report document as a string.

    The document contains the table identifiers, the AI-generated summary
    (already Markdown), and the raw JSON comparison as an appendix.

    Args:
        config: The application configuration.
        comparison_report: The structured JSON comparison report.
        ai_summary: The AI-generated summary text.

    Returns:
        The complete Markdown document.
    """
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    raw_json = json.dumps(comparison_report, indent=2, sort_keys=True, default=str)

    return f"""# SAP HANA Schema Validation Report

**Generated:** {generated_at}

## Tables Compared

| Role   | Schema | Table |
| ------ | ------ | ----- |
| Source | `{config.source.schema}` | `{config.source.table}` |
| Target | `{config.target.schema}` | `{config.target.table}` |

---

## AI Summary

{ai_summary}

---

## Appendix: Raw Comparison (JSON)

```json
{raw_json}
```
"""


# Self-contained CSS so the exported HTML renders well in any browser and
# prints cleanly to PDF (File > Print > Save as PDF).
_HTML_CSS = """
:root { color-scheme: light; }
body {
    font-family: -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    line-height: 1.55;
    max-width: 960px;
    margin: 40px auto;
    padding: 0 24px;
    color: #1f2328;
}
h1 { font-size: 1.9rem; border-bottom: 2px solid #d0d7de; padding-bottom: .3em; }
h2 { font-size: 1.4rem; border-bottom: 1px solid #d0d7de; padding-bottom: .3em;
     margin-top: 2em; }
table { border-collapse: collapse; width: 100%; margin: 1em 0; }
th, td { border: 1px solid #d0d7de; padding: 8px 12px; text-align: left;
         vertical-align: top; }
th { background: #f6f8fa; }
tr:nth-child(even) td { background: #fafbfc; }
code { background: #f0f1f3; padding: .15em .35em; border-radius: 4px;
       font-family: "SFMono-Regular", Consolas, monospace; font-size: .9em; }
pre { background: #f6f8fa; border: 1px solid #d0d7de; border-radius: 6px;
      padding: 14px; overflow-x: auto; }
pre code { background: none; padding: 0; }
hr { border: none; border-top: 1px solid #d0d7de; margin: 2em 0; }
"""


def write_report_doc(
    config: AppConfig,
    comparison_report: Dict[str, Any],
    ai_summary: str,
) -> Dict[str, Path]:
    """Write the validation output as both a Markdown and an HTML document.

    The Markdown file preserves the raw source; the HTML file is a
    self-contained, styled rendering (great to view in a browser or
    print/save as PDF).

    Args:
        config: The application configuration.
        comparison_report: The structured JSON comparison report.
        ai_summary: The AI-generated summary text.

    Returns:
        A mapping with keys ``"markdown"`` and ``"html"`` to the written paths.
    """
    md_path = _resolve_report_path(config)
    html_path = md_path.with_suffix(".html")

    document = _build_markdown_document(config, comparison_report, ai_summary)

    # Ensure any parent directories exist before writing.
    if md_path.parent and not md_path.parent.exists():
        md_path.parent.mkdir(parents=True, exist_ok=True)

    md_path.write_text(document, encoding="utf-8")

    html_body = _markdown_to_html(document)
    html_document = (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n<head>\n'
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        "<title>SAP HANA Schema Validation Report</title>\n"
        f"<style>{_HTML_CSS}</style>\n"
        "</head>\n<body>\n"
        f"{html_body}\n"
        "</body>\n</html>\n"
    )
    html_path.write_text(html_document, encoding="utf-8")

    return {"markdown": md_path, "html": html_path}


def _markdown_to_html(markdown_text: str) -> str:
    """Convert Markdown to an HTML fragment.

    Uses the ``tables`` and ``fenced_code`` extensions so the report's pipe
    tables and JSON code block render correctly.

    Args:
        markdown_text: The Markdown document body.

    Returns:
        The rendered HTML fragment (no ``<html>`` wrapper).
    """
    import markdown as md

    return md.markdown(
        markdown_text,
        extensions=["tables", "fenced_code", "sane_lists"],
    )


def run() -> int:
    """Execute the full validation workflow.

    Returns:
        A process exit code: ``0`` on success, non-zero on failure.
    """
    logger = logging.getLogger("main")

    # 1. Configuration ------------------------------------------------------
    try:
        config = load_app_config()
    except ConfigError as exc:
        logger.error("Configuration error: %s", exc)
        return 2

    try:
        # 2–5. Shared validation path (connect → metadata → compare → AI)
        result = run_validation(config, run_ai_summary=True)
        comparison_report: Dict[str, Any] = {
            "schema_comparison": result["schema_comparison"],
            "table_level_validation": result["table_level_validation"],
        }
        ai_summary = result.get("ai_summary") or "(AI summary unavailable)"

        # 6. Persist the report documents FIRST, so the artifacts are never
        # lost even if console printing hits an encoding issue.
        report_paths: Dict[str, Path] = {}
        try:
            report_paths = write_report_doc(config, comparison_report, ai_summary)
            for label, path in report_paths.items():
                logger.info("Report (%s) written to: %s", label, path.resolve())
        except OSError as exc:
            logger.error("Could not write report document: %s", exc)

        # 6b. Print the formatted report to the console.
        print_report(config, comparison_report, ai_summary)
        for label, path in report_paths.items():
            print(f"Report ({label}) saved to: {path.resolve()}")

        return 0

    except ValidationRunError as exc:
        code_map = {
            "config": 2,
            "connection": 3,
            "metadata": 4,
            "table_validation": 5,
        }
        exit_code = code_map.get(exc.code, 1)
        if exc.code == "connection":
            logger.error("Could not connect to SAP HANA: %s", exc)
        elif exc.code == "metadata":
            logger.error("Metadata extraction failed: %s", exc)
        elif exc.code == "table_validation":
            logger.error("Table-level validation failed: %s", exc)
        elif exc.code == "config":
            logger.error("Configuration error: %s", exc)
        else:
            logger.error("Validation failed: %s", exc)
        return exit_code
    except LLMSummaryError as exc:
        # Should not reach here — run_validation degrades gracefully.
        logger.error("AI summary unavailable: %s", exc)
        return 1
    except Exception as exc:  # noqa: BLE001 - top-level safety net.
        logger.exception("Unexpected fatal error: %s", exc)
        return 1


def main() -> None:
    """Console entry point."""
    force_utf8_output()
    configure_logging()
    sys.exit(run())


if __name__ == "__main__":
    main()
