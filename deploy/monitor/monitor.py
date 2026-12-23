"""Daily report and hourly alerts, sent to a Feishu group bot. Standard library only.

Usage on the server, as root: monitor.py daily|hourly|test [--print]
Thresholds live in sites/<domain>.json under "monitor". --print shows messages instead of sending.
"""
import base64
import datetime as dt
import glob
import hashlib
import hmac
import json
import os
import re
import sys
import time
import urllib.request

ROOT = "/opt/analytics"
SITE = "video2mp4.com"
COOLDOWN = dt.timedelta(hours=6)
BACKUP_MAX_AGE = dt.timedelta(hours=25)


def http_json(url, body, headers=None):
    request = urllib.request.Request(
        url,
        json.dumps(body).encode(),
        {"Content-Type": "application/json", "User-Agent": "analytics-monitor", **(headers or {})},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


def read_env(path):
    with open(path) as file:
        return dict(line.strip().split("=", 1) for line in file if "=" in line)


def clean(value):
    """Event values come from a public endpoint, so keep only plain characters."""
    return re.sub(r"[^\w .,:/%+-]", "", str(value))[:40]


def rate(counts, rule):
    total = sum(counts.get(name, {}).get("events", 0) for name in rule["total"])
    bad = counts.get(rule["bad"], {}).get("events", 0)
    return (bad / total if total else 0), total


def rate_alerts(counts, spec):
    alerts = []
    for rule in spec["rates"]:
        value, total = rate(counts, rule)
        if rule["hourly"] and total >= spec["min_sample"] and value > rule["max"]:
            text = (
                f"**{rule['label']} {value:.0%}**，超过 {rule['max']:.0%}"
                f"（最近 {spec['rate_window_hours']} 小时，{total} 次）"
            )
            alerts.append((f"rate:{rule['key']}", text))
    return alerts


def backup_alerts(directory, now):
    names = [path.split("/")[-2] for path in glob.glob(f"{directory}/*/complete")]
    if not names:
        return [("backup", "**没有可用的数据库备份**")]
    newest = dt.datetime.strptime(max(names), "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.timezone.utc)
    if now - newest > BACKUP_MAX_AGE:
        hours = (now - newest).total_seconds() / 3600
        return [("backup", f"**备份已停止**：最近一次成功备份在 {hours:.0f} 小时前")]
    return []


def due(alerts, state, now):
    return [
        (key, text)
        for key, text in alerts
        if key not in state or now - dt.datetime.fromisoformat(state[key]) >= COOLDOWN
    ]


def change(current, before):
    return f"{(current - before) / before:+.0%}" if before else ""


def compared(current, **earlier):
    """E.g. "（比前一天 +50%）"; empty when there is nothing to compare with."""
    parts = [f"比{label} {change(current, old)}" for label, old in earlier.items() if old]
    return f"（{'，'.join(parts)}）" if parts else ""


def daily_text(data, spec):
    lines = ["**流量**"]
    for index, label in enumerate(("访客", "浏览量")):
        now, previous, week = (data["traffic"][k][index] for k in ("now", "previous", "week"))
        lines.append(f"{label} {now}{compared(now, 前一天=previous, 上周同日=week)}")
    for label, rows in (("来源", data["sources"]), ("国家", data["countries"])):
        lines.append(f"{label}：" + ("、".join(f"{clean(n)} {v}" for n, v in rows) or "无"))

    lines += ["", "**漏斗（人数）**"]
    first = before = None
    for name, label in spec["funnel"]:
        people = data["now"].get(name, {}).get("visitors", 0)
        old = data["previous"].get(name, {}).get("visitors", 0)
        share = f"，占第一步 {people / first:.0%}" if before is not None and first else ""
        lines.append(f"{label} {people}{share}{compared(people, 前一天=old)}")
        first = people if before is None else first
        before = people

    lines += ["", "**失败率**"]
    for rule in spec["rates"]:
        value, total = rate(data["now"], rule)
        high = total >= spec["min_sample"] and value > rule["max"]
        lines.append(f"{'⚠️ ' if high else ''}{rule['label']} {value:.0%}（{total} 次）")

    lines += ["", "**问题排行（影响人数）**"]
    ranked = []
    for name, label, _ in spec["problems"]:
        rows = data["problems"][name]
        lines.append(f"{label}：" + ("、".join(f"{clean(n)} {v}" for n, v in rows[:5]) or "无"))
        ranked += [(people, label, value) for value, people in rows]
    ranked.sort(key=lambda row: -row[0])
    lines += ["", "**建议关注**"]
    lines += [
        f"{i}. {label}：{clean(value)}，影响 {people} 人"
        for i, (people, label, value) in enumerate(ranked[:3], 1)
    ] or ["暂无"]
    return "\n".join(lines)


def make_fetch(key, base):
    def fetch(start, end, metrics, dimensions=(), goal=None, limit=100):
        body = {
            "site_id": SITE,
            "metrics": metrics,
            "date_range": [t.strftime("%Y-%m-%dT%H:%M:%SZ") for t in (start, end)],
            "dimensions": list(dimensions),
            "pagination": {"limit": limit},
        }
        if goal:
            body["filters"] = [["is", "event:goal", [goal]]]
        return http_json(f"{base}/api/v2/query", body, {"Authorization": f"Bearer {key}"})["results"]

    return fetch


def goal_counts(fetch, start, end):
    rows = fetch(start, end, ["events", "visitors"], ["event:goal"])
    return {
        row["dimensions"][0]: dict(zip(("events", "visitors"), row["metrics"])) for row in rows
    }


def collect_daily(fetch, spec, now):
    day = dt.timedelta(days=1)
    windows = {"now": now, "previous": now - day, "week": now - 7 * day}
    data = {name: goal_counts(fetch, end - day, end) for name, end in windows.items()}
    data["traffic"] = {}
    for name, end in windows.items():
        rows = fetch(end - day, end, ["visitors", "pageviews"])
        data["traffic"][name] = tuple(rows[0]["metrics"]) if rows else (0, 0)

    def top(dimensions, goal=None, limit=5):
        rows = fetch(now - day, now, ["visitors"], dimensions, goal, limit)
        return [(" / ".join(map(str, row["dimensions"])), row["metrics"][0]) for row in rows]

    data["sources"] = top(["visit:source"])
    data["countries"] = top(["visit:country_name"])
    data["problems"] = {
        name: top([f"event:props:{prop}" for prop in props], name)
        for name, _, props in spec["problems"]
    }
    return data


def daily(fetch, send, spec, _root, now):
    send(f"{SITE} 日报（最近 24 小时）", daily_text(collect_daily(fetch, spec, now), spec))


def hourly(fetch, send, spec, root, now):
    alerts = backup_alerts(f"{root}/backups", now)
    try:
        window = dt.timedelta(hours=spec["silent_hours"])
        rows = fetch(now - window, now, ["events"])
        if not rows or not rows[0]["metrics"][0]:
            alerts.append(("silent", f"**数据中断**：连续 {spec['silent_hours']} 小时没有任何事件"))
        window = dt.timedelta(hours=spec["rate_window_hours"])
        alerts += rate_alerts(goal_counts(fetch, now - window, now), spec)
    except Exception as error:  # any failure here means the stats cannot be read
        alerts.append(("down", f"**统计服务异常**：读取数据失败（{type(error).__name__}）"))

    path = f"{root}/monitor-state.json"
    state = {}
    if os.path.exists(path):
        with open(path) as file:
            state = json.load(file)
    new = due(alerts, state, now)
    if not new:
        return
    send(f"{SITE} 告警", "\n".join(text for _, text in new))
    # Saved only after a successful send, so a failed one is tried again next hour.
    state.update({key: now.isoformat() for key, _ in new})
    with open(path + ".tmp", "w") as file:
        json.dump(state, file)
    os.replace(path + ".tmp", path)


def sign(timestamp, secret):
    digest = hmac.new(f"{timestamp}\n{secret}".encode(), b"", hashlib.sha256).digest()
    return base64.b64encode(digest).decode()


def feishu_sender(config):
    def send(title, text):
        timestamp = str(int(time.time()))
        color = "red" if "告警" in title else "blue"
        reply = http_json(
            config["FEISHU_WEBHOOK"],
            {
                "timestamp": timestamp,
                "sign": sign(timestamp, config["FEISHU_SECRET"]),
                "msg_type": "interactive",
                "card": {
                    "header": {"title": {"tag": "plain_text", "content": title}, "template": color},
                    "elements": [{"tag": "div", "text": {"tag": "lark_md", "content": text}}],
                },
            },
        )
        if reply.get("code") != 0:
            raise RuntimeError(f"Feishu refused the message: {reply.get('code')} {reply.get('msg')}")

    return send


def main():
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command not in ("daily", "hourly", "test"):
        sys.exit(__doc__)
    if "--print" in sys.argv:
        send = lambda title, text: print(f"# {title}\n{text}")
    else:
        send = feishu_sender(read_env(f"{ROOT}/feishu.env"))
    if command == "test":
        send(f"{SITE} 监控已接通", "日报每天 9:00 发送，异常每小时检查一次。")
        return
    with open(f"{ROOT}/sites/{SITE}.json") as file:
        spec = json.load(file)["monitor"]
    with open(f"{ROOT}/admin.json") as file:
        key = json.load(file)["api_key"]
    fetch = make_fetch(key, read_env(f"{ROOT}/app.env")["BASE_URL"])
    now = dt.datetime.now(dt.timezone.utc)
    {"daily": daily, "hourly": hourly}[command](fetch, send, spec, ROOT, now)


if __name__ == "__main__":
    main()
