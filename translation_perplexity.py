"""Build the Golden 100 comparison against OpenAI's published base-model loss."""
from collections import defaultdict
import csv
import hashlib
from html import escape
import json
import math
from pathlib import Path
from statistics import mean

SOURCE = "https://openai.com/index/perplexity-and-intelligence/"
GOLDEN_SHA256 = "ec068315dae265bd147060107cdcb0b7cf41b9560d77bce89d56d75425e2aeaa"
IDENTITY = ("corpus_order", "corpus_source_row_id", "lemma_id", "human_translation_id",
            "source_text_version_id", "source_document")
VERSIONS = (1, 2, 3)
# Published values, not estimates. Groups with shared values retain the official label.
# Exact historical snapshots are mapped to their named release family, not asserted
# to be the exact pretraining checkpoint. Do not map GPT-5.3 Chat to GPT-5.3 Codex.
PROFILES = {
    "gpt-4-turbo-2024-04-09": ("GPT-4 Turbo", 0.909, ("gpt-4-turbo-2024-04-09",)),
    **{f"gpt-4o-{d}": ("GPT-4o / o1", 0.904, (f"gpt-4o-{d}",))
       for d in ("2024-05-13", "2024-08-06", "2024-11-20")},
    "gpt-4.1-2025-04-14": ("GPT-4.1 / o3", 0.902, ("gpt-4.1-2025-04-14",)),
    "gpt-5": ("GPT-5 / 5.1", 0.893, ("gpt-5-2025-08-07",)),
    "gpt-5.1": ("GPT-5 / 5.1", 0.893, ("gpt-5.1-2025-11-13",)),
    "gpt-5.2": ("GPT-5.2", 0.888, ("gpt-5.2", "gpt-5.2-2025-12-11")),
    "gpt-5.3-chat-latest": (None, None, ()),
    "gpt-5.4": ("GPT-5.3-Codex / 5.4", 0.871, ("gpt-5.4",)),
    "gpt-5.5": ("GPT-5.5", 0.848, ("gpt-5.5",)),
    "gpt-5.6-sol": ("GPT-5.6 Sol", 0.828, ("gpt-5.6-sol",)),
    "gpt-6-astra": ("GPT-6 Astra", 0.783, ("gpt-6-astra",)),
    "gpt-6.1-sol": (None, None, ()),
    "gpt-6.1-astra": (None, None, ()),
    "gpt-6.2-sol": (None, None, ()),
    "gpt-6.2-astra": ("GPT-6.2 Astra", 0.761, ("gpt-6.2-astra",)),
    "claude_fable_5": (None, None, ()),
    "claude_opus_4_8": (None, None, ()),
    "claude_sonnet_5": (None, None, ()),
}


def cohort_hash(rows):
    return hashlib.sha256(json.dumps(sorted(tuple(str(r.get(k) or "") for k in IDENTITY)
                                           for r in rows), separators=(",", ":")).encode()).hexdigest()


def score(row):
    try:
        value = float(row.get("chrfpp"))
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) and 0 <= value <= 1 else None


def compare(rows):
    groups = defaultdict(list)
    for r in rows:
        if r.get("corpus") == "paper_kappa_review":
            version = int(r["profile_version"])
            if version in VERSIONS:
                groups[(r["profile_name"], version)].append(r)
    results = []
    for profile in dict.fromkeys([*PROFILES, *(p for p, _ in sorted(groups))]):
        label, loss, allowed = PROFILES.get(profile, (None, None, ()))
        for version in VERSIONS:
            group = groups[profile, version]
            models = sorted({str(r.get("model") or "") for r in group})
            scores = [score(r) for r in group]
            if not group:
                state = "No published scores"
            elif cohort_hash(group) != GOLDEN_SHA256:
                state = "Incomplete or different cohort"
            elif None in scores:
                state = "Missing valid chrF++ scores"
            elif loss is None:
                state = "Complete; no comparable published loss"
            elif not set(models) <= set(allowed):
                state = "Complete; returned model not mapped to published release"
            else:
                state = "Plotted"
            results.append(dict(profile=profile, prompt_version=version, pairs=len(group),
                                actual_models="; ".join(models), published_model=label,
                                log_perplexity=loss, perplexity=math.exp(loss) if loss is not None else None,
                                mean_chrfpp=mean(scores) if scores and
                                None not in scores and cohort_hash(group) == GOLDEN_SHA256 else None,
                                status=state))
    return results


def model_annotation(profile):
    if profile.startswith("gpt-4o-"):
        return f"GPT-4o ({profile.removeprefix('gpt-4o-')})"
    if profile == "gpt-4-turbo-2024-04-09":
        return "GPT-4 Turbo"
    if profile == "gpt-4.1-2025-04-14":
        return "GPT-4.1"
    return profile.replace("gpt-", "GPT-", 1).removesuffix("-sol").removesuffix("-astra") + (
        " Sol" if profile.endswith("-sol") else " Astra" if profile.endswith("-astra") else "")


def plot(rows, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(3, 1, figsize=(12, 10.5), sharex=True, sharey=True)
    fig.subplots_adjust(left=.23, right=.80, bottom=.075, top=.95, hspace=.24)
    for version, ax in zip(VERSIONS, axes):
        points = [r for r in rows if r["status"] == "Plotted" and r["prompt_version"] == version]
        ax.set_title(f"Prompt V{version}", loc="left", weight="bold")
        ax.set_ylabel("Mean chrF++ (%)")
        ax.grid(alpha=.2)
        if not points:
            ax.text(.5, .5, "No fully matched results", ha="center", transform=ax.transAxes)
        for r in points:
            x, y = math.exp(r["log_perplexity"]), 100*r["mean_chrfpp"]
            ax.scatter(x, y, color="#134e75", s=26, zorder=3)
            r["plot_label"] = model_annotation(r["profile"])
        # Put the older half on the left and newer half on the right. Space
        # each column vertically so nearly coincident snapshots stay legible.
        ordered = sorted(points, key=lambda r: (-r["log_perplexity"], r["profile"]))
        split = (len(ordered)+1)//2
        for side, group in (("left", ordered[:split]), ("right", ordered[split:])):
            group.sort(key=lambda r: (r["mean_chrfpp"], r["profile"]))
            for i, r in enumerate(group):
                rail_y = .5 if len(group)==1 else .09 + .82*i/(len(group)-1)
                x, y = math.exp(r["log_perplexity"]), 100*r["mean_chrfpp"]
                ax.annotate(r["plot_label"], (x, y),
                            xytext=(-.025 if side=="left" else 1.025, rail_y),
                            textcoords="axes fraction", ha="right" if side=="left" else "left",
                            va="center", fontsize=9, color="#18354a",
                            arrowprops=dict(arrowstyle="-", color="#7691a3", lw=.65,
                                            shrinkA=4, shrinkB=3),
                            annotation_clip=False, zorder=2)
    # The three panels share an x-axis; reverse it once, not once per panel.
    axes[-1].invert_xaxis()
    axes[-1].set_xlabel("OpenAI base-model perplexity on internal code (high to low)")
    fig.savefig(path, format="svg", metadata={"Date": None})
    plt.close(fig)


def chart_image_src(svg_path: Path) -> str:
    """Give updated SVG bytes a fresh URL without expiring other cached assets."""
    return f"{svg_path.name}?v={hashlib.sha256(svg_path.read_bytes()).hexdigest()[:16]}"


def generate(rows, directory: Path):
    directory.mkdir(parents=True, exist_ok=True)
    entries = compare(rows)
    svg_path = directory / "translation_perplexity.svg"
    plot(entries, svg_path)
    image_src = chart_image_src(svg_path)
    fields = ["profile", "prompt_version", "pairs", "actual_models", "published_model",
              "log_perplexity", "perplexity", "mean_chrfpp", "status", "plot_label", "source_url"]
    with (directory / "translation_perplexity.csv").open("w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, fieldnames=fields)
        writer.writeheader()
        writer.writerows(dict(r, source_url=SOURCE if r["log_perplexity"] is not None else "") for r in entries)
    table = []
    for r in entries:
        def cell(v):
            return "<td>" + escape("" if v is None else str(v)) + "</td>"
        table.append("<tr>" + "".join(map(cell, [r["profile"], r["prompt_version"], r["pairs"],
                        r["actual_models"], r["published_model"], r["log_perplexity"],
                        f'{r["perplexity"]:.3f}' if r["perplexity"] is not None else None,
                        f'{100*r["mean_chrfpp"]:.2f}%' if r["mean_chrfpp"] is not None else None,
                        r.get("plot_label"), r["status"]])) + "</tr>")
    (directory / "translation_perplexity.html").write_text(f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>OpenAI perplexity and Stephanos translation scores</title>
<style>body{{font:1rem/1.5 system-ui;margin:2rem auto;max-width:72rem;padding:0 1rem}}
img{{max-width:100%;height:auto}} table{{border-collapse:collapse}} th,td{{border-bottom:1px solid #ccc;
padding:.45rem;text-align:left}} .scroll{{overflow:auto}}</style>
<main><nav><a href="../">Stephanos</a> / <a href="prompt_evaluation.html">Prompt evaluation</a></nav>
<h1>OpenAI perplexity and Stephanos translation scores</h1>
<p>The horizontal axis shows raw perplexity on a linear scale, calculated as exp(log-perplexity)
from <a href="{SOURCE}">OpenAI’s published base-model cross-entropy loss</a>.
It was measured on OpenAI’s internal codebase, not on Greek. Higher perplexity is on the left.
The vertical axis is mean passage-level
chrF++ against the human translations for the same 100 Stephanos passages.
chrF++ measures character and word overlap; it is not a human judgement of translation quality.</p>
<p>Each panel uses a different version of the translation prompt. Model names label the plotted points;
leader lines connect each name to its point. OpenAI reports some base-model values for groups of releases;
translation runs use API models, so a match is at the release-family level, not proof of
identical checkpoints. Some points may overlap. No missing perplexity is estimated.</p>
<img src="{image_src}" alt="Scatter plots of raw perplexity and mean chrF++ for V1, V2 and V3 with model names next to each panel; full values follow in the table.">
<h2>Coverage and scores</h2>
<p>A point requires all 100 matching passage, source and reference IDs, valid scores and
a mapped returned model. Pair counts alone do not establish a match.
<a href="translation_perplexity.csv">Download CSV</a>.</p>
<div class="scroll"><table><thead><tr><th>Profile</th><th>Prompt V</th><th>Pairs</th><th>API model IDs</th>
<th>Published base model</th><th>Log-perplexity</th><th>Perplexity</th><th>Mean chrF++</th><th>Chart label</th><th>Status</th>
</tr></thead><tbody>{''.join(table)}</tbody></table></div></main></html>
""", encoding="utf-8")
    return entries


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rows_csv", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    with args.rows_csv.open(newline="", encoding="utf-8") as handle:
        generate(csv.DictReader(handle), args.output_dir)
