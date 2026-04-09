"""Parse _qa_docx_extract_v2.txt (Word export with labeled fields)."""
import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
raw = (ROOT / "_qa_docx_extract_v2.txt").read_text(encoding="utf-8")

LVL_MAP = {
    "Критичный": "К",
    "Высокий": "В",
    "Средний": "С",
    "Низкий": "Н",
}
PRI_JIRA = {"P0": "Highest", "P1": "High", "P2": "Medium", "P3": "Low"}


def slugify(s: str, max_len: int = 40) -> str:
    s = re.sub(r"[^\w\s\-]+", "", s.lower(), flags=re.UNICODE)
    s = re.sub(r"\s+", "-", s.strip())
    return (s[:max_len].strip("-") or "task").replace("--", "-")


def parse_v2(text: str) -> list[dict]:
    chunks = ("Категория:" + p for p in text.split("Категория:")[1:])
    rows: list[dict] = []
    rx = re.compile(
        r"^Категория:\s*(.*?)\s*Уровень:\s*(.*?)\s*Баг / недочёт:\s*(.*?)\s*"
        r"Предложение по исправлению / улучшению:\s*(.*?)\s*"
        r"Почему важно:\s*(.*?)\s*Приоритет:\s*(P[0-3])\s*$",
        re.DOTALL | re.MULTILINE,
    )
    for ch in chunks:
        ch = ch.strip()
        m = rx.match(ch)
        if not m:
            raise ValueError(f"parse fail: {ch[:120]}...")
        cat, lvl_ru, bug, fix, why, prio = (
            g.strip() for g in m.groups()
        )
        sev = LVL_MAP.get(lvl_ru, lvl_ru[:1])
        tid = len(rows) + 1
        rows.append(
            {
                "ticket_id": f"QA-{tid:03d}",
                "priority": prio,
                "category": cat,
                "severity": sev,
                "severity_label": lvl_ru,
                "title": (bug[:100] + "…") if len(bug) > 100 else bug,
                "bug_description": bug,
                "proposed_fix": fix,
                "rationale": why,
                "tag": f"qa/{prio.lower()}/{slugify(bug)}",
                "source": "Telegram Bot Qa Tasks (2).docx",
            }
        )
    return rows


def main() -> None:
    rows = parse_v2(raw)
    (ROOT / "_qa_tasks_parsed.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    lines = [
        "# QA backlog — **версия 2** (`Telegram Bot Qa Tasks (2).docx`)",
        "",
        f"Всего задач: **{len(rows)}**. Machine-readable: `_qa_tasks_parsed.json`, импорт: `QA_TASKS_IMPORT.csv`.",
        "",
        "| ID | P | Ур. | Категория | Тема | Тег |",
        "|----|---|-----|-----------|------|-----|",
    ]
    for r in rows:
        lines.append(
            f"| {r['ticket_id']} | {r['priority']} | {r['severity']} | {r['category']} | {r['title'][:55].replace('|', '/')} | `{r['tag']}` |"
        )
    lines.extend(["", "---", ""])
    for r in rows:
        lines.extend(
            [
                f"## {r['ticket_id']} — {r['title']}",
                "",
                f"- **Приоритет:** {r['priority']} · **Уровень:** {r['severity']} ({r['severity_label']}) · **Категория:** {r['category']}",
                f"- **Тег:** `{r['tag']}`",
                "",
                "### Баг / недочёт",
                r["bug_description"],
                "",
                "### Предложение по исправлению / улучшению",
                r["proposed_fix"],
                "",
                "### Почему важно",
                r["rationale"],
                "",
                "---",
                "",
            ]
        )
    (ROOT / "QA_BACKLOG.md").write_text("\n".join(lines), encoding="utf-8")

    with (ROOT / "QA_TASKS_IMPORT.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "Summary",
                "Issue Key",
                "Priority",
                "Labels",
                "Category",
                "Severity",
                "Description",
            ]
        )
        for r in rows:
            desc = (
                f"Bug: {r['bug_description']}\n\nFix: {r['proposed_fix']}\n\nWhy: {r['rationale']}\n\nTag: {r['tag']}"
            )
            w.writerow(
                [
                    r["title"],
                    r["ticket_id"],
                    PRI_JIRA[r["priority"]],
                    r["tag"],
                    r["category"],
                    r["severity"],
                    desc,
                ]
            )
    print("OK", len(rows), "tasks")


if __name__ == "__main__":
    main()
