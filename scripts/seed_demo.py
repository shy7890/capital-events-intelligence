"""一键合成演示数据种子：为本地 Demo 与截图填充完全虚构的研究数据。

- 全部公司、代码、公告、行情与股东数据均为合成占位内容，不对应真实发行人。
- 代码使用 999xxx 段（非真实 A 股代码段），链接统一指向 example.com。
- 幂等：重复运行先清除旧演示数据再写入，不触碰任何非演示数据。
- 不访问网络。用法：uv run python scripts/init_db.py && uv run python scripts/seed_demo.py
"""

from __future__ import annotations

import json
import random
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from zhuang_monitor import db  # noqa: E402
from zhuang_monitor.config import settings  # noqa: E402

DEMO_CODES = ("999001", "999002", "999003")
TODAY = date.today()


def _d(days_ago: int) -> str:
    return (TODAY - timedelta(days=days_ago)).isoformat()


def _now() -> str:
    return TODAY.isoformat() + "T08:00:00"


STOCKS = [
    # code, name, board, circ_mv(亿元), event_type, grade, pool_status, resonance
    ("999001", "示例能源", "深市主板", 42.5, "控制权变更", "S", "重点跟踪", 5),
    ("999002", "示例材料", "创业板", 28.0, "定增", "A", "观察中", 3),
    ("999003", "示例智造", "科创板", 65.0, "重大重组", "S", "催化兑现中", 4),
]

# 每家公司的公告与事件节点：(days_ago, 标题, 节点类型或 None)
ANNOUNCEMENTS = {
    "999001": [
        (120, "关于筹划公司控制权变更事项的提示性公告", "筹划"),
        (95, "关于控股股东签署股份转让意向协议的公告", "方案披露"),
        (60, "关于收到证券交易所问询函的公告", "问询"),
        (30, "关于控制权变更事项进展的公告", None),
    ],
    "999002": [
        (80, "关于向特定对象发行股票预案的公告", "筹划"),
        (55, "关于向特定对象发行股票申请获得受理的公告", "受理"),
        (20, "关于向特定对象发行股票审核问询函回复的公告", "问询"),
    ],
    "999003": [
        (150, "关于筹划重大资产重组的停牌公告", "筹划"),
        (110, "关于发行股份购买资产预案的公告", "方案披露"),
        (70, "关于重大资产重组申请获得受理的公告", "受理"),
        (25, "关于重大资产重组审核获得通过的公告", "过会"),
    ],
}


def _clear_demo(conn) -> None:
    codes = ",".join("?" for _ in DEMO_CODES)
    event_ids = [
        r["id"] for r in conn.execute(
            f"SELECT id FROM event WHERE code IN ({codes})", DEMO_CODES
        ).fetchall()
    ]
    if event_ids:
        marks = ",".join("?" for _ in event_ids)
        conn.execute(f"DELETE FROM flow_node WHERE event_id IN ({marks})", event_ids)
        conn.execute(f"DELETE FROM pool_entry WHERE event_id IN ({marks})", event_ids)
    conn.execute(f"DELETE FROM event WHERE code IN ({codes})", DEMO_CODES)
    conn.execute(f"DELETE FROM pool_entry WHERE code IN ({codes})", DEMO_CODES)
    conn.execute(f"DELETE FROM announcement WHERE code IN ({codes})", DEMO_CODES)
    conn.execute(f"DELETE FROM kline_daily WHERE code IN ({codes})", DEMO_CODES)
    conn.execute(f"DELETE FROM holder_num WHERE code IN ({codes})", DEMO_CODES)
    conn.execute(f"DELETE FROM watch_note WHERE code IN ({codes})", DEMO_CODES)
    conn.execute(f"DELETE FROM stock_rating WHERE code IN ({codes})", DEMO_CODES)
    conn.execute(f"DELETE FROM stock WHERE code IN ({codes})", DEMO_CODES)


def _seed_kline(conn, code: str, rng: random.Random, start_price: float) -> None:
    price = start_price
    for i in range(190, -1, -1):
        day = TODAY - timedelta(days=i)
        if day.weekday() >= 5:  # 跳过周末，模拟交易日
            continue
        drift = rng.uniform(-0.028, 0.032)
        open_p = round(price * (1 + rng.uniform(-0.01, 0.01)), 2)
        close = round(max(1.0, price * (1 + drift)), 2)
        high = round(max(open_p, close) * (1 + rng.uniform(0, 0.015)), 2)
        low = round(min(open_p, close) * (1 - rng.uniform(0, 0.015)), 2)
        volume = round(rng.uniform(3e6, 1.2e7))
        amount = round(volume * close, 2)
        conn.execute(
            "INSERT INTO kline_daily (code, trade_date, open, high, low, close, "
            "volume, amount, turnover, adj_factor, source) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (code, day.isoformat(), open_p, high, low, close, volume, amount,
             round(rng.uniform(0.5, 4.0), 2), 1.0, "demo"),
        )
        price = close


def main() -> int:
    rng = random.Random(20261205)
    with db.connect() as conn:
        db.init_schema(conn)
        _clear_demo(conn)
        for code, name, board, circ_mv, event_type, grade, pool_status, resonance in STOCKS:
            conn.execute(
                "INSERT INTO stock (code, name, board, list_date, is_st, total_mv, circ_mv, updated_at) "
                "VALUES (?,?,?,?,0,?,?,?)",
                (code, name, board, _d(1500), round(circ_mv * 1.4, 1), circ_mv, _now()),
            )
            ann_ids: list[int] = []
            for days_ago, title, _node in ANNOUNCEMENTS[code]:
                cur = conn.execute(
                    "INSERT INTO announcement (code, pub_date, title, pdf_url, category, source, fetched_at) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (code, _d(days_ago), title,
                     f"https://example.com/disclosure/{code}/{days_ago}",
                     "demo", "demo", _now()),
                )
                ann_ids.append(cur.lastrowid)
            start_days = ANNOUNCEMENTS[code][0][0]
            cur = conn.execute(
                "INSERT INTO event (code, event_type, grade, start_date, status, "
                "first_announcement_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                (code, event_type, grade, _d(start_days), "进行中", ann_ids[0], _now(), _now()),
            )
            event_id = cur.lastrowid
            for (days_ago, title, node), ann_id in zip(ANNOUNCEMENTS[code], ann_ids):
                if node is None:
                    continue
                conn.execute(
                    "INSERT INTO flow_node (event_id, node_type, node_date, announcement_id, remark, created_at) "
                    "VALUES (?,?,?,?,?,?)",
                    (event_id, node, _d(days_ago), ann_id, "合成演示节点", _now()),
                )
            conn.execute(
                "INSERT INTO pool_entry (code, event_id, status, grade, entered_at, "
                "resonance_count, exit_signals, note, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (code, event_id, pool_status, grade, _d(start_days), resonance,
                 json.dumps([], ensure_ascii=False), "合成演示数据，非真实标的", _now()),
            )
            _seed_kline(conn, code, rng, start_price=rng.uniform(8, 30))
            holders = 24000
            for q in range(4, -1, -1):
                holders = int(holders * rng.uniform(0.88, 0.99))
                conn.execute(
                    "INSERT INTO holder_num (code, disclose_date, holder_num, pct_change, avg_hold, total_mv, source) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (code, _d(q * 90), holders, round(rng.uniform(-12, -1), 2),
                     None, None, "demo"),
                )
        conn.commit()
    print(f"OK: 合成演示数据已写入 {settings.db_path}")
    print(f"   {len(DEMO_CODES)} 只虚构标的（{'/'.join(DEMO_CODES)}），公告、事件节点、K 线与股东户数均为占位内容。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
