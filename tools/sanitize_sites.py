#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""清洗公开模板的 sites.json：剔除"作者本机路径"探测项，使模板通用。

用法: python tools\\sanitize_sites.py <sites.json路径>

剔除规则：detect 候选里包含 "aitoolwork" 或以 "D:\\" 开头的本机路径。
本地开发仍用完整 sites.json（含本机路径，探测更直接）；推 GitHub 时调用本脚本清洗。
"""
import json
import sys


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    p = sys.argv[1]
    with open(p, encoding="utf-8") as f:
        sites = json.load(f)
    removed = []
    for s in sites:
        det = s.get("detect") or []
        keep = []
        for x in det:
            if "aitoolwork" in x or x.startswith("D:\\"):
                removed.append(x)
            else:
                keep.append(x)
        s["detect"] = keep
    with open(p, "w", encoding="utf-8") as f:
        json.dump(sites, f, ensure_ascii=False, indent=2)
    for x in removed:
        print("  removed detect:", x)
    print("sanitized:", p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
