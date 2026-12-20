"""Offline scheduling experiment for one voluntary workshop, 3 time slots, at most 2 meetings.
No network, account access, student identifiers or third-party packages.
"""
from __future__ import annotations
import csv
from itertools import combinations
from pathlib import Path
from random import Random
from statistics import mean
import argparse

SLOTS = ("周三晚", "周五下午", "周六上午")
MINIMUM = 10


def load(path):
    masks = []
    with Path(path).open(encoding="utf-8-sig", newline="") as file:
        reader = csv.reader(file)
        if next(reader, []) != list(SLOTS):
            raise ValueError("请保留示例的三个时段列名和顺序。")
        for row in reader:
            if not row:
                continue
            if len(row) != 3 or any(v.strip() not in ("0", "1") for v in row):
                raise ValueError(f"第 {reader.line_num} 行应有三个 0 或 1。")
            masks.append(sum(int(v) << i for i, v in enumerate(row)))
    return masks


def allocate(masks, slots, cap, minimum=MINIMUM):
    """Prefer a person's only compatible slot, then balance flexible respondents."""
    if not slots:
        return ()
    if cap < minimum:
        return None
    groups = [[] for _ in slots]
    flexible = []
    for person, mask in enumerate(masks):
        can_go = [n for n, slot in enumerate(slots) if mask & (1 << slot)]
        if len(can_go) == 1:
            groups[can_go[0]].append(person)
        elif len(can_go) == 2:
            flexible.append(person)
    groups = [g[:cap] for g in groups]
    for person in flexible:
        small = min(groups, key=len)
        if len(small) == cap:
            break
        small.append(person)
    if any(len(g) < minimum for g in groups):
        return None
    return tuple((s, tuple(g)) for s, g in zip(slots, groups))


def count(plan):
    return sum(len(g) for s, g in plan)


def solve(masks, cap=16, saturday=True, minimum=MINIMUM, allowed=7, required=0):
    """Both policies use the same within-plan allocation and minimum size."""
    if not 1 <= minimum or cap < 0:
        raise ValueError("最低开班人数须为正数，座位数不得为负。")
    slots = range(3 if saturday else 2)
    votes = [sum(bool(m & (1 << s)) for m in masks) for s in slots]
    eligible = [s for s in slots if allowed & (1<<s) and votes[s] >= minimum and cap >= minimum]
    order = sorted(eligible, key=lambda s: (-votes[s], s))
    top = tuple(sorted(order[:2]))
    baseline = allocate(masks, top, cap, minimum)
    if baseline is None:
        baseline = allocate(masks, order[:1], cap, minimum) or ()
    best = baseline if all(not required & (1<<s) or s in [x for x,g in baseline] for s in slots) else ()
    for k in (1, 2):
        for selected in combinations(eligible, k):
            if required & ~sum(1<<s for s in selected):
                continue
            plan = allocate(masks, selected, cap, minimum)
            if plan is not None and (count(plan), -len(plan)) > (count(best), -len(best)):
                best = plan
    return baseline, best


def verify(masks, cap, plan, saturday, minimum=MINIMUM):
    seen = set()
    assert len(plan) <= 2 and len({s for s, g in plan}) == len(plan)
    for slot, participants in plan:
        assert 0 <= slot < (3 if saturday else 2)
        assert minimum <= len(participants) <= cap
        for i in participants:
            assert i not in seen and masks[i] & (1 << slot)
            seen.add(i)
    return len(seen)


def independent_oracle(masks, cap, saturday, minimum):
    """Count feasible attendance by reachable seat counts, independent of greedy assignment."""
    best = 0
    for a, b in combinations(range(3 if saturday else 2), 2):
        states = {(0, 0)}
        for m in masks:
            updated = set(states)
            for x, y in states:
                if x < cap and m & (1 << a):
                    updated.add((x + 1, y))
                if y < cap and m & (1 << b):
                    updated.add((x, y + 1))
            states = updated
        best = max(best, max(x+y for x,y in states if (not x or x >= minimum) and (not y or y >= minimum)))
    return best


def checks():
    rng = Random(20261216)
    for _ in range(300):
        masks = [rng.randrange(8) for _ in range(rng.randint(0, 36))]
        cap = rng.randint(0, 20)
        saturday = rng.choice([True,False])
        minimum = rng.randint(1, 10)
        base, best = solve(masks, cap, saturday, minimum)
        assert verify(masks, cap, base, saturday, minimum) <= verify(masks, cap, best, saturday, minimum)
        assert count(best) == independent_oracle(masks, cap, saturday, minimum)
    print("300 组随机边界与独立算法比对通过。")
    rng = Random(20261216)
    diff = []
    for _ in range(1000):
        masks = [rng.randint(1, 7) for _ in range(28)]
        base, best = solve(masks)
        for plan in (base, best):
            verify(masks, 16, plan, True)
        diff.append(count(best) - count(base))
    print("1000 组合成意向，每组 28 人，每人等概率选择 7 种非空时段组合之一。")
    print(f"有改善 {sum(d>0 for d in diff)} 组，持平 {diff.count(0)} 组，平均增加 {mean(diff):.3f} 人。")
    print("仅检验三时段、最多两场的计算。不能推断真实出席率或学校效果。")


def describe(label, plan):
    detail = "、".join(f"{SLOTS[s]} {len(g)} 人" for s, g in plan) or "无可行场次"
    print(f"{label}　{detail}，合计可安排 {count(plan)} 人。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", type=Path, default=Path(__file__).with_name("workshop_sample.csv"))
    parser.add_argument("--seats", type=int, default=16)
    parser.add_argument("--no-saturday", action="store_true")
    parser.add_argument("--check", action="store_true")
    opts = parser.parse_args()
    values = load(opts.csv)
    baseline, proposal = solve(values, opts.seats, not opts.no_saturday)
    for candidate in (baseline, proposal):
        verify(values, opts.seats, candidate, not opts.no_saturday)
    print(f"意向 {len(values)} 人，每场至少 {MINIMUM} 人，上限 {opts.seats} 人，最多两场。")
    describe("按票数选时段", baseline)
    describe("按不同学生人数选时段", proposal)
    if opts.check:
        checks()
