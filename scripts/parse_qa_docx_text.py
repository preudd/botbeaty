"""Parse _qa_docx_extract.txt from Word table into structured QA tasks."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
raw = (ROOT / "_qa_docx_extract.txt").read_text(encoding="utf-8")

CATS = [
    "Бизнес-логика",
    "Платежи / подписки",
    "Коммуникации",
    "FSM / интерфейс",
    "Безопасность",
    "Инфраструктура",
    "Дополнительно",
]
cat_alt = "|".join(re.escape(c) for c in CATS)
row_split = re.compile(
    rf",\s*(P[0-3])\s+({cat_alt})\s*,\s*([КВСН])\s*,",
)
matches = list(row_split.finditer(raw))


def slugify(s: str, max_len: int = 42) -> str:
    s = re.sub(r"[^\w\s\-]+", "", s.lower(), flags=re.UNICODE)
    s = re.sub(r"\s+", "-", s.strip())
    return s[:max_len].strip("-") or "task"


def make_row(idx: int, prio: str, cat: str, lvl: str, bug: str, fix: str, rat: str) -> dict:
    return {
        "ticket_id": f"QA-{idx:03d}",
        "priority": prio,
        "category": cat,
        "severity": lvl,
        "title": (bug[:100] + "…") if len(bug) > 100 else bug,
        "bug_description": bug,
        "proposed_fix": fix,
        "rationale": rat,
        "tag": f"qa/{prio.lower()}/{slugify(bug)}",
    }


rows: list[dict] = []
if not matches:
    raise SystemExit("no row delimiters found")

first_start = matches[0].start()
prefix = raw[:first_start]
header_cut = re.search(
    rf"Приоритет\s+({cat_alt})\s*,\s*([КВСН])\s*,",
    prefix,
)

if header_cut:
    rest = prefix[header_cut.end() :]
    parts = rest.split(",", 2)
    prio_first = matches[0].group(1)
    if len(parts) >= 3:
        b, f, r = parts[0].strip(), parts[1].strip(), parts[2].strip().rstrip(",").strip()
        rows.append(
            make_row(
                len(rows) + 1,
                prio_first,
                header_cut.group(1),
                header_cut.group(2),
                b,
                f,
                r,
            )
        )

for i, m in enumerate(matches):
    body_start = m.end()
    body_end = matches[i + 1].start() if i + 1 < len(matches) else len(raw)
    body = raw[body_start:body_end]
    parts = body.split(",", 2)
    if len(parts) < 3:
        continue
    b, f, r = parts[0].strip(), parts[1].strip(), parts[2].strip().rstrip(",").strip()
    rows.append(make_row(len(rows) + 1, m.group(1), m.group(2), m.group(3), b, f, r))

(ROOT / "_qa_tasks_parsed.json").write_text(
    json.dumps(rows, ensure_ascii=False, indent=2),
    encoding="utf-8",
)

lines = [
    "# QA backlog: задачи из Telegram Bot Qa Tasks.docx",
    "",
    "Формат для импорта в Jira / YouTrack / Linear: используйте `_qa_tasks_parsed.json` или таблицу ниже.",
    "",
    "| ID | Приоритет | Ур. | Категория | Тег |",
    "|----|-----------|-----|-----------|-----|",
]
for r in rows:
    short_tag = r["tag"].split("/")[-1][:45]
    lines.append(
        f"| {r['ticket_id']} | {r['priority']} | {r['severity']} | {r['category']} | `{short_tag}` |"
    )
lines.append("")
lines.append("---")
lines.append("")
for r in rows:
    lines.extend(
        [
            f"## {r['ticket_id']} — {r['title']}",
            "",
            f"- **Приоритет:** {r['priority']} · **Уровень (К/В/С/Н):** {r['severity']} · **Категория:** {r['category']}",
            f"- **Тег:** `{r['tag']}`",
            "",
            "### Описание (баг / недочёт)",
            "",
            r["bug_description"],
            "",
            "### Предлагаемое исправление / улучшение",
            "",
            r["proposed_fix"],
            "",
            "### Обоснование",
            "",
            r["rationale"],
            "",
            "---",
            "",
        ]
    )

(ROOT / "QA_BACKLOG.md").write_text("\n".join(lines), encoding="utf-8")
print("tasks:", len(rows), "OK -> QA_BACKLOG.md, _qa_tasks_parsed.json")
