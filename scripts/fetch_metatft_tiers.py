#!/usr/bin/env python3
"""Fetch the public MetaTFT unit tier table and publish a small JS data file.

This collector only visits the public units page. It does not log in, bypass
access controls, or call private endpoints. It intentionally runs at most
once per GitHub Actions schedule (twice daily).
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit, unquote

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
HTML_PATH = ROOT / "index.html"
OUTPUT_PATH = ROOT / "data" / "metatft_tiers.js"
META_URL = "https://www.metatft.com/units?set=TFTSet19&days=3&queue=1100"
VALID_TIERS = {"S", "A", "B", "C", "D"}


def normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.casefold())


def load_project_units() -> list[str]:
    html = HTML_PATH.read_text(encoding="utf-8")
    match = re.search(r"const\s+DATA\s*=\s*(\{.*?\})\s*;\s*\nconst\s+byName", html, re.S)
    if not match:
        raise RuntimeError("index.html에서 DATA.units를 찾지 못했습니다.")
    project_data = json.loads(match.group(1))
    names = [unit["name"] for unit in project_data.get("units", [])]
    if not names:
        raise RuntimeError("index.html의 기물 목록이 비어 있습니다.")
    return names


def numeric(text: str) -> float | None:
    found = re.search(r"-?\d+(?:\.\d+)?", text.replace(",", ""))
    return float(found.group()) if found else None


def extract_popular_items(row: Any, known_names: list[str], page_url: str) -> list[dict[str, str]]:
    """Read item icon labels and image URLs from the public Popular Items cells."""
    try:
        cells = row.locator("th, td")
        count = cells.count()
        if count < 2:
            return []
        # MetaTFT's unit table places Popular Items at the end. Inspect the last
        # two cells to tolerate minor layout changes, but never the unit-name cell.
        start = max(1, count - 2)
        items: list[dict[str, str]] = []
        seen: set[str] = set()
        known = {normalize(name) for name in known_names}
        for cell_index in range(start, count):
            images = cells.nth(cell_index).locator("img")
            for image_index in range(images.count()):
                img = images.nth(image_index)
                try:
                    attrs = img.evaluate("""el => {
                      const p = el.parentElement;
                      const gp = p && p.parentElement;
                      return {
                        alt: el.getAttribute('alt') || '',
                        title: el.getAttribute('title') || '',
                        aria: el.getAttribute('aria-label') || '',
                        dataTitle: el.getAttribute('data-original-title') || el.getAttribute('data-tooltip-content') || '',
                        parentTitle: p ? (p.getAttribute('title') || p.getAttribute('aria-label') || '') : '',
                        grandTitle: gp ? (gp.getAttribute('title') || gp.getAttribute('aria-label') || '') : '',
                        src: el.currentSrc || el.getAttribute('src') || el.getAttribute('data-src') || ''
                      };
                    }""")
                except Exception:
                    continue
                name = next((str(attrs.get(key)).strip() for key in
                             ("alt", "title", "aria", "dataTitle", "parentTitle", "grandTitle")
                             if attrs.get(key) and str(attrs.get(key)).strip()), "")
                src = str(attrs.get("src") or "").strip()
                if not name and src:
                    filename = unquote(Path(urlsplit(src).path).stem)
                    filename = re.sub(r"^TFT_Item_", "", filename, flags=re.I)
                    filename = re.sub(r"\.TFT.*$", "", filename, flags=re.I)
                    name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", filename).replace("_", " ").strip()
                name = re.sub(r"\s+", " ", name)
                if not name or not src or normalize(name) in known:
                    continue
                # Avoid non-item decoration and duplicate responsive image variants.
                key = normalize(name)
                if key in seen or len(name) < 3:
                    continue
                seen.add(key)
                items.append({"name": name, "imageUrl": urljoin(page_url, src)})
                if len(items) >= 5:
                    return items
        return items
    except Exception:
        return []


def parse_row(cells: list[str], known: dict[str, str]) -> tuple[str, dict[str, Any]] | None:
    if len(cells) < 4:
        return None

    # The first cell normally contains the champion's name and icon alt text.
    first = normalize(cells[0])
    name = None
    for key, canonical in sorted(known.items(), key=lambda item: len(item[0]), reverse=True):
        if first == key or first.startswith(key) or key in first:
            name = canonical
            break
    if not name:
        joined = normalize(" ".join(cells[:2]))
        for key, canonical in sorted(known.items(), key=lambda item: len(item[0]), reverse=True):
            if joined == key or joined.startswith(key) or key in joined:
                name = canonical
                break
    if not name:
        return None

    tier = None
    for cell in cells[1:]:
        token = cell.strip().upper()
        token_match = re.match(r"^([SABCD])(?:\s*TIER)?$", token)
        if token_match and token_match.group(1) in VALID_TIERS:
            tier = token_match.group(1)
            break
    if not tier:
        return None

    avg_place = None
    for cell in cells[1:]:
        token = cell.strip().replace(",", "")
        if re.fullmatch(r"[1-6]\.\d{1,2}", token):
            avg_place = float(token)
            break

    percentages = []
    for cell in cells[1:]:
        percentages.extend(float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*%", cell))

    # MetaTFT presents win rate and frequency (pick rate) as percentages.
    win_rate = percentages[0] if percentages else None
    pick_rate = percentages[-1] if len(percentages) >= 2 else None

    game_counts = []
    for cell in cells[1:]:
        token = cell.strip()
        if re.fullmatch(r"\d[\d,]*", token):
            n = int(token.replace(",", ""))
            if n >= 1:
                game_counts.append(n)
        else:
            game_counts.extend(int(x.replace(",", "")) for x in re.findall(r"\b\d{1,3}(?:,\d{3})+\b", token))

    result: dict[str, Any] = {"tier": tier}
    if avg_place is not None:
        result["avgPlace"] = round(avg_place, 3)
    if win_rate is not None:
        result["winRatePercent"] = round(win_rate, 3)
    if pick_rate is not None:
        result["pickRatePercent"] = round(pick_rate, 3)
    if game_counts:
        result["games"] = max(game_counts)
    return name, result


def parse_rows(page: Any, known_names: list[str]) -> dict[str, dict[str, Any]]:
    known = {normalize(name): name for name in known_names}
    found: dict[str, dict[str, Any]] = {}

    rows = page.locator("tr")
    row_count = rows.count()
    for index in range(row_count):
        row = rows.nth(index)
        cells = row.locator("th, td").all()
        if not cells:
            continue
        values = []
        for cell in cells:
            try:
                values.append(" ".join((cell.inner_text(timeout=1500) or "").split()))
            except Exception:
                values.append(" ".join((cell.text_content() or "").split()))
        parsed = parse_row(values, known)
        if parsed:
            name, stats = parsed
            stats["popularItems"] = extract_popular_items(row, known_names, page.url)
            found[name] = stats

    # Fallback for layouts that render the tier list as div/grid rows rather
    # than HTML table rows. The row text is grouped by champion-name anchors.
    if len(found) < 20:
        body = page.locator("body").inner_text(timeout=5000)
        lines = [" ".join(x.split()) for x in body.splitlines() if x.strip()]
        for i, line in enumerate(lines):
            norm_line = normalize(line)
            name = next((canonical for key, canonical in sorted(known.items(), key=lambda item: len(item[0]), reverse=True)
                         if norm_line == key or (key in norm_line and len(norm_line) <= len(key) + 24)), None)
            if not name or name in found:
                continue
            block = lines[i + 1:i + 10]
            tier = next((x.strip().upper() for x in block if x.strip().upper() in VALID_TIERS), None)
            avg_place = next((float(x) for x in block if re.fullmatch(r"[1-6]\.\d{1,2}", x.replace(",", ""))), None)
            if not tier:
                continue
            percentages = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*%", " ".join(block))]
            counts = [int(x.replace(",", "")) for x in re.findall(r"\b\d{1,3}(?:,\d{3})+\b", " ".join(block))]
            stats: dict[str, Any] = {"tier": tier}
            if avg_place is not None:
                stats["avgPlace"] = round(avg_place, 3)
            if percentages:
                stats["winRatePercent"] = round(percentages[0], 3)
            if len(percentages) > 1:
                stats["pickRatePercent"] = round(percentages[-1], 3)
            if counts:
                stats["games"] = max(counts)
            found[name] = stats

    return found


def write_data(payload: dict[str, Any]) -> None:
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, ensure_ascii=False, indent=2)
    output = "// Auto-generated by scripts/fetch_metatft_tiers.py. Do not edit manually.\n"
    output += "window.META_TFT_DATA = " + serialized + ";\n"
    temp_path = OUTPUT_PATH.with_suffix(".js.tmp")
    temp_path.write_text(output, encoding="utf-8")
    temp_path.replace(OUTPUT_PATH)


def main() -> int:
    known_names = load_project_units()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(locale="en-US", user_agent=(
            "Mozilla/5.0 (compatible; TFTDeckLabPersonal/1.0; "
            "+https://github.com/)"
        ))
        try:
            response = page.goto(META_URL, wait_until="domcontentloaded", timeout=60000)
            if response and response.status >= 400:
                raise RuntimeError(f"MetaTFT 페이지 응답 오류: HTTP {response.status}")
            try:
                page.wait_for_function(
                    "document.querySelectorAll('tr').length >= 20",
                    timeout=30000,
                )
            except PlaywrightTimeoutError:
                # A non-table layout may still be ready; inspect body below.
                page.wait_for_timeout(5000)
            rows = parse_rows(page, known_names)
            title = page.title()
            body = page.locator("body").inner_text(timeout=10000)
            current_url = page.url
        finally:
            browser.close()

    if len(rows) < 20:
        raise RuntimeError(
            f"MetaTFT에서 유효한 기물 티어를 20개 미만으로 읽었습니다({len(rows)}개). "
            "잘못된 데이터로 기존 파일을 덮어쓰지 않았습니다."
        )

    tiers = {stats.get("tier") for stats in rows.values()}
    if len(tiers) < 3:
        raise RuntimeError("티어 분포 검증에 실패했습니다. S/A/B/C/D 중 3종 미만만 수집됐습니다.")

    patch_match = re.search(r"(?:Patch|patch)\s*[:：]?\s*(\d+\.\d+[a-z]?)", title + "\n" + body, re.I)
    patch = patch_match.group(1) if patch_match else "MetaTFT 기본 최신 패치"
    payload = {
        "source": "MetaTFT public units tier page",
        "sourceUrl": current_url,
        "set": "TFTSet19",
        "patch": patch,
        "queue": "Ranked",
        "windowDays": 3,
        "updatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "unitCount": len(rows),
        "popularItemUnitCount": sum(1 for stats in rows.values() if stats.get("popularItems")),
        "units": rows,
        "note": "챔피언 티어·공개 통계·MetaTFT Popular Items 아이콘을 수집합니다. 역할별 아이템은 인기 아이템을 역할 성향으로 분류한 참고 추천입니다.",
    }
    write_data(payload)
    item_units = payload["popularItemUnitCount"]
    print(f"MetaTFT data updated: {len(rows)} units; {item_units} units with popular items; patch={patch}; tiers={sorted(tiers)}")
    if item_units < 10:
        print("WARNING: Fewer than 10 unit rows exposed item icon labels. The tier data was saved, but item recommendations may be incomplete; inspect the MetaTFT table markup.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
