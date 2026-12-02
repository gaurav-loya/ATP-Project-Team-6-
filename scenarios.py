# PART 5 - Demo scenarios A, B, C and the parameter sweep

from models import Config, Title, build_catalog, total_size
from cache import StreamNestCache
from baselines import LRUCache, LFUCache
from policy import score, sort_titles
from simulator import daily_rhythm, burst, merge, run


# ---------- Printing helpers ----------
def fmt_time(t):
    t = int(t + 0.5)
    day = t // 1440 + 1
    hour = (t % 1440) // 60
    minute = t % 60
    return f"D{day} {hour:02d}:{minute:02d}"


def pad(text, width):
    text = str(text)
    return text + " " * (width - len(text))


def print_table(headers, rows):
    widths = []
    for col in range(len(headers)):
        width = len(str(headers[col]))
        for row in rows:
            if len(str(row[col])) > width:
                width = len(str(row[col]))
        widths.append(width)

    line = ""
    for col in range(len(headers)):
        line += pad(headers[col], widths[col]) + "  "
    print(line)
    print("-" * len(line))
    for row in rows:
        line = ""
        for col in range(len(headers)):
            line += pad(row[col], widths[col]) + "  "
        print(line)


def print_heading(text):
    print("=" * 78)
    print(text)
    print("=" * 78)


def print_checks(checks):
    print("\nChecks:")
    for name, passed, detail in checks:
        if passed:
            status = "PASS"
        else:
            status = "FAIL"
        print(f"  [{status}] {name}  {detail}")


def make_caches(cfg):
    return [StreamNestCache(cfg), LRUCache(cfg), LFUCache(cfg)]


def index_titles(catalog):
    titles = {}
    for title in catalog:
        titles[title.title_id] = title
    return titles


# ---------- Comparison table: StreamNest vs LRU vs LFU ----------
LOSS_REASONS = {
    "Hit rate": "StreamNest values fetch-seconds per GB, not request count, and streams one-off titles through.",
    "Byte hit rate": "the score is per GB, so StreamNest prefers several small titles over one large one.",
    "GB fetched": "favouring small titles per GB means the large titles it gives up are re-fetched in full.",
    "Fetch seconds": "its damped demand estimate (and ~30 min shift delay) lagged the real pattern here.",
}


def get_metric(cache, name):
    if name == "Hit rate":
        return cache.hit_rate()
    if name == "Byte hit rate":
        return cache.byte_hit_rate()
    if name == "GB fetched":
        return cache.metrics["gb_fetched"]
    return cache.metrics["fetch_seconds"]


    def compare(caches):
        rows = []
        for cache in caches:
            m = cache.metrics
            rows.append([cache.name, f"{cache.hit_rate():.1%}", f"{cache.byte_hit_rate():.1%}",
                        f"{m['gb_fetched']:,.0f}", f"{m['fetch_seconds']:,.0f}",
                        m["evictions"], m["bypasses"]])
        print_table(["Policy", "Hit rate", "Byte hit rate", "GB fetched", "Fetch seconds",
                    "Evictions", "Bypasses"], rows)

        # which policy wins each metric (higher is better for rates, lower for costs)
        print()
        lost = []
        for name in ["Hit rate", "Byte hit rate", "GB fetched", "Fetch seconds"]:
            best = caches[0]
            for cache in caches:
                if name in ["Hit rate", "Byte hit rate"]:
                    if get_metric(cache, name) > get_metric(best, name):
                        best = cache
                else:
                    if get_metric(cache, name) < get_metric(best, name):
                        best = cache
            if best.name == "StreamNest":
                print(f"  {pad(name, 14)} best: StreamNest")
            else:
                lost.append(name)
                print(f"  {pad(name, 14)} best: {best.name} (StreamNest did NOT win) - {LOSS_REASONS[name]}")
        return lost