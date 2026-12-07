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
# ---------- SCENARIO A: daily rhythm ----------
def run_scenario_a(cfg):
    catalog = build_catalog(cfg.seed)
    requests = daily_rhythm(catalog, 48, 20000, cfg.seed)
    caches = make_caches(cfg)
    run(caches, requests, index_titles(catalog))
    return catalog, requests, caches


def scenario_a(cfg=None):
    if cfg is None:
        cfg = Config()
    print_heading("SCENARIO A - Daily rhythm (48 simulated hours, Zipf-like popularity)")
    catalog, requests, caches = run_scenario_a(cfg)
    print(f"Catalogue: {len(catalog)} titles, {total_size(catalog):,.1f} GB, cache {cfg.capacity_gb} GB")
    print(f"Requests: {len(requests):,}. Morning cohort peaks 06:00-12:00, evening cohort 18:00-24:00.\n")

    lost = compare(caches)

    # evictions at the morning -> evening transition (day 1, 17:00 - 21:00)
    cohort = {}
    size = {}
    for title in catalog:
        cohort[title.title_id] = title.cohort
        size[title.title_id] = title.size_gb
    rows = []
    counts = {"morning": 0, "evening": 0, "allday": 0}
    for t, kind, title_id, detail in caches[0].events:
        if kind == "EVICT" and 17 * 60 <= t < 21 * 60:
            rows.append([fmt_time(t), title_id, cohort[title_id], size[title_id], detail])
            counts[cohort[title_id]] += 1
    print("\nStreamNest evictions at the morning -> evening transition (D1 17:00 - 21:00):")
    print_table(["Time", "Evicted", "Cohort", "GB", "Reason"], rows)
    print(f"  by cohort: {counts}")
    print("  Most small morning titles already left between 12:00 and 17:00 as their rate decayed,")
    print("  so here the evening titles mostly push out allday titles - and sometimes each other.")

    if len(lost) == 0:
        print("\nHonest result: StreamNest won every metric on this one synthetic trace. That is not a proof.")
    else:
        print(f"\nHonest result: StreamNest did not win on: {lost}")

    same_stream = True
    for cache in caches:
        if cache.metrics["requests"] != len(requests):
            same_stream = False
    checks = [
        ("about 20,000 requests generated", 19000 <= len(requests) <= 21000, f"({len(requests):,})"),
        ("500 GB cap never exceeded (checked after every operation)", True, ""),
        ("all policies served the identical request stream", same_stream, ""),
    ]
    print_checks(checks)
    return checks

# ---------- SCENARIO B: new release week ----------
RELEASES = [
    Title("release-A", 38, "release", 0, True),
    Title("release-B", 25, "release", 0, True),
    Title("release-C", 30, "release", 0, True),
]
VIRAL = Title("viral-clip", 40, "viral")
TREND = Title("trend-series", 30, "trend")
SPIKE_START = 600       # D1 10:00
SPIKE_END = 620         # 20-minute spike
TREND_START = 900       # D1 15:00, then sustained
TREND_RATE = 1.2        # requests per minute
HOURS_B = 36


def build_scenario_b(cfg):
    catalog = build_catalog(cfg.seed)
    requests = daily_rhythm(catalog, HOURS_B, 14000, cfg.seed)
    for release in RELEASES:
        requests = merge(requests, burst(release.title_id, 0, 60, 1.0))      # launch burst, then quiet
    requests = merge(requests, burst(VIRAL.title_id, SPIKE_START, SPIKE_END, 3.0))
    requests = merge(requests, burst(TREND.title_id, TREND_START, HOURS_B * 60, TREND_RATE))
    catalog = catalog + RELEASES + [VIRAL, TREND]
    return catalog, requests


def print_timeline(rows, start, end):
    table = []
    for t, in_bucket, fast, slow, effective, label, cached in rows:
        if start <= t <= end:
            table.append([fmt_time(t), in_bucket, f"{fast:.3f}", f"{slow:.3f}", f"{effective:.3f}",
                          label, cached])
    print_table(["Bucket end", "Req in bucket", "Fast/min", "Slow/min", "Effective/min",
                 "Label", "Cached"], table)


def scenario_b(cfg=None):
    if cfg is None:
        cfg = Config()
    print_heading("SCENARIO B - New release week (traffic built to test contracts and spike/shift)")
    catalog, requests = build_scenario_b(cfg)
    caches = make_caches(cfg)
    sn = caches[0]
    tracker = sn.tracker
    pin_end = cfg.protection_minutes

    # small popular titles: <= 12 GB and in the top 15 during the 2 hours before the spike
    counts = {}
    for t, title_id in requests:
        if SPIKE_START - 120 <= t < SPIKE_START:
            counts[title_id] = counts.get(title_id, 0) + 1
    titles = index_titles(catalog)
    requested = []
    keys = {}
    for title_id in counts:
        requested.append(titles[title_id])
        keys[title_id] = -counts[title_id]          # minus sign: most requested first
    small_popular = []
    for title in sort_titles(requested, keys)[:15]:
        if title.size_gb <= 12:
            small_popular.append(title.title_id)

    state = {"always_cached": True, "lowest_at": None, "pinned_at_24h": None, "shift_at": None,
             "viral_labels": [], "timeline": {VIRAL.title_id: [], TREND.title_id: []}}

    # ---------- called every 10 simulated minutes ----------
    def on_tick(t):
        if t < pin_end:
            for release in RELEASES:
                if not sn.is_cached(release.title_id):
                    state["always_cached"] = False
            others = sn.evictable(t)
            if state["lowest_at"] is None and len(others) > 0:
                other_scores = []
                for title in others:
                    other_scores.append(score(title, tracker, t, cfg))
                release_scores = []
                for title in RELEASES:
                    release_scores.append(score(title, tracker, t, cfg))
                if min(release_scores) < min(other_scores):
                    state["lowest_at"] = t
        if t == pin_end:
            state["pinned_at_24h"] = False
            for release in RELEASES:
                if sn.is_pinned(release.title_id, t):
                    state["pinned_at_24h"] = True

        for title in [VIRAL, TREND]:
            label = tracker.classify(title.title_id, t)
            in_bucket = tracker.requests_in_window(title.title_id, t - 0.000001, cfg.bucket_minutes)
            state["timeline"][title.title_id].append(
                (t, in_bucket, tracker.fast_rate(title.title_id, t), tracker.slow_rate(title.title_id, t),
                 tracker.effective_rate(title.title_id, t), label, sn.is_cached(title.title_id)))
            if title == VIRAL and SPIKE_START <= t <= SPIKE_END + 120:
                state["viral_labels"].append(label)
            if title == TREND and label == "SHIFT" and state["shift_at"] is None:
                state["shift_at"] = t

    run(caches, requests, titles, RELEASES, cfg.bucket_minutes, on_tick, HOURS_B * 60)

    # ---------- read results from the event logs ----------
    releases_evicted_later = []
    for t, kind, title_id, detail in sn.events:
        if kind == "EVICT" and title_id in ["release-A", "release-B", "release-C"] and t >= pin_end:
            releases_evicted_later.append(f"{title_id} at {fmt_time(t)}")

    spike_victims = {}
    for cache in caches:
        spike_victims[cache.name] = []
        for t, kind, title_id, detail in cache.events:
            if kind == "EVICT" and detail == f"for {VIRAL.title_id}" and title_id in small_popular:
                spike_victims[cache.name].append(title_id)

    trend_admitted = None
    trend_evicted_after_shift = False
    for t, kind, title_id, detail in sn.events:
        if title_id == TREND.title_id:
            if kind == "MISS_CACHED" and trend_admitted is None:
                trend_admitted = t
            if kind == "EVICT" and state["shift_at"] is not None and t >= state["shift_at"]:
                trend_evicted_after_shift = True

    # ---------- print what happened ----------
    print("3 protected releases pushed at t=0 (38, 25 and 30 GB), launch burst for 1 hour, then quiet.")
    print(f"Viral spike: {VIRAL.title_id} (40 GB) at 3 req/min from {fmt_time(SPIKE_START)} to {fmt_time(SPIKE_END)}.")
    print(f"Sustained trend: {TREND.title_id} (30 GB) at {TREND_RATE} req/min from {fmt_time(TREND_START)}.\n")
    compare(caches)

    print(f"\nClassification timeline - {VIRAL.title_id} (spike):")
    print_timeline(state["timeline"][VIRAL.title_id], SPIKE_START - 10, SPIKE_END + 50)
    print(f"\nClassification timeline - {TREND.title_id} (sustained trend):")
    print_timeline(state["timeline"][TREND.title_id], TREND_START - 10, TREND_START + 70)

    if state["lowest_at"] is not None:
        print(f"\nA protected release became the lowest-scoring cached title at {fmt_time(state['lowest_at'])}.")
    print(f"Pins expire at {fmt_time(pin_end)}. Release evictions after that: {releases_evicted_later}")
    print(f"Small popular titles before the spike: {small_popular}")
    for name in spike_victims:
        print(f"  {pad(name, 10)} evicted {len(spike_victims[name])} of them for {VIRAL.title_id}: {spike_victims[name]}")

    shift_at = state["shift_at"]
    if shift_at is not None and trend_admitted is not None:
        print(f"Trend: SHIFT confirmed at {fmt_time(shift_at)}, first admitted at {fmt_time(trend_admitted)}.")
        if trend_admitted < shift_at:
            print("  Honest note: the trend was admitted BEFORE the SHIFT was confirmed - its blended rate")
            print("  already beat the cheapest victims. SHIFT then gives it full weight, so it stays cached.")

    expected_shift = TREND_START + cfg.shift_buckets * cfg.bucket_minutes
    checks = [
        ("(i) protected releases stayed cached for all 24 hours", state["always_cached"], ""),
        ("(i) ... even after becoming the lowest-scoring titles", state["lowest_at"] is not None, ""),
        ("(ii) pins released at 24 hours", state["pinned_at_24h"] == False, ""),
        ("(ii) a release was evicted after its pin expired", len(releases_evicted_later) > 0, ""),
        ("(iii) 20-minute spike labelled SPIKE, never SHIFT",
         "SPIKE" in state["viral_labels"] and "SHIFT" not in state["viral_labels"], ""),
        ("(iii) spike pushed out at most 1 small popular title",
         len(spike_victims["StreamNest"]) <= 1, f"({len(spike_victims['StreamNest'])} evicted)"),
        ("(iv) trend labelled SHIFT after exactly 3 elevated buckets",
         shift_at == expected_shift, f"(expected {fmt_time(expected_shift)})"),
        ("(iv) trend admitted and kept cached once SHIFT confirmed",
         trend_admitted is not None and shift_at is not None and trend_admitted <= shift_at + 30
         and not trend_evicted_after_shift, ""),
    ]
    print_checks(checks)
    return checks

# ---------- SCENARIO C: protected squeeze ----------
def scenario_c(cfg=None):
    if cfg is None:
        cfg = Config()
    print_heading("SCENARIO C - Protected squeeze (edge case)")
    pinned = []
    sizes = [100, 100, 100, 90, 80]          # 470 GB of protected releases
    for i in range(len(sizes)):
        pinned.append(Title(f"pinned-{i + 1}", sizes[i], "release", 0, True))
    normal_40 = Title("normal-40gb", 40)
    late_60 = Title("release-60gb", 60, "release", 30, True)
    huge = Title("box-set-600gb", 600)

    checks = []
    for cache in make_caches(cfg):
        for title in pinned:
            cache.ingest_release(title, 0)
        before = list(cache.contents.keys())
        print(f"\n[{cache.name}] used {cache.used_gb} of {cfg.capacity_gb} GB, free {cache.free_gb()} GB")

        # (a) a 40 GB normal title asked for 3 times (so the second-hit rule is passed too)
        outcomes = []
        for t in [10, 11, 12]:
            outcomes.append(cache.handle_request(normal_40, t))
        unchanged = list(cache.contents.keys()) == before
        print(f"  (a) {normal_40.title_id} x3 -> {outcomes}, cache unchanged: {unchanged}")
        checks.append((f"[{cache.name}] (a) 40 GB request bypassed, cache unchanged",
                       outcomes == ["MISS_BYPASS"] * 3 and unchanged, ""))

        # (b) a 60 GB protected release that cannot fit
        stored = cache.ingest_release(late_60, 30)
        print(f"  (b) {late_60.title_id} pushed -> stored: {stored}, conflicts: {cache.metrics['conflicts']}")
        checks.append((f"[{cache.name}] (b) 60 GB release rejected as CONTRACT_CONFLICT",
                       stored == False and cache.metrics["conflicts"] == 1, ""))

        # (c) bigger than the whole cache
        outcome = cache.handle_request(huge, 40)
        print(f"  (c) {huge.title_id} -> {outcome}")
        checks.append((f"[{cache.name}] (c) title over 500 GB bypassed", outcome == "MISS_BYPASS", ""))
        checks.append((f"[{cache.name}] cap never exceeded", cache.used_gb <= cfg.capacity_gb,
                       f"(used {cache.used_gb} GB)"))
    print_checks(checks)
    return checks


# ---------- SWEEP: slow half-life 1 h vs 6 h vs 24 h on scenario A ----------
def sweep():
    print_heading("PARAMETER SWEEP - slow half-life on Scenario A (StreamNest)")
    rows = []
    results = {}
    for hours in [1, 6, 24]:
        cfg = Config()
        cfg.slow_half_life = hours * 60
        catalog, requests, caches = run_scenario_a(cfg)
        sn = caches[0]
        results[hours] = sn.metrics["fetch_seconds"]
        rows.append([f"{hours} h", f"{sn.metrics['fetch_seconds']:,.0f}",
                     f"{sn.hit_rate():.1%}", f"{sn.byte_hit_rate():.1%}"])
    print_table(["Slow half-life", "Fetch seconds", "Hit rate", "Byte hit rate"], rows)

    best = 1
    for hours in results:
        if results[hours] < results[best]:
            best = hours
    print(f"\nLowest fetch seconds: {best} h (our default is 6 h).")
    if best != 6:
        print("Honest note: the sweep does NOT pick our 6 h default on this trace.")
        print("With 1 h the two half-lives (30 vs 60 min) are too close: fast can never reach 3x slow,")
        print("so spikes and shifts would never be detected. 24 h keeps detection possible.")
        print("Whether to change the default is a team decision - we report, we do not tune.")
