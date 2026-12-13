"""Agent 4 - Audience analysis.

Reads data/audience.db and writes output/audience_report.md:
  * how much data per source and topic
  * which places and "need" words come up (stress, beginner, price...)
  * strongest Indian regions on Google Trends (if collected)
  * optional: a target-audience summary written by Claude, if you have
    an Anthropic API key (ANTHROPIC_API_KEY) or ran `ant auth login`.
"""
import os
import re
import sqlite3
from collections import Counter

from .common import DB_FILE, OUTPUT_DIR, ensure_dirs

NEED_WORDS = {
    "stress / anxiety": ["stress", "anxiety", "anxious", "burnout", "overthinking"],
    "sleep": ["sleep", "insomnia"],
    "beginner": ["beginner", "first time", "first-time", "never done", "new to"],
    "price / cost": ["price", "cost", "fee", "expensive", "cheap", "afford", "donation", "₹", "rs."],
    "short time / weekend": ["weekend", "2 day", "3 day", "short", "busy"],
    "women": ["women", "woman", "ladies", "female"],
    "health / pain": ["back pain", "pain", "weight", "pcos", "health"],
    "spiritual growth": ["spiritual", "awakening", "inner peace", "self discovery", "kundalini"],
    "teacher training": ["teacher training", "ytt", "certification", "200 hour", "200hr"],
}
STOP = set("""a an the and or of to in on for with is are was were be been it this that i you we they my
your our at by from as but not so if do does did have has had me us them what how when why who which
can will just about all more most very also into out up than then there their its im dont ive get
one day days video videos thank thanks please like""".split())

MODEL = "claude-opus-5-5"


def _rows(con, sql, args=()):
    return con.execute(sql, args).fetchall()


def build_stats(con):
    s = {}
    s["by_source"] = _rows(con, "SELECT source, kind, COUNT(*) FROM items GROUP BY 1,2 ORDER BY 3 DESC")
    s["by_topic"] = _rows(con, "SELECT topic, COUNT(*) FROM items GROUP BY 1 ORDER BY 2 DESC")
    texts = [f"{t or ''} {x or ''}" for t, x in _rows(con, "SELECT title, text FROM items")]
    low = [t.lower() for t in texts]
    s["needs"] = sorted(((name, sum(any(w in t for w in words) for t in low))
                         for name, words in NEED_WORDS.items()), key=lambda x: -x[1])
    places = Counter(p for (ps,) in _rows(con, "SELECT places FROM items WHERE places != ''")
                     for p in ps.split(","))
    s["places"] = places.most_common(10)
    words = Counter(w for t in low for w in re.findall(r"[a-z]{3,}", t) if w not in STOP)
    s["top_words"] = words.most_common(25)
    s["top_items"] = _rows(con, """SELECT source, kind, title, COALESCE(views, likes, 0) AS reach, url
                                   FROM items ORDER BY reach DESC LIMIT 10""")
    s["trends"] = _rows(con, """SELECT term, region, value FROM trends
                                WHERE value > 0 ORDER BY value DESC LIMIT 15""")
    s["n_items"] = len(texts)
    return s


def stats_markdown(s):
    out = ["# Wellness audience report (pilot)\n",
           f"Rows analysed: **{s['n_items']}** (plus {len(s['trends'])} top Google Trends rows)\n",
           "## Data by source", "| Source | Kind | Rows |", "|---|---|---|"]
    out += [f"| {a} | {b} | {c} |" for a, b, c in s["by_source"]]
    out += ["", "## Rows by topic", "| Topic | Rows |", "|---|---|"]
    out += [f"| {a} | {b} |" for a, b in s["by_topic"]]
    out += ["", "## What people need (rows mentioning it)", "| Need | Rows |", "|---|---|"]
    out += [f"| {a} | {b} |" for a, b in s["needs"]]
    out += ["", "## Places mentioned", ", ".join(f"{p} ({n})" for p, n in s["places"]) or "none yet"]
    if s["trends"]:
        out += ["", "## Strongest Indian regions on Google Trends (0-100)",
                "| Term | Region | Interest |", "|---|---|---|"]
        out += [f"| {a} | {b} | {c} |" for a, b, c in s["trends"]]
    out += ["", "## Most common words", ", ".join(f"{w} ({n})" for w, n in s["top_words"])]
    out += ["", "## Highest-reach items", "| Source | Kind | Title | Views/likes |", "|---|---|---|---|"]
    out += [f"| {a} | {b} | [{(c or '')[:70]}]({e}) | {d} |" for a, b, c, d, e in s["top_items"]]
    return "\n".join(out)


def claude_summary(con, stats_md, max_snippets=40):
    """Ask Claude for a target-audience summary. Returns None if no key / not installed."""
    try:
        import anthropic
    except ImportError:
        print("[analysis] 'anthropic' not installed - skipping AI summary (pip install anthropic).")
        return None
    snippets = [f"- [{src}/{kind}] {(title or '')[:120]} :: {(text or '')[:200]}"
                for src, kind, title, text in _rows(
                    con, "SELECT source, kind, title, text FROM items ORDER BY COALESCE(views, likes, 0) DESC LIMIT ?",
                    (max_snippets,))]
    prompt = (
        "I plan to run yoga, meditation, silent sadhana and retreat events in India. "
        "Below are statistics and sample snippets collected from public sources. "
        "Write a short target-audience summary in plain English for a beginner business owner: "
        "2-3 audience personas (who, age/life stage guess, what they want, worries, where they are), "
        "the best event formats and price signals you can see, and 3 next research steps. "
        "Say clearly where the data is too thin to be sure. Keep it under 450 words.\n\n"
        f"{stats_md}\n\nSample snippets:\n" + "\n".join(snippets))
    try:
        client = anthropic.Anthropic()
        resp = client.beta.messages.create(
            model=MODEL, max_tokens=4000,
            output_config={"effort": "low"},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            messages=[{"role": "user", "content": prompt}])
    except anthropic.AuthenticationError:
        print("[analysis] No valid Anthropic key - skipping AI summary.")
        return None
    except anthropic.APIConnectionError:
        print("[analysis] Could not reach the Anthropic API - skipping AI summary.")
        return None
    except anthropic.APIStatusError as exc:
        print(f"[analysis] Anthropic API error {exc.status_code} - skipping AI summary.")
        return None
    except TypeError as exc:  # no credentials configured at all
        print(f"[analysis] No Anthropic credentials ({exc}) - skipping AI summary.")
        return None
    if resp.stop_reason == "refusal":
        return None
    u = resp.usage
    print(f"[analysis] Claude used {u.input_tokens} input + {u.output_tokens} output tokens.")
    return "".join(b.text for b in resp.content if b.type == "text")


def run(pilot=True, use_ai=True):
    ensure_dirs()
    con = sqlite3.connect(DB_FILE)
    stats = build_stats(con)
    md = stats_markdown(stats)
    if stats["n_items"] == 0 and not stats["trends"]:
        md += "\n\n_No data collected yet. Check the research step for skipped sources._"
    elif use_ai:
        summary = claude_summary(con, md)
        md += "\n\n## Target audience summary (written by Claude)\n\n" + (
            summary or "_Skipped: set ANTHROPIC_API_KEY (or run `ant auth login`) to get this section._")
    con.close()
    report = OUTPUT_DIR / "audience_report.md"
    report.write_text(md, encoding="utf-8")
    print(f"[analysis] Report written to {report}")
    return report


if __name__ == "__main__":
    run()
