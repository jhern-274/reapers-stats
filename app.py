
import base64
import json
import math
import re
from datetime import date
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
from streamlit_sortables import sort_items

# ── Paths & constants ─────────────────────────────────────────────────────────

DATA_DIR    = Path(__file__).parent / "data"
CONFIG_FILE = DATA_DIR / "config.json"
PHOTO_FILE  = Path(__file__).parent / "assets" / "team_photo.jpg"
LOGO_FILE   = Path(__file__).parent / "assets" / "logo.png"
PHOTOS_DIR  = Path(__file__).parent / "assets" / "photos"
PLAYERS_DIR = Path(__file__).parent / "assets" / "players"
CAPTIONS_FILE = PHOTOS_DIR / "captions.json"

_LEG_ROSTER = DATA_DIR / "roster.json"
_LEG_GAMES  = DATA_DIR / "games.json"

def _roster_file(tid: str) -> Path:
    return DATA_DIR / f"{tid}_roster.json"

def _games_file(tid: str) -> Path:
    return DATA_DIR / f"{tid}_games.json"

OUTCOME_DISPLAY = {
    "1B":     "Single (1B)",
    "2B":     "Double (2B)",
    "3B":     "Triple (3B)",
    "HR_OTF": "Home Run – Over the Fence",
    "HR_ITP": "Home Run – Inside the Park",
    "BB":     "Walk (BB)",
    "K":      "Strikeout (K)",
    "OUT":    "Out",
    "FC":     "Fielder's Choice",
    "E":      "Reached on Error",
    "DP":     "Double Play (2 outs)",
    "SF":     "Sacrifice Fly",
    "TP":     "Triple Play (3 outs)",
}
HIT_CODES = {"1B", "2B", "3B", "HR_OTF", "HR_ITP"}
OUT_WEIGHTS = {"OUT": 1, "K": 1, "SF": 1, "DP": 2, "TP": 3}  # outs recorded per outcome
OUTCOME_BASES = {
    "1B": 1, "2B": 2, "3B": 3, "HR_OTF": 4, "HR_ITP": 4,
    "BB": 1, "E": 1, "FC": 1,
    "SF": 0, "OUT": 0, "K": 0, "DP": 0, "TP": 0,
}

def _alt_theme(chart, dark: bool):
    """Apply consistent light/dark styling to any Altair chart."""
    lc = "#cccccc" if dark else "#444444"
    gc = "rgba(255,255,255,0.08)" if dark else "rgba(0,0,0,0.07)"
    dc = "rgba(255,255,255,0.15)" if dark else "rgba(0,0,0,0.15)"
    return (
        chart
        .configure_view(strokeWidth=0, fill="transparent")
        .configure_axis(gridColor=gc, domainColor=dc, labelColor=lc, titleColor=lc)
        .configure_legend(labelColor=lc, titleColor=lc)
    )


def _credit_rbi(pas: list, runner_pa_num: int,
                new_driver: str, old_driven_by_pa_num) -> "int | None":
    """
    Adjust RBI on driver PAs when a runner's driven_in_by is set, changed, or cleared.
    Removes 1 from old driver's PA (if any), adds 1 to new driver's earliest PA
    that has pa_num > runner_pa_num (they batted after runner reached base).
    Returns the new driven_by_pa_num to store on the runner PA, or None.
    """
    if old_driven_by_pa_num is not None:
        old_pa = next((p for p in pas if p.get("pa_num") == old_driven_by_pa_num), None)
        if old_pa:
            old_pa["rbi"] = max(0, old_pa.get("rbi", 0) - 1)
    if new_driver and new_driver != "Error — no RBI":
        eligible = sorted(
            [p for p in pas if p.get("player") == new_driver
             and p.get("pa_num", 0) > runner_pa_num],
            key=lambda p: p["pa_num"],
        )
        if eligible:
            eligible[0]["rbi"] = eligible[0].get("rbi", 0) + 1
            return eligible[0]["pa_num"]
    return None


def _chip_label(oc: str, rbi: int) -> str:
    if oc == "1B":
        if rbi >= 2: return f"{rbi} RBI Single"
        if rbi == 1: return "RBI Single"
        return "Single"
    if oc == "2B":
        if rbi >= 2: return f"{rbi} RBI Double"
        if rbi == 1: return "RBI Double"
        return "Double"
    if oc == "3B":
        if rbi >= 2: return f"{rbi} RBI Triple"
        if rbi == 1: return "RBI Triple"
        return "Triple"
    if oc == "HR_OTF":
        if rbi == 4: return "Grand Slam"
        if rbi == 3: return "3 Run HR"
        if rbi == 2: return "2 Run HR"
        return "Solo HR"
    if oc == "HR_ITP":
        if rbi == 4: return "ITP Slam"
        if rbi == 3: return "ITP 3 Run"
        if rbi == 2: return "ITP 2 Run"
        return "ITP Solo"
    return {"BB": "Walk", "E": "Error", "SF": "Sac Fly",
            "OUT": "Out", "K": "K", "DP": "DP", "TP": "TP", "FC": "FC"}.get(oc, oc)

# ── Page config ───────────────────────────────────────────────────────────────

st.set_page_config(page_title="Reapers Stats", page_icon="💀", layout="wide")

# ── CSS ───────────────────────────────────────────────────────────────────────

CSS = """
<style>
.hero {
  padding: 28px 32px; border-radius: 16px;
  background: linear-gradient(180deg, #2a3042 0%, #272d3d 100%);
  color: #fff; margin-bottom: 8px;
  box-shadow: 0 2px 14px rgba(0,0,0,0.25); border: 1px solid rgba(255,255,255,0.07); text-align: center;
}
.hero-logo { max-height: 130px; max-width: 100%; margin: 0 auto 4px; display: block; }
.hero h1 { font-size: 44px; margin: 0; font-weight: 800; letter-spacing: -1px; }
.hero .sub { opacity: 0.8; font-size: 15px; margin-top: 8px; }
.hero .badges { margin-top: 14px; display: flex; justify-content: center; gap: 8px; flex-wrap: wrap; }
.badge {
  display: inline-block; padding: 5px 14px;
  background: rgba(232,120,159,0.18); color: #f0a0bc;
  border: 1px solid rgba(232,120,159,0.45);
  border-radius: 999px; font-weight: 700; font-size: 13px;
}
.badge.green { background: rgba(80,200,120,0.18); color: #8ee8a8; border-color: rgba(80,200,120,0.4); }
.badge.red   { background: rgba(220,80,80,0.18);  color: #ff8a8a; border-color: rgba(220,80,80,0.4); }

.kpi-grid {
  display: grid; grid-template-columns: repeat(5, 1fr);
  gap: 10px; margin: 8px 0 20px 0;
}
.kpi-card {
  border: 1px solid rgba(255,255,255,0.09); border-radius: 10px;
  padding: 14px 16px; background: rgba(255,255,255,0.03);
}
.kpi-card .label { font-size: 11px; opacity: 0.65; text-transform: uppercase; letter-spacing: 0.6px; font-weight: 700; }
.kpi-card .value { font-variant-numeric: tabular-nums; font-size: 26px; font-weight: 800; margin-top: 4px; line-height: 1.1; }
.kpi-card .hint  { font-size: 11px; opacity: 0.55; margin-top: 4px; }
.kpi-card .value.win  { color: #8ee8a8; }
.kpi-card .value.loss { color: #ff8a8a; }

.leader-card {
  border: 1px solid rgba(255,255,255,0.09); border-radius: 12px;
  padding: 16px 18px; background: rgba(255,255,255,0.03); height: 100%;
}
.leader-card h4 { margin: 0 0 12px 0; font-size: 12px; letter-spacing: 1px; text-transform: uppercase; opacity: 0.65; font-weight: 700; }
.leader-row { display: flex; justify-content: space-between; align-items: baseline; padding: 5px 0; font-size: 15px; }
.leader-row .rank { display: inline-block; width: 22px; text-align: center; font-weight: 800; margin-right: 8px; }
.leader-row.r1 .rank { color: #e8789f; }
.leader-row.r2 .rank { color: #f0a0bc; }
.leader-row.r3 .rank { color: #f6c1d4; }
.leader-row .name { flex: 1; font-weight: 500; }
.leader-row .val  { font-family: ui-monospace, "SF Mono", Consolas, monospace; opacity: 0.95; font-weight: 600; }

.recap {
  border-left: 4px solid #e8789f; background: rgba(232,120,159,0.07);
  padding: 14px 18px; border-radius: 6px; margin: 8px 0 20px 0;
}
.recap .title { font-size: 13px; opacity: 0.7; text-transform: uppercase; letter-spacing: 1px; }
.recap .score { font-size: 22px; font-weight: 800; margin: 4px 0; }

.avatar { width: 150px; height: 150px; border-radius: 50%; object-fit: cover; display: block;
  border: 3px solid rgba(232,120,159,0.55); }
.avatar.ph { display: flex; align-items: center; justify-content: center; font-size: 48px; font-weight: 800;
  background: rgba(232,120,159,0.15); color: #f0a0bc; }
/* Player card: two-sided, tap/click to flip. A hidden checkbox holds the flipped state (no JS needed). */
.pcard-wrap { display: flex; flex-direction: column; align-items: center; margin: 6px 0 18px; }
.pcard-toggle { position: absolute; opacity: 0; pointer-events: none; }
.pcard { width: 300px; max-width: 100%; aspect-ratio: 5 / 7; perspective: 1200px; cursor: pointer;
  display: block; -webkit-tap-highlight-color: transparent; }
.pcard-inner { position: relative; width: 100%; height: 100%; transition: transform 0.6s cubic-bezier(.2,.7,.2,1);
  transform-style: preserve-3d; }
.pcard-toggle:checked + .pcard .pcard-inner { transform: rotateY(180deg); }
.pcard-toggle:focus-visible + .pcard .pcard-inner { outline: 2px solid #e8789f; outline-offset: 4px; border-radius: 18px; }
.pcard-face { position: absolute; inset: 0; border-radius: 18px; overflow: hidden; color: #f3f0f6;
  -webkit-backface-visibility: hidden; backface-visibility: hidden;
  background: linear-gradient(160deg, #3a2747 0%, #1e2330 55%, #2b1d2f 100%);
  border: 3px solid #e8789f; box-shadow: 0 10px 30px rgba(0,0,0,0.35), inset 0 0 0 5px rgba(255,255,255,0.06); }
.pcard-front .photo { position: absolute; inset: 10px 10px 92px 10px; border-radius: 12px;
  background: #272d3d center 30% / cover no-repeat; border: 1px solid rgba(255,255,255,0.12); }
.pcard-front .photo.ph { display: flex; align-items: center; justify-content: center;
  font-size: 92px; font-weight: 800; color: #f0a0bc; background: rgba(232,120,159,0.12); }
.pcard-front .logo { position: absolute; top: 18px; right: 18px; height: 34px; max-width: 90px; object-fit: contain;
  filter: drop-shadow(0 2px 4px rgba(0,0,0,0.6)); }
.pcard-front .plate { position: absolute; left: 10px; right: 10px; bottom: 10px; height: 74px; border-radius: 12px;
  background: linear-gradient(90deg, #e8789f, #b45f9a); color: #fff; padding: 9px 14px; box-sizing: border-box; }
.pcard-front .plate.has-num { display: flex; align-items: center; gap: 10px; }
.pcard-front .plate .who { flex: 1; min-width: 0; }
.pcard-front .num { font-size: 40px; font-weight: 900; line-height: 1; letter-spacing: -1px;
  font-variant-numeric: tabular-nums; text-shadow: 0 2px 6px rgba(0,0,0,0.25); }
.pcard-front .num small { font-size: 20px; font-weight: 800; opacity: 0.8; margin-right: 1px; vertical-align: 12px; }
.pcard-front .name { font-size: 24px; font-weight: 800; line-height: 1.1; letter-spacing: -0.3px;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.pcard-front .meta { font-size: 11px; font-weight: 700; letter-spacing: 1.2px; text-transform: uppercase;
  opacity: 0.92; margin-top: 5px; }
.pcard-back { transform: rotateY(180deg); padding: 14px 14px 10px; box-sizing: border-box;
  display: flex; flex-direction: column; }
.pcard-back > * { flex-shrink: 0; }
.pcard-back .hd { display: flex; justify-content: space-between; align-items: baseline;
  border-bottom: 2px solid #e8789f; padding-bottom: 6px; }
.pcard-back .hd .name { font-size: 19px; font-weight: 800; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.pcard-back .hd .pos { font-size: 11px; font-weight: 700; letter-spacing: 1px; color: #f0a0bc; margin-left: 8px; }
.pcard-back .scope { font-size: 10px; letter-spacing: 1px; text-transform: uppercase; opacity: 0.6; margin: 5px 0 7px;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.pcard-back .grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 5px; }
.pcard-back .cell { background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.08); border-radius: 8px;
  padding: 3px 3px 4px; text-align: center; }
.pcard-back .cell .k { font-size: 9.5px; font-weight: 700; letter-spacing: 0.8px; opacity: 0.6; text-transform: uppercase; }
.pcard-back .cell .v { font-size: 17px; font-weight: 800; font-variant-numeric: tabular-nums; line-height: 1.15; }
.pcard-back .cell.hi .v { color: #f0a0bc; }
.pcard-back .cell .r { font-size: 9px; font-weight: 600; opacity: 0.7; white-space: nowrap; }
.pcard-back .cell .r.top { color: #f0a0bc; opacity: 1; }
.pcard-back .foot { margin-top: auto; padding-top: 6px; font-size: 10.5px; line-height: 1.4; }
.pcard-back .foot b { color: #f0a0bc; }
.trophy-sum { display: flex; gap: 10px; flex-wrap: wrap; margin: 4px 0 12px; }
.trophy-sum .pill { padding: 6px 14px; border-radius: 999px; font-weight: 800; font-size: 15px;
  background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.1); }
.trophy-t { font-size: 12px; text-transform: uppercase; letter-spacing: 1px; opacity: 0.65; font-weight: 700;
  margin: 14px 0 6px; }
.trophy-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px; }
.trophy { border-radius: 12px; padding: 12px 12px 10px; text-align: center; background: rgba(255,255,255,0.03);
  border: 1px solid rgba(255,255,255,0.09); border-top: 3px solid var(--medal); }
.trophy.p1 { --medal: #f5c451; background: linear-gradient(180deg, rgba(245,196,81,0.13), rgba(255,255,255,0.02)); }
.trophy.p2 { --medal: #c9d1dc; background: linear-gradient(180deg, rgba(201,209,220,0.11), rgba(255,255,255,0.02)); }
.trophy.p3 { --medal: #d39064; background: linear-gradient(180deg, rgba(211,144,100,0.12), rgba(255,255,255,0.02)); }
.trophy .m { font-size: 34px; line-height: 1.1; }
.trophy .ti { font-size: 13px; font-weight: 700; margin-top: 4px; line-height: 1.25; }
.trophy .v { font-size: 20px; font-weight: 800; font-variant-numeric: tabular-nums; margin-top: 2px; color: var(--medal); }
.award-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 12px; }
.award-card { border: 1px solid rgba(255,255,255,0.09); border-radius: 12px; padding: 12px 14px;
  background: rgba(255,255,255,0.03); }
.award-card h4 { margin: 0 0 8px; font-size: 12px; letter-spacing: 1px; text-transform: uppercase; opacity: 0.65; font-weight: 700; }
.award-row { display: flex; align-items: baseline; gap: 8px; padding: 4px 0; font-size: 14px; }
.award-row .md { width: 22px; text-align: center; }
.award-row .nm { flex: 1; font-weight: 600; }
.award-row .vl { font-variant-numeric: tabular-nums; font-weight: 700; opacity: 0.9; }
.opp-games { margin: 2px 0 14px; }
.opp-game { display: flex; gap: 10px; align-items: flex-start; padding: 8px 4px;
  border-bottom: 1px solid rgba(255,255,255,0.07); }
.opp-game .res { width: 22px; flex: 0 0 22px; font-weight: 800; font-size: 15px; }
.opp-game .res.W { color: #8ee8a8; } .opp-game .res.L { color: #ff8a8a; }
.opp-game .top { font-weight: 700; font-size: 15px; font-variant-numeric: tabular-nums; }
.opp-game .sub { font-size: 12px; opacity: 0.65; margin-top: 2px; line-height: 1.35; }
.sum-wrap { overflow-x: auto; border-radius: 12px; border: 1px solid rgba(232,120,159,0.25); margin: 6px 0 16px; }
.sum-table { border-collapse: separate; border-spacing: 0; width: 100%; font-size: 14px; font-variant-numeric: tabular-nums; }
.sum-table th { background: linear-gradient(180deg, #c2557f, #8f3d6e); color: #fff; font-weight: 800; padding: 8px 10px;
  text-align: center; white-space: nowrap; position: sticky; top: 0; }
.sum-table th .opp { display: block; font-size: 10px; font-weight: 600; opacity: 0.85; white-space: normal;
  max-width: 92px; margin: 2px auto 0; line-height: 1.2; }
.sum-table td { padding: 7px 10px; text-align: center; white-space: nowrap; border-bottom: 1px solid rgba(255,255,255,0.06); }
.sum-table tr:nth-child(even) td { background: rgba(255,255,255,0.03); }
.sum-table .rk { width: 26px; opacity: 0.7; }
.sum-table .pl { text-align: left; font-weight: 700; position: sticky; left: 0; background: #1e2330; z-index: 1; }
.sum-table tr:nth-child(even) td.pl { background: #232838; }
.sum-table th.pl { z-index: 2; text-align: left; background: #a74876; }
.sum-table .tot { font-weight: 700; }
.sum-table td.avg { background: linear-gradient(180deg, #c2557f, #a74876) !important; color: #fff; font-weight: 800; font-size: 15px;
  position: sticky; right: 0; z-index: 1; }
.sum-table th.avg { position: sticky; right: 0; z-index: 2; background: #8f3d6e; }
.sum-table td.na { opacity: 0.35; }
.sum-table td.rate { font-weight: 700; background: rgba(232,120,159,0.10) !important; }
.sum-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; }
.sum-card { border: 1px solid rgba(232,120,159,0.25); border-radius: 12px; overflow: hidden; background: rgba(255,255,255,0.03); }
.sum-card h4 { margin: 0; padding: 8px 12px; text-align: center; color: #fff; font-size: 16px; font-weight: 800;
  background: linear-gradient(180deg, #c2557f, #8f3d6e); }
.sum-tiles { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; padding: 10px; }
.sum-tile { border-radius: 10px; padding: 8px 6px; text-align: center; background: rgba(255,255,255,0.05); }
.sum-tile .k { font-size: 11px; font-weight: 700; opacity: 0.75; }
.sum-tile .v { font-size: 28px; font-weight: 900; line-height: 1.15; font-variant-numeric: tabular-nums; }
.sum-tile.hi { background: linear-gradient(180deg, #c2557f, #8f3d6e); color: #fff; }
.sum-tile.hi .k { opacity: 0.9; }
.sum-mini { width: 100%; border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; }
.sum-mini th { font-size: 11px; opacity: 0.65; font-weight: 700; padding: 6px 8px; }
.sum-mini td { padding: 6px 8px; text-align: center; border-top: 1px solid rgba(255,255,255,0.06); }
.sum-mini td:first-child { text-align: left; }
.sum-mini tr.best td { background: rgba(80,200,120,0.18); font-weight: 800; }
.sum-lead { padding: 6px 12px 10px; }
.sum-lead .row { display: flex; gap: 8px; align-items: baseline; padding: 5px 0; font-size: 14px;
  border-bottom: 1px solid rgba(255,255,255,0.06); }
.sum-lead .row:last-child { border-bottom: none; }
.sum-lead .ic { width: 22px; text-align: center; }
.sum-lead .lab { flex: 1; font-weight: 700; }
.sum-lead .val { font-weight: 600; text-align: right; }
.pcard-hint { font-size: 12px; opacity: 0.55; margin-top: 8px; }
.recent { margin: 4px 0 8px; }
.recent .title { font-size: 12px; opacity: 0.6; text-transform: uppercase; letter-spacing: 1px; margin-bottom: 6px; }
.recent-row { display: grid; grid-template-columns: 26px 1fr 64px 92px; gap: 8px; padding: 7px 4px;
  border-bottom: 1px solid rgba(255,255,255,0.07); font-size: 14px; font-variant-numeric: tabular-nums; }
.recent-row .res { font-weight: 800; } .recent-row .res.W { color: #8ee8a8; } .recent-row .res.L { color: #ff8a8a; }
.recent-row .sc { text-align: right; } .recent-row .dt { text-align: right; opacity: 0.55; }

.stats-table-wrap {
  max-width: 1100px; margin: 8px auto; overflow-x: auto;
  border: 1px solid rgba(232,120,159,0.2); border-radius: 10px; background: #1e2330;
}
.stats-table { font-variant-numeric: tabular-nums; border-collapse: separate; border-spacing: 0; width: 100%; font-size: 14px; color: #e8eaf0; }
.stats-table th, .stats-table td {
  padding: 10px 14px; text-align: center;
  border-bottom: 1px solid rgba(232,120,159,0.08); white-space: nowrap;
}
.stats-table tbody tr:last-child td { border-bottom: none; }
.stats-table th {
  font-weight: 700; font-size: 11px; letter-spacing: 0.6px; text-transform: uppercase;
  opacity: 0.75; background: #2b3245; position: sticky; top: 0; z-index: 1;
}
.stats-table td.player-cell {
  text-align: left; font-weight: 600; position: sticky; left: 0;
  background: #1e2330; z-index: 2; border-right: 1px solid rgba(232,120,159,0.18);
}
.stats-table th.player-th {
  text-align: left; position: sticky; left: 0; top: 0;
  background: #2b3245; z-index: 3; border-right: 1px solid rgba(232,120,159,0.18);
}

.cmp-wrap { max-width: 720px; margin: 0 auto; }
.cmp-header {
  display: grid; grid-template-columns: 1fr 100px 1fr; align-items: center;
  padding: 18px 0; border-bottom: 2px solid rgba(232,120,159,0.3); margin-bottom: 6px;
}
.cmp-name { font-size: 26px; font-weight: 800; letter-spacing: -0.5px; }
.cmp-name.left  { text-align: right; padding-right: 12px; }
.cmp-name.right { text-align: left;  padding-left:  12px; }
.cmp-header .vs { text-align: center; font-size: 13px; font-weight: 700; opacity: 0.5; text-transform: uppercase; letter-spacing: 2px; }
.cmp-row {
  display: grid; grid-template-columns: 1fr 140px 1fr; align-items: center;
  padding: 11px 0; border-bottom: 1px solid rgba(232,120,159,0.08);
}
.cmp-row:last-child { border-bottom: none; }
.cmp-val { font-family: ui-monospace, "SF Mono", Consolas, monospace; font-size: 18px; font-weight: 500; opacity: 0.55; }
.cmp-val.left  { text-align: right; padding-right: 14px; }
.cmp-val.right { text-align: left;  padding-left:  14px; }
.cmp-val.winner { color: #e8789f; font-weight: 800; opacity: 1; }
.cmp-val.tie    { opacity: 0.85; }
.cmp-stat { text-align: center; font-size: 11px; font-weight: 600; opacity: 0.7; text-transform: uppercase; letter-spacing: 1px; }
.cmp-tally {
  text-align: center; margin-top: 16px; padding-top: 14px;
  border-top: 2px solid rgba(232,120,159,0.3); font-size: 14px; opacity: 0.9;
}

.hr-row {
  display: flex; align-items: center; padding: 10px 4px;
  border-bottom: 1px solid rgba(232,120,159,0.1);
}
.hr-row:last-child { border-bottom: none; }
.hr-name    { flex: 0 0 140px; font-weight: 600; font-size: 15px; }
.hr-markers { flex: 1; }
.hr-count   { opacity: 0.7; font-size: 13px; font-family: ui-monospace, "SF Mono", Consolas, monospace; }
.hr-dot {
  display: inline-block; width: 16px; height: 16px;
  border-radius: 50%; margin-right: 4px; vertical-align: middle;
}
.hr-otf { background: #e8789f; box-shadow: 0 0 6px rgba(232,120,159,0.6); }
.hr-itp { background: transparent; border: 2px solid #e8789f; }

/* ── Mobile ─────────────────────────────────────────────────────────────────── */
@media (max-width: 640px) {
  .hero h1          { font-size: 26px !important; }
  .hero .sub        { font-size: 12px !important; }
  .kpi-grid         { grid-template-columns: repeat(2, 1fr) !important; }
  .kpi-card .value  { font-size: 20px !important; }
  .cmp-name         { font-size: 17px !important; }
  .cmp-val          { font-size: 13px !important; }
  .cmp-stat         { font-size: 9px !important; letter-spacing: 0.3px !important; }
  .cmp-header       { grid-template-columns: 1fr 56px 1fr !important; }
  .cmp-row          { grid-template-columns: 1fr 90px 1fr !important; }
  .hr-name          { flex: 0 0 90px !important; font-size: 12px !important; }
  .leader-card      { padding: 10px 12px !important; }
  .leader-row       { font-size: 13px !important; }
}

/* Scoresheet touch targets */
div[data-testid='stHorizontalBlock'] div[data-testid='stButton'] button
{ padding:3px 2px; font-size:12px; font-weight:700; min-height:34px; line-height:1.1 }

@media (max-width: 640px) {
  div[data-testid='stHorizontalBlock'] div[data-testid='stButton'] button
  { min-height: 44px !important; font-size: 10px !important; padding: 2px 1px !important; }
}

/* ── Scoresheet cell colors by outcome ─────────────────────────────────────── */
/* Hits — green */
button[aria-label*="Single"],button[aria-label*="Double"],button[aria-label*="Triple"],
button[aria-label*=" HR"],button[aria-label^="Grand"],button[aria-label^="ITP"],
button[aria-label^="Solo HR"]
{ background-color:rgba(50,205,80,0.10)!important;
  border-color:rgba(50,205,80,0.35)!important; color:#8ee89a!important }
/* Outs — red */
button[aria-label^="Out"],button[aria-label^="K"],
button[aria-label^="DP"],button[aria-label^="TP"],button[aria-label^="Sac"]
{ background-color:rgba(220,60,60,0.20)!important;
  border-color:rgba(220,60,60,0.60)!important; color:#f09898!important }
/* Walks / reach — blue */
button[aria-label^="Walk"],button[aria-label^="Error"],
button[aria-label^="FC"]
{ background-color:rgba(60,140,220,0.10)!important;
  border-color:rgba(60,140,220,0.30)!important; color:#88bbf0!important }

/* ── At-bat dialog outcome grid ─────────────────────────────────────────────── */
[role="dialog"] div[data-testid="stButton"] button {
  min-height: 58px !important;
  font-size: 15px !important;
  font-weight: 800 !important;
  border-radius: 12px !important;
  padding: 6px 4px !important;
  letter-spacing: 0.3px !important;
}
/* Category accent colors in dialog (unselected) */
[role="dialog"] button[aria-label="1B"],
[role="dialog"] button[aria-label="2B"],
[role="dialog"] button[aria-label="3B"],
[role="dialog"] button[aria-label="HR"],
[role="dialog"] button[aria-label="ITP"]
{ border-color:rgba(50,205,80,0.55)!important; color:#7ee89a!important }
[role="dialog"] button[aria-label="OUT"],
[role="dialog"] button[aria-label="K"],
[role="dialog"] button[aria-label="DP"],
[role="dialog"] button[aria-label="TP"],
[role="dialog"] button[aria-label="SF"]
{ border-color:rgba(220,60,60,0.55)!important; color:#f09898!important }
[role="dialog"] button[aria-label="BB"],
[role="dialog"] button[aria-label="E"],
[role="dialog"] button[aria-label="FC"]
{ border-color:rgba(60,140,220,0.55)!important; color:#88bbf0!important }
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)

LIGHT_CSS = """
<style>
[data-testid="stApp"]
{ background:#f5f5f7!important; color:#1a1a1a!important }
[data-testid="stSidebar"]
{ background:#ffffff!important }
[data-testid="stSidebar"] *
{ color:#1a1a1a!important }
.hero {
  background:linear-gradient(135deg,#fff0f5 0%,#ffd6eb 55%,#ffc0de 100%)!important;
  color:#1a1a1a!important;
  box-shadow:0 4px 24px rgba(255,20,147,0.10)!important;
}
.hero .sub { color:rgba(0,0,0,0.55)!important }
.badge { color:#b00050!important; background:rgba(255,20,147,0.10)!important }
.badge.green { color:#1a7a3a!important; background:rgba(80,200,120,0.12)!important }
.badge.red   { color:#a02020!important; background:rgba(220,80,80,0.12)!important }
.kpi-card { background:#ffffff!important; color:#1a1a1a!important; border-color:rgba(255,20,147,0.18)!important }
.kpi-card .label { color:rgba(0,0,0,0.50)!important }
.kpi-card .hint  { color:rgba(0,0,0,0.38)!important }
.kpi-card .value.win  { color:#1a7a3a!important }
.trophy { background:#ffffff!important; color:#1a1a1a!important; border-color:rgba(0,0,0,0.08)!important }
.opp-game { border-color:rgba(0,0,0,0.08)!important }
.opp-game .res.W { color:#1a7a3a!important } .opp-game .res.L { color:#a02020!important }
.award-card { background:#ffffff!important; color:#1a1a1a!important; border-color:rgba(0,0,0,0.08)!important }
.sum-table .pl { background:#ffffff!important; color:#1a1a1a!important }
.sum-table tr:nth-child(even) td.pl { background:#f3f3f6!important }
.sum-table td { color:#1a1a1a; border-color:rgba(0,0,0,0.06)!important }
.sum-table td.avg { color:#ffffff!important }
.sum-card, .sum-tile:not(.hi) { background:#ffffff!important; color:#1a1a1a!important }
.trophy.p1 { --medal:#b8860b } .trophy.p2 { --medal:#6b7280 } .trophy.p3 { --medal:#a0522d }
.trophy-sum .pill { background:#ffffff!important; color:#1a1a1a!important; border-color:rgba(0,0,0,0.1)!important }
.kpi-card .value.loss { color:#a02020!important }
.leader-card { background:#ffffff!important; color:#1a1a1a!important }
.leader-row .val { color:#1a1a1a!important }
.cmp-val { color:rgba(0,0,0,0.45)!important }
.stats-table-wrap { background:#ffffff!important; border-color:rgba(0,0,0,0.08)!important }
.stats-table { color:#1a1a1a!important }
.stats-table th { color:rgba(0,0,0,0.50)!important; border-color:rgba(0,0,0,0.08)!important }
.stats-table td { border-color:rgba(0,0,0,0.05)!important }
/* ── Light mode: chip button color overrides ─────────────────────────────── */
button[aria-label*="Single"],button[aria-label*="Double"],button[aria-label*="Triple"],
button[aria-label*=" HR"],button[aria-label^="Grand"],button[aria-label^="ITP"],
button[aria-label^="Solo HR"]
{ background-color:rgba(50,205,80,0.18)!important;
  border-color:rgba(50,205,80,0.65)!important; color:#1a5e28!important }
button[aria-label^="Out"],button[aria-label^="K"],
button[aria-label^="DP"],button[aria-label^="TP"],button[aria-label^="Sac"]
{ background-color:rgba(220,60,60,0.18)!important;
  border-color:rgba(220,60,60,0.75)!important; color:#7a1010!important }
button[aria-label^="Walk"],button[aria-label^="Error"],
button[aria-label^="FC"]
{ background-color:rgba(60,140,220,0.18)!important;
  border-color:rgba(60,140,220,0.65)!important; color:#103080!important }
/* ── Light mode: scoresheet & dialog text ───────────────────────────────── */
[data-testid="stApp"] [data-testid="stMarkdownContainer"] { color:#1a1a1a!important }
[role="dialog"] { background:#ffffff!important }
[role="dialog"] label, [role="dialog"] p, [role="dialog"] div { color:#1a1a1a!important }
[data-testid="stApp"] label { color:#1a1a1a!important }
[data-testid="stApp"] p { color:#1a1a1a!important }
[data-testid="stApp"] [data-testid="stBaseButton-secondary"] { color:#1a1a1a!important }
/* ── Light mode: tabs and expanders ─────────────────────────────────────── */
[data-testid="stApp"] [data-testid="stTabs"] button { color:#444444!important }
[data-testid="stApp"] details summary { color:#1a1a1a!important }
[data-testid="stApp"] details { background:#ffffff!important; border-color:rgba(0,0,0,0.12)!important }
/* ── Light mode: selectbox / number_input ───────────────────────────────── */
[data-testid="stApp"] [data-baseweb="select"] { background:#ffffff!important }
[data-testid="stApp"] [data-baseweb="select"] * { color:#1a1a1a!important }
[data-testid="stApp"] input[type="number"] { color:#1a1a1a!important; background:#ffffff!important }
</style>
"""

# ── I/O ───────────────────────────────────────────────────────────────────────

import hashlib, hmac

_TEAM_USER_HASH = "9ab7ab50a28e4dadce25052845da99dacba72fb303b4cf6691d0d4c24f4fbd1a"
_TEAM_PASS_HASH = "67e01f63e5b900d416907ac92c51c9a3dabcbe843a28da05ebe67815d4f82714"

def _team_hash(v: str) -> str:
    return hashlib.sha256(("reapers-stats|" + v.strip().lower()).encode()).hexdigest()

def _team_login_ok(user: str, pw: str) -> bool:
    """Light team gate. Streamlit secrets team_username/team_password override the built-in hashes."""
    try:
        su, sp = st.secrets.get("team_username", ""), st.secrets.get("team_password", "")
    except Exception:
        su = sp = ""
    if su and sp:
        return hmac.compare_digest(_team_hash(user), _team_hash(su)) and hmac.compare_digest(_team_hash(pw), _team_hash(sp))
    return hmac.compare_digest(_team_hash(user), _TEAM_USER_HASH) and hmac.compare_digest(_team_hash(pw), _TEAM_PASS_HASH)

def _team_gate(prefix: str) -> bool:
    """Render the team login if needed; True once the visitor is unlocked."""
    if st.session_state.get("team_ok"):
        return True
    st.caption("Team members only. Viewing doesn't need a login.")
    _u = st.text_input("Username", key=f"{prefix}_user")
    _p = st.text_input("Password", type="password", key=f"{prefix}_pass")
    if st.button("Unlock", key=f"{prefix}_unlock"):
        if _team_login_ok(_u, _p):
            st.session_state["team_ok"] = True
            st.rerun()
        else:
            st.error("Wrong username or password.")
    return False

def _player_photo(name: str):
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return PLAYERS_DIR / f"{slug}.jpg"

def _player_photo_original(name: str):
    """The full uploaded photo the cropped one was cut from, so it can be re-cropped later."""
    return PLAYERS_DIR / "originals" / _player_photo(name).name

def _file_ver(path: Path) -> tuple:
    """(modified time, size) used as a cache key, so a cached result is dropped as soon as the file changes."""
    try:
        s = path.stat()
        return (s.st_mtime_ns, s.st_size)
    except OSError:
        return (0, 0)

@st.cache_data(show_spinner=False, max_entries=256)
def _thumb(path: str, ver: tuple, max_px: int, webp: bool) -> bytes:
    """The image shrunk to fit max_px × max_px. Pages show these instead of the full-size files.

    WebP is smallest and is used for images embedded in HTML. st.image re-encodes anything that isn't
    JPEG/PNG on every run, so images for it come out as JPEG, or PNG when they have transparency.
    """
    import io
    from PIL import Image, ImageOps
    img = ImageOps.exif_transpose(Image.open(path))
    img.thumbnail((max_px, max_px))
    alpha = "A" in img.getbands() or "transparency" in img.info
    img = img.convert("RGBA" if alpha else "RGB")
    buf = io.BytesIO()
    if webp:
        img.save(buf, "WEBP", quality=82, method=4)
    elif alpha:
        img.save(buf, "PNG", optimize=True)
    else:
        img.save(buf, "JPEG", quality=85, optimize=True, progressive=True)
    return buf.getvalue()

def _img_bytes(path: Path, max_px: int) -> bytes:
    """Resized image for st.image. Keep max_px at or below the displayed width so Streamlit doesn't resize it again."""
    return _thumb(str(path), _file_ver(path), max_px, False)

def _img_uri(path: Path, max_px: int) -> str:
    """Resized image as a data: URI for HTML."""
    import base64
    return "data:image/webp;base64," + base64.b64encode(_thumb(str(path), _file_ver(path), max_px, True)).decode()

def _avatar_html(name: str) -> str:
    p = _player_photo(name)
    if p.exists():
        return f'<img class="avatar" src="{_img_uri(p, 300)}" alt="{name}">'
    initials = "".join(w[0] for w in name.split()[:2]).upper()
    return f'<div class="avatar ph">{initials}</div>'

def _card_cells(row) -> list:
    """(label, value, highlighted) for the 12 stats on the back of the player card."""
    return [("AVG", f'{row["AVG"]:.3f}', True), ("OBP", f'{row["OBP"]:.3f}', True), ("OPS", f'{row["OPS"]:.3f}', True),
            ("G", int(row["G"]), False), ("AB", int(row["AB"]), False), ("H", int(row["H"]), False),
            ("HR", int(row["HR"]), False), ("RBI", int(row["RBI"]), False), ("R", int(row["R"]), False),
            ("2B", int(row["2B"]), False), ("3B", int(row["3B"]), False), ("BB", int(row["BB"]), False)]

@st.cache_data(show_spinner=False, max_entries=24)
def _card_media(key: str, _d: dict) -> tuple:
    """(GIF bytes, MP4 bytes or None) of the flipping card. `key` covers everything drawn, photo and logo
    versions included, so a change to any of them makes a new animation."""
    import card_export
    from PIL import Image
    d = dict(_d)
    d["photo"] = Image.open(d["photo"]) if d.get("photo") else None
    d["logo"] = Image.open(d["logo"]) if d.get("logo") else None
    front, back = card_export.render_front(d), card_export.render_back(d)
    return card_export.make_gif(front, back), card_export.make_mp4(front, back)

@st.cache_data(show_spinner=False, max_entries=16)
def _summary_png(key: str) -> bytes:
    """PNG of a tournament summary; `key` is the JSON of everything drawn."""
    import summary_export
    return summary_export.render_summary_png(json.loads(key))

@st.cache_data(show_spinner=False, max_entries=16)
def _story_png(key: str) -> bytes:
    """9:16 Instagram story PNG of a tournament summary; `key` is the JSON of everything drawn."""
    import summary_export
    return summary_export.render_story_png(json.loads(key))

def _player_card_html(name: str, positions: str, team: str, scope: str, row, streaks: dict, leads: list,
                      ranks: dict, qual_note: str, number: str = "") -> str:
    """Two-sided player card: photo on the front, stats on the back. Tapping the card flips it.
    `ranks` maps a stat to its label (e.g. "2nd of 11"); it's empty when the player doesn't qualify."""
    from html import escape
    nm, pos, num = escape(name), escape(positions), escape(number)
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "player"
    photo = _player_photo(name)
    if photo.exists():
        pic = f'<div class="photo" style="background-image:url({_img_uri(photo, 600)})"></div>'
    else:
        pic = f'<div class="photo ph">{escape("".join(w[0] for w in name.split()[:2]).upper())}</div>'
    logo = f'<img class="logo" src="{_img_uri(LOGO_FILE, 200)}" alt="">' if LOGO_FILE.exists() else ""
    meta = " · ".join(x for x in (pos, escape(team)) if x)
    cells = _card_cells(row)

    def _rk(k):
        lab = ranks.get(k)
        if not lab:
            return ""
        top = lab.split(" of ")[0].lstrip("T-") == "1st"
        return f'<div class="r{" top" if top else ""}">{lab}</div>'

    grid = "".join(f'<div class="cell{" hi" if hi else ""}"><div class="k">{k}</div><div class="v">{v}</div>{_rk(k)}</div>'
                   for k, v, hi in cells)
    foot = (f'<div>🔥 Best hit streak: <b>{streaks["games"]["best"]}</b> games · '
            f'<b>{streaks["abs"]["best"]}</b> at-bats</div>')
    if leads:
        more = f" +{len(leads) - 3} more" if len(leads) > 3 else ""
        foot += f'<div>👑 Team leader: <b>{escape(", ".join(leads[:3]))}</b>{more}</div>'
    foot += f'<div style="opacity:0.6">{escape(qual_note)}</div>'
    return (
        f'<div class="pcard-wrap"><input type="checkbox" id="pcard-{slug}" class="pcard-toggle">'
        f'<label class="pcard" for="pcard-{slug}" title="Tap to flip"><div class="pcard-inner">'
        f'<div class="pcard-face pcard-front">{pic}{logo}'
        f'<div class="plate{" has-num" if num else ""}"><div class="who"><div class="name">{nm}</div>'
        f'<div class="meta">{meta}</div></div>'
        + (f'<div class="num"><small>#</small>{num}</div>' if num else "") + '</div></div>'
        f'<div class="pcard-face pcard-back">'
        f'<div class="hd"><span class="name">{nm}</span>'
        f'<span class="pos">{" · ".join(x for x in (f"#{num}" if num else "", pos) if x)}</span></div>'
        f'<div class="scope">{escape(scope)}</div><div class="grid">{grid}</div>'
        f'<div class="foot">{foot}</div></div>'
        f'</div></label><div class="pcard-hint">Tap the card to flip it</div></div>'
    )

@st.cache_data(show_spinner=False, max_entries=4)
def _upload_src(file_id: str, _data: bytes):
    """An uploaded photo, upright and shrunk to at most 1600 px, kept while the crop sliders move."""
    import io
    from PIL import Image, ImageOps
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(_data))).convert("RGB")
    img.thumbnail((1600, 1600))
    return img

def _square_crop(img, zoom: float, x_pct: float, y_pct: float):
    """Square crop of img. zoom 1 = the largest square that fits; x/y_pct place it (0 = left/top, 100 = right/bottom)."""
    w, h = img.size
    side = min(w, h) / zoom
    left, top = (w - side) * x_pct / 100, (h - side) * y_pct / 100
    return img.crop((round(left), round(top), round(left + side), round(top + side)))

def _logo_uri() -> str:
    return _img_uri(LOGO_FILE, 520) if LOGO_FILE.exists() else ""

@st.cache_data(show_spinner=False, max_entries=64)
def _read_json(path: str, ver: tuple):
    return json.loads(Path(path).read_text(encoding="utf-8"))

def _load(path: Path, default):
    """Parsed JSON, cached until the file changes. Every call gets its own copy, so editing it is safe."""
    if path.exists():
        try:
            return _read_json(str(path), _file_ver(path))
        except Exception:
            return default
    return default

def _github_sync(path: Path, content) -> None:
    try:
        token  = st.secrets.get("github_token", "")
        repo   = st.secrets.get("github_repo", "")
        branch = st.secrets.get("github_branch", "main")
        if not token or not repo:
            return
        import base64, requests as _req
        rel = path.relative_to(Path(__file__).parent).as_posix()
        url = f"https://api.github.com/repos/{repo}/contents/{rel}"
        hdrs = {"Authorization": f"token {token}", "Accept": "application/vnd.github+json"}
        r = _req.get(url, headers=hdrs, timeout=8)
        sha = r.json().get("sha") if r.status_code == 200 else None
        body = {"message": f"data: {rel}", "content": base64.b64encode(content if isinstance(content, bytes) else content.encode()).decode(), "branch": branch}
        if sha:
            body["sha"] = sha
        _req.put(url, json=body, headers=hdrs, timeout=10)
    except Exception:
        pass  # never crash the app over sync

def _save(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(data, indent=2, ensure_ascii=False)
    path.write_text(content, encoding="utf-8")
    _github_sync(path, content)

def load_config() -> dict:
    return _load(CONFIG_FILE, {"teams": []})

def save_config(cfg: dict) -> None:
    _save(CONFIG_FILE, cfg)

def load_roster(tid: str) -> dict:
    return _load(_roster_file(tid), {"players": []})

def save_roster(data: dict, tid: str) -> None:
    _save(_roster_file(tid), data)

def load_games_data(tid: str) -> dict:
    return _load(_games_file(tid), {"tournaments": [], "games": []})

def save_games_data(data: dict, tid: str) -> None:
    _save(_games_file(tid), data)

# ── Migration ─────────────────────────────────────────────────────────────────

def _run_migration() -> dict:
    if CONFIG_FILE.exists():
        return _load(CONFIG_FILE, {"teams": [{"id": "reapers", "name": "Reapers"}]})

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    config = {"teams": [{"id": "reapers", "name": "Reapers"}]}

    if _LEG_ROSTER.exists() and not _roster_file("reapers").exists():
        _save(_roster_file("reapers"), _load(_LEG_ROSTER, {"players": []}))
    if not _roster_file("reapers").exists():
        _save(_roster_file("reapers"), {"players": []})

    if _LEG_GAMES.exists() and not _games_file("reapers").exists():
        old = _load(_LEG_GAMES, {"games": []})
        tourn_name = old.get("tournament", f'{old.get("season", "2026")} Season')
        tourn = {"id": "default", "name": tourn_name, "year": old.get("season", "2026")}
        for g in old.get("games", []):
            g.setdefault("tournament_id", "default")
        _save(_games_file("reapers"), {"tournaments": [tourn], "games": old.get("games", [])})
    if not _games_file("reapers").exists():
        _save(_games_file("reapers"), {"tournaments": [], "games": []})

    _save(CONFIG_FILE, config)
    return config

# ── Stats ─────────────────────────────────────────────────────────────────────

def player_streaks(all_games: list[dict], player: str, walks_as_hits: bool) -> dict:
    """Hit streaks across every game: consecutive games with a hit and consecutive at-bats with a hit.

    Walks and sac flies are not at-bats, so they neither extend nor break a streak (a walk counts as
    a hit when "walks count as hits" is on). A game with no at-bats is skipped, and games the player
    missed don't count either way.
    """
    games_seq, abs_seq = [], []
    for g in sorted(all_games, key=lambda g: (g.get("date", ""), g["game_id"])):
        pas = [p for p in g.get("plate_appearances", []) if p["player"] == player]
        pas.sort(key=lambda p: (p.get("inning", 0), p.get("pa_num", 0)))
        n_ab, n_hit = 0, 0
        for p in pas:
            oc = p.get("outcome", "OUT")
            if oc == "SF" or (oc == "BB" and not walks_as_hits):
                continue
            hit = oc in HIT_CODES or (oc == "BB" and walks_as_hits)
            abs_seq.append((g["date"], hit))
            n_ab += 1
            n_hit += hit
        if n_ab:
            games_seq.append((g["date"], n_hit > 0))

    def scan(seq):
        cur = best = 0
        cur_start = best_span = None
        for i, (_, hit) in enumerate(seq):
            if hit:
                if cur == 0:
                    cur_start = i
                cur += 1
                if cur > best:
                    best, best_span = cur, (cur_start, i)
            else:
                cur = 0
        span = (lambda a, b: (seq[a][0], seq[b][0])) if seq else None
        return {"current": cur,
                "current_since": seq[cur_start][0] if cur else None,
                "best": best,
                "best_span": span(*best_span) if best_span else None,
                "total": len(seq)}

    return {"games": scan(games_seq), "abs": scan(abs_seq)}


def team_streaks(games: list[dict]) -> dict:
    """Win/loss streaks over finished games in date order. A tie ends both kinds of streak;
    games without a result yet are skipped. Spans are (first date, last date)."""
    seq = [g for g in sorted(games, key=lambda g: (g.get("date", ""), g["game_id"]))
           if g.get("result") in ("W", "L", "T")]
    best = {"W": (0, None), "L": (0, None)}
    res, run, start = None, 0, 0
    for i, g in enumerate(seq):
        if g["result"] == res:
            run += 1
        else:
            res, run, start = g["result"], 1, i
        if res in best and run > best[res][0]:
            best[res] = (run, (seq[start]["date"], g["date"]))
    return {"current": (res, run, seq[start]["date"] if seq else None), "W": best["W"], "L": best["L"]}


QUAL_AB_PER_GAME = 1.5  # at-bats per team game needed to be ranked

def qual_min_ab(n_games: int) -> int:
    """At-bats a player needs to be ranked, scaled to the games in the current selection."""
    return math.ceil(QUAL_AB_PER_GAME * n_games)

def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"

def rank_label(series: pd.Series, who: str) -> str:
    """e.g. "2nd of 11" or "T-3rd of 11": higher is better, ties share a rank."""
    v = series[who]
    tied = int((series == v).sum()) > 1
    return f'{"T-" if tied else ""}{_ordinal(int((series > v).sum()) + 1)} of {len(series)}'


def pas_to_stat_row(pas: list[dict], walks_as_hits: bool) -> dict:
    s = {"AB": 0, "1B": 0, "2B": 0, "3B": 0, "HR_OTF": 0, "HR_ITP": 0, "BB": 0, "SF": 0, "R": 0, "RBI": 0, "K": 0}
    for pa in pas:
        oc = pa.get("outcome", "OUT")
        if oc == "BB":
            s["BB"] += 1
            if walks_as_hits:
                s["AB"] += 1
                s["1B"] += 1
        elif oc == "SF":
            s["SF"] += 1
        else:
            s["AB"] += 1
            if oc in HIT_CODES:
                s[oc] += 1
            elif oc == "K":
                s["K"] += 1
        s["R"]   += int(pa.get("run_scored", False))
        s["RBI"] += int(pa.get("rbi", 0))
    return s


def _active_lineup_at(lineup: list, substitutions: list, inning: int) -> list:
    """Players in batting-order sequence after applying subs with inning <= `inning`."""
    slot = {s["order"]: s["player"] for s in lineup}
    for sub in sorted(substitutions, key=lambda s: s["inning"]):
        if sub["inning"] <= inning:
            for ord_n, pl in list(slot.items()):
                if pl == sub["out"]:
                    slot[ord_n] = sub["in"]
                    break
    return [p for _, p in sorted(slot.items())]


def _active_bench_at(lineup: list, bench_initial: list,
                     substitutions: list, inning: int = 9999) -> tuple:
    """(active_set, bench_set) after subs with inning <= `inning`."""
    active = {s["player"] for s in lineup}
    bench  = set(bench_initial)
    for sub in sorted(substitutions, key=lambda s: s["inning"]):
        if sub["inning"] <= inning:
            active.discard(sub["out"])
            bench.add(sub["out"])
            bench.discard(sub["in"])
            active.add(sub["in"])
    return active, bench


def _mini_diamond_svg(bases_reached: int, out_at=None) -> str:
    """Tiny 36×36 inline diamond for scoresheet chips."""
    out_at = out_at or []
    pink, dim, ldim, red = "#e8789f", "rgba(255,255,255,0.12)", "rgba(255,255,255,0.22)", "#e03030"
    def _bc(n): return red if n in out_at else (pink if bases_reached >= n else dim)
    b1, b2, b3, bh = _bc(1), _bc(2), _bc(3), _bc(4)
    l01 = pink if bases_reached >= 1 else ldim
    l12 = pink if bases_reached >= 2 else ldim
    l23 = pink if bases_reached >= 3 else ldim
    l30 = pink if bases_reached >= 4 else ldim
    def _dmnd(cx, cy, r, fill):
        return (f"<polygon points='{cx},{cy-r} {cx+r},{cy} {cx},{cy+r} {cx-r},{cy}'"
                f" fill='{fill}'/>")
    xs = ""
    for b, cx, cy in [(1,32,18),(2,18,4),(3,4,18),(4,18,32)]:
        if b in out_at:
            xs += (f"<line x1='{cx-3}' y1='{cy-3}' x2='{cx+3}' y2='{cy+3}' stroke='white' stroke-width='1.8'/>"
                   f"<line x1='{cx+3}' y1='{cy-3}' x2='{cx-3}' y2='{cy+3}' stroke='white' stroke-width='1.8'/>")
    return (
        "<div style='text-align:center;line-height:1'>"
        "<svg width='36' height='36' viewBox='0 0 36 36'>"
        f"<line x1='18' y1='32' x2='32' y2='18' stroke='{l01}' stroke-width='1.5'/>"
        f"<line x1='32' y1='18' x2='18' y2='4'  stroke='{l12}' stroke-width='1.5'/>"
        f"<line x1='18' y1='4'  x2='4'  y2='18' stroke='{l23}' stroke-width='1.5'/>"
        f"<line x1='4'  y1='18' x2='18' y2='32' stroke='{l30}' stroke-width='1.5'/>"
        f"{_dmnd(32,18,5,b1)}"
        f"{_dmnd(18,4,5,b2)}"
        f"{_dmnd(4,18,5,b3)}"
        f"{_dmnd(18,32,5,bh)}"
        f"{xs}"
        "</svg></div>"
    )


def _diamond_svg(bases_reached: int, out_at=None) -> str:
    """Return an SVG baseball diamond with the runner's path lit up to `bases_reached`."""
    out_at = out_at or []
    pink, dim, line_dim, red = "#e8789f", "rgba(255,255,255,0.12)", "rgba(255,255,255,0.22)", "#e03030"
    def _bc(n): return red if n in out_at else (pink if bases_reached >= n else dim)
    b1, b2, b3, bh = _bc(1), _bc(2), _bc(3), _bc(4)
    l01 = pink if bases_reached >= 1 else line_dim
    l12 = pink if bases_reached >= 2 else line_dim
    l23 = pink if bases_reached >= 3 else line_dim
    l30 = pink if bases_reached >= 4 else line_dim
    def _dmnd(cx, cy, r, fill):
        return (f"<polygon points='{cx},{cy-r} {cx+r},{cy} {cx},{cy+r} {cx-r},{cy}'"
                f" fill='{fill}'/>")
    xs = ""
    for b, cx, cy in [(1,77,45),(2,45,13),(3,13,45),(4,45,77)]:
        if b in out_at:
            xs += (f"<line x1='{cx-5}' y1='{cy-5}' x2='{cx+5}' y2='{cy+5}' stroke='white' stroke-width='2.5'/>"
                   f"<line x1='{cx+5}' y1='{cy-5}' x2='{cx-5}' y2='{cy+5}' stroke='white' stroke-width='2.5'/>")
    return (
        "<svg width='90' height='90' viewBox='0 0 90 90' "
        "style='display:block;margin:6px auto'>"
        f"<line x1='45' y1='77' x2='77' y2='45' stroke='{l01}' stroke-width='3'/>"
        f"<line x1='77' y1='45' x2='45' y2='13' stroke='{l12}' stroke-width='3'/>"
        f"<line x1='45' y1='13' x2='13' y2='45' stroke='{l23}' stroke-width='3'/>"
        f"<line x1='13' y1='45' x2='45' y2='77' stroke='{l30}' stroke-width='3'/>"
        f"{_dmnd(77,45,12,b1)}"
        f"{_dmnd(45,13,12,b2)}"
        f"{_dmnd(13,45,12,b3)}"
        f"{_dmnd(45,77,12,bh)}"
        "<text x='77' y='49' text-anchor='middle' font-size='9' fill='white' font-weight='bold'>1</text>"
        "<text x='45' y='17' text-anchor='middle' font-size='9' fill='white' font-weight='bold'>2</text>"
        "<text x='13' y='49' text-anchor='middle' font-size='9' fill='white' font-weight='bold'>3</text>"
        "<text x='45' y='81' text-anchor='middle' font-size='9' fill='white' font-weight='bold'>H</text>"
        f"{xs}"
        "</svg>"
    )



def add_derived(df: pd.DataFrame, walks_as_hits: bool) -> pd.DataFrame:
    df = df.copy()
    if "BB" not in df.columns:
        df["BB"] = 0
    df["HR"]  = df["HR_OTF"] + df["HR_ITP"]
    df["H"]   = df["1B"] + df["2B"] + df["3B"] + df["HR"]
    df["XBH"] = df["2B"] + df["3B"] + df["HR"]
    df["TB"]  = df["1B"] + 2 * df["2B"] + 3 * df["3B"] + 4 * df["HR"]
    df["AVG"] = (df["H"] / df["AB"]).where(df["AB"] > 0, 0).round(3)
    sf_col = df["SF"] if "SF" in df.columns else 0
    if walks_as_hits:
        df["OBP"] = df["AVG"]
    else:
        tot_pa = df["AB"] + df["BB"] + sf_col
        df["OBP"] = ((df["H"] + df["BB"]) / tot_pa).where(tot_pa > 0, 0).round(3)
    df["SLG"] = (df["TB"] / df["AB"]).where(df["AB"] > 0, 0).round(3)
    df["OPS"] = (df["OBP"] + df["SLG"]).round(3)
    return df

def build_per_game_df(games: list[dict], walks_as_hits: bool) -> pd.DataFrame:
    rows = []
    for g in games:
        pas = g.get("plate_appearances", [])
        for player in {pa["player"] for pa in pas}:
            ppas = [pa for pa in pas if pa["player"] == player]
            s = pas_to_stat_row(ppas, walks_as_hits)
            s.update({"player": player, "game_id": g["game_id"],
                      "date": g["date"], "opponent": g["opponent"],
                      "type": g.get("type", "regular"),
                      "tournament_id": g.get("tournament_id", ""),
                      "event": _tid_event.get(g.get("tournament_id"), "")})
            rows.append(s)
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    for col in ["AB", "1B", "2B", "3B", "HR_OTF", "HR_ITP", "BB", "R", "RBI", "K"]:
        if col not in df.columns:
            df[col] = 0
    return add_derived(df, walks_as_hits)

def season_totals(pg: pd.DataFrame, walks_as_hits: bool) -> pd.DataFrame:
    if pg.empty:
        return pd.DataFrame()
    sum_cols = ["AB", "1B", "2B", "3B", "HR_OTF", "HR_ITP", "BB", "SF", "R", "RBI", "K"]
    avail = [c for c in sum_cols if c in pg.columns]
    tot = pg.groupby("player", as_index=False)[avail].sum()
    g_counts = pg.groupby("player")["game_id"].nunique().reset_index()
    g_counts.columns = ["player", "G"]
    tot = tot.merge(g_counts, on="player", how="left")
    return add_derived(tot, walks_as_hits)

# ── Rendering helpers ─────────────────────────────────────────────────────────

def leader_html(title: str, df: pd.DataFrame, col: str, fmt: str = "{:.3f}", n: int = 3) -> str:
    count_cols = {"HR", "RBI", "R", "H", "XBH", "BB", "K"}
    if df.empty or col not in df.columns:
        inner = '<div class="leader-row"><span class="name" style="opacity:0.4">—</span></div>'
    else:
        candidates = df[df[col] > 0] if col in count_cols else df
        top = candidates.sort_values(col, ascending=False).head(n)
        if top.empty:
            inner = '<div class="leader-row"><span class="name" style="opacity:0.4">—</span></div>'
        else:
            inner = ""
            for rank, (_, r) in enumerate(top.iterrows(), 1):
                inner += (
                    f'<div class="leader-row r{rank}">'
                    f'<span><span class="rank">{rank}</span>'
                    f'<span class="name">{r["player"]}</span></span>'
                    f'<span class="val">{fmt.format(r[col])}</span>'
                    f'</div>'
                )
    return f'<div class="leader-card"><h4>{title}</h4>{inner}</div>'

def render_stats_table(table: pd.DataFrame) -> None:
    rate_cols = {"AVG", "OBP", "SLG", "OPS"}
    color_map = {"OPS": (255, 20, 147), "HR": (80, 180, 110), "RBI": (80, 180, 110), "R": (80, 180, 110)}
    fns = {}
    for c, rgb in color_map.items():
        if c in table.columns and table[c].max() > table[c].min():
            vmin, vmax = float(table[c].min()), float(table[c].max())
            r, g, b = rgb
            def _fn(v, vn=vmin, vx=vmax, r=r, g=g, b=b):
                norm = (float(v) - vn) / (vx - vn)
                a = 0.08 + 0.45 * norm
                return f"background-color: rgba({r},{g},{b},{a:.2f})"
            fns[c] = _fn

    labels = {"player": "Player", "G": "G", "AB": "AB", "H": "H",
              "1B": "1B", "2B": "2B", "3B": "3B", "HR": "HR",
              "HR_OTF": "OTF", "HR_ITP": "ITP", "BB": "BB", "SF": "SF",
              "R": "R", "RBI": "RBI", "K": "K",
              "AVG": "AVG", "OBP": "OBP", "SLG": "SLG", "OPS": "OPS"}

    headers = [
        f'<th class="{"player-th" if c == "player" else ""}">{labels.get(c, c)}</th>'
        for c in table.columns
    ]
    body = []
    for _, row in table.iterrows():
        cells = []
        for c in table.columns:
            v = row[c]
            if c == "player":
                cells.append(f'<td class="player-cell">{v}</td>')
                continue
            bg = fns[c](v) if c in fns else ""
            text = f"{v:.3f}" if c in rate_cols else f"{int(v)}"
            style = f' style="{bg}"' if bg else ""
            cells.append(f"<td{style}>{text}</td>")
        body.append(f'<tr>{"".join(cells)}</tr>')

    st.markdown(
        '<div class="stats-table-wrap"><table class="stats-table">'
        f'<thead><tr>{"".join(headers)}</tr></thead>'
        f'<tbody>{"".join(body)}</tbody>'
        '</table></div>',
        unsafe_allow_html=True,
    )

def _fmt3(cols) -> dict:
    """column_config showing these columns to 3 decimals. Much faster than a pandas Styler."""
    return {c: st.column_config.NumberColumn(format="%.3f") for c in cols}

def _slug(name: str, existing: set) -> str:
    raw = re.sub(r'[^a-z0-9]+', '_', name.strip().lower()).strip('_') or "item"
    tid = raw
    n = 2
    while tid in existing:
        tid = f"{raw}_{n}"
        n += 1
    return tid

# ── Bootstrap ─────────────────────────────────────────────────────────────────

config = _run_migration()

if "active_team_id" not in st.session_state:
    st.session_state.active_team_id = config["teams"][0]["id"] if config["teams"] else "reapers"
if "active_tournament_id" not in st.session_state:
    st.session_state.active_tournament_id = None

active_team_id = st.session_state.active_team_id
team_ids = [t["id"] for t in config.get("teams", [])]
if active_team_id not in team_ids and team_ids:
    st.session_state.active_team_id = team_ids[0]
    active_team_id = team_ids[0]

roster_data      = load_roster(active_team_id)
games_data       = load_games_data(active_team_id)
player_names     = [p["name"] for p in roster_data.get("players", [])]
active_team_name = next((t["name"] for t in config.get("teams", []) if t["id"] == active_team_id), "Reapers")
tournaments      = games_data.get("tournaments", [])

def _event_for(t: dict) -> str:
    """Short event category for a tournament (Koala, UTRIP (USSSA), Alby's, Pipo and Martha)."""
    if t.get("event"):
        return t["event"]
    n = t.get("name", "").lower()
    for key, label in (("koala", "Koala"), ("usssa", "UTRIP (USSSA)"), ("utrip", "UTRIP (USSSA)"),
                       ("alby", "Alby's"), ("pipo", "Pipo and Martha")):
        if key in n:
            return label
    return t.get("name", "—")

_tid_event = {t["id"]: _event_for(t) for t in tournaments}

_t_first: dict = {}
for _g in games_data.get("games", []):
    _t, _d = _g.get("tournament_id"), _g.get("date", "")
    if _t and _d and (_t not in _t_first or _d < _t_first[_t]):
        _t_first[_t] = _d

def _chrono(ts: list) -> list:
    """Tournaments in date order (first game date), undated ones last."""
    return sorted(ts, key=lambda t: (_t_first.get(t["id"], "9999-12-31"), t["name"].lower()))

# ── Sidebar ───────────────────────────────────────────────────────────────────

with st.sidebar:
    teams = config.get("teams", [])

    if len(teams) > 1:
        team_names = sorted((t["name"] for t in teams), key=str.lower)
        cur_idx = next((i for i, n in enumerate(team_names) if n == active_team_name), 0)
        sel_team = st.selectbox("Team", team_names, index=cur_idx)
        new_tid = next(t["id"] for t in teams if t["name"] == sel_team)
        if new_tid != active_team_id:
            st.session_state.active_team_id = new_tid
            st.session_state.active_tournament_id = None
            st.session_state.pop("lg_game", None)
            st.rerun()

    if LOGO_FILE.exists():
        st.image(_img_bytes(LOGO_FILE, 600), use_container_width=True)
    else:
        st.markdown(f"## 💀 {active_team_name}")

    if tournaments:
        _tourn_sorted = _chrono(tournaments)
        _events = list(dict.fromkeys(_tid_event[t["id"]] for t in _tourn_sorted))
        sel_event = st.selectbox("🏷️ Event", ["All Events"] + _events)
        active_event = None if sel_event == "All Events" else sel_event
        _t_pool = [t for t in _tourn_sorted if active_event is None or _tid_event[t["id"]] == active_event]
        tourn_opts = ["All Tournaments"] + [t["name"] for t in _t_pool]
        cur_tourn = st.session_state.active_tournament_id
        tourn_idx = 0
        if cur_tourn:
            for i, t in enumerate(_t_pool):
                if t["id"] == cur_tourn:
                    tourn_idx = i + 1
                    break
        sel_tourn = st.selectbox("🏆 Tournament", tourn_opts, index=tourn_idx, key="sb_tournament")
        if sel_tourn == "All Tournaments":
            st.session_state.active_tournament_id = None
        else:
            st.session_state.active_tournament_id = next(
                t["id"] for t in _t_pool if t["name"] == sel_tourn
            )
    else:
        active_event = None

    active_tournament_id = st.session_state.active_tournament_id

    st.markdown("---")
    _pages = ["📊 Dashboard", "🧢 My Stats", "🆚 Opponents", "👥 Roster", "⚾ Log Game", "📋 History", "📸 Photos", "⚙️ Settings"]
    page = st.radio(
        "Navigate", _pages,
        index=st.session_state.get("_nav_idx", 1 if st.query_params.get("player") else 0),
        label_visibility="collapsed",
    )
    st.session_state["_nav_idx"] = _pages.index(page)
    st.markdown("---")
    walks_as_hits = st.toggle(
        "Walks count as hits",
        value=False,
        help="ON = walk recorded as single (league rule). OFF = standard OBP.",
    )
    st.caption("League mode (BB = hit)" if walks_as_hits else "Standard mode (BB → OBP only)")
    dark_mode = st.toggle("🌙 Dark mode", value=st.session_state.get("dark_mode", True),
                          key="dark_mode")

if not st.session_state.get("dark_mode", True):
    st.markdown(LIGHT_CSS, unsafe_allow_html=True)

# ── Build stats ───────────────────────────────────────────────────────────────

all_games = sorted(games_data.get("games", []), key=lambda g: g["game_id"])
if active_tournament_id:
    games = [g for g in all_games if g.get("tournament_id") == active_tournament_id]
elif active_event:
    games = [g for g in all_games if _tid_event.get(g.get("tournament_id")) == active_event]
else:
    games = all_games

@st.cache_data(show_spinner=False, max_entries=64)
def _cached_stats(_games: list, key: tuple) -> tuple:
    """Per-game rows and season totals. `key` names the data file version and the filters, so
    the tables are rebuilt only when a game is saved or the selection changes."""
    walks = key[-1]
    pg = build_per_game_df(_games, walks)
    return pg, (season_totals(pg, walks) if not pg.empty else pd.DataFrame())

@st.cache_data(show_spinner=False, max_entries=16)
def _cached_streaks(_all_games: list, key: tuple) -> dict:
    """Hit streaks for everyone who has played, keyed by data file version and the walks setting."""
    names = {pa["player"] for g in _all_games for pa in g.get("plate_appearances", [])}
    return {n: player_streaks(_all_games, n, key[-1]) for n in names}

# Tournament trophies: top 3 in each category, per tournament.
# (column, short name, rate stat?) — rate stats need the at-bat minimum; counting stats are open to everyone.
AWARD_CATS = [("AVG", "batting average", True), ("OBP", "on-base %", True), ("SLG", "slugging", True),
              ("OPS", "OPS", True), ("H", "hits", False), ("2B", "doubles", False), ("3B", "triples", False),
              ("HR", "home runs", False), ("RBI", "RBI", False), ("R", "runs", False), ("TB", "total bases", False)]
MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}

def award_title(place: int, tied: bool, label: str, rate: bool) -> str:
    """e.g. "Best batting average", "3rd most RBI", "Tied for most home runs"."""
    word = "best" if rate else "most"
    core = word if place == 1 else f"{_ordinal(place)} {word}"
    return (f"Tied for {core}" if tied else core[0].upper() + core[1:]) + f" {label}"

@st.cache_data(show_spinner=False, max_entries=8)
def _cached_awards(_all_games: list, _tournaments: list, key: tuple) -> dict:
    """player -> trophies won across every tournament, newest tournament first.
    Each trophy: dict(tid, tname, date, col, title, place, value, rate)."""
    walks = key[-1]
    first = {}
    for g in _all_games:
        t = g.get("tournament_id")
        if t and (t not in first or g.get("date", "") < first[t]):
            first[t] = g.get("date", "")
    out = {}
    for t in sorted(_tournaments, key=lambda t: first.get(t["id"], ""), reverse=True):
        tg = [g for g in _all_games if g.get("tournament_id") == t["id"]]
        tpg = build_per_game_df(tg, walks)
        if tpg.empty:
            continue
        tot = season_totals(tpg, walks).set_index("player")
        qual = tot[tot["AB"] >= qual_min_ab(len(tg))]
        for col, label, rate in AWARD_CATS:
            ser = (qual if rate else tot)[col]
            ser = ser[ser > 0]
            for who, v in ser.items():
                place = int((ser > v).sum()) + 1
                if place > 3:
                    continue
                out.setdefault(who, []).append({
                    "tid": t["id"], "tname": t["name"], "date": first.get(t["id"], ""), "col": col, "label": label,
                    "title": award_title(place, int((ser == v).sum()) > 1, label, rate),
                    "place": place, "value": f"{v:.3f}" if rate else f"{int(v)}", "rate": rate})
    return out

_data_ver = (str(_games_file(active_team_id)), _file_ver(_games_file(active_team_id)))
pg, totals = _cached_stats(games, (*_data_ver, active_tournament_id, active_event, walks_as_hits))

# ═══════════════════════════════════════════════════════════════════════════════
# PAGE: DASHBOARD
# ═══════════════════════════════════════════════════════════════════════════════

if page == "📊 Dashboard":
    wins   = sum(1 for g in games if g.get("result") == "W")
    losses = sum(1 for g in games if g.get("result") == "L")
    ties   = sum(1 for g in games if g.get("result") == "T")
    rf     = sum(g.get("team_runs") or 0 for g in games)
    ra     = sum(g.get("opp_runs")  or 0 for g in games)
    record = f"{wins}-{losses}" + (f"-{ties}" if ties else "")

    tourn_label = "All Tournaments"
    if active_tournament_id and tournaments:
        tn = next((t for t in tournaments if t["id"] == active_tournament_id), None)
        tourn_label = tn["name"] if tn else "All Tournaments"
        if tn and tn.get("finish"):
            _medal = {"1": "🏆", "2": "🥈", "3": "🥉"}.get(tn["finish"].strip()[:1], "🏅")
            tourn_label += f"  ·  {_medal} {tn['finish']}"
    elif active_event:
        tourn_label = active_event
    elif not tournaments:
        tourn_label = str(date.today().year)

    rc = "green" if wins > losses else ("red" if losses > wins else "")
    r_badge = f'<span class="badge {rc}">{record}</span>'
    g_badge = f'<span class="badge">{len(games)} game{"s" if len(games) != 1 else ""}</span>'
    d_badge = f'<span class="badge">Run diff {rf - ra:+d}</span>'

    _lg = _logo_uri()
    _hero_title = (f'<img class="hero-logo" src="{_lg}" alt="{active_team_name}">'
                   if _lg else f'<h1>💀 {active_team_name}</h1>')
    st.markdown(
        f'<div class="hero">{_hero_title}'
        f'<div class="sub">{tourn_label}</div>'
        f'<div class="badges">{r_badge}{g_badge}{d_badge}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )

    if not games:
        if PHOTO_FILE.exists():
            st.image(_img_bytes(PHOTO_FILE, 360), width=360)
        st.info("No games logged yet — go to **Log Game** to add your first game.")
        st.stop()

    latest = games[-1]
    rw = {"W": "Won", "L": "Lost", "T": "Tied"}.get(latest["result"], latest["result"])
    _recap_html = (
        f'<div class="recap">'
        f'<div class="title">Latest game · {latest["date"]}</div>'
        f'<div class="score">{rw} {latest["team_runs"]}–{latest["opp_runs"]} vs {latest["opponent"]}</div>'
        f'</div>'
    )
    _recent = "".join(
        f'<div class="recent-row"><span class="res {g.get("result", "")}">{g.get("result") or "—"}</span>'
        f'<span class="opp">{g["opponent"]}</span>'
        f'<span class="sc">{g["team_runs"]}–{g["opp_runs"]}</span>'
        f'<span class="dt">{g["date"]}</span></div>'
        for g in reversed(games[-6:-1])
    )
    if _recent:
        _recap_html += f'<div class="recent"><div class="title">Previous games</div>{_recent}</div>'
    if PHOTO_FILE.exists():
        col_img, col_rec = st.columns([1, 2])
        col_img.image(_img_bytes(PHOTO_FILE, 720), use_container_width=True)
        col_rec.markdown(_recap_html, unsafe_allow_html=True)
    else:
        st.markdown(_recap_html, unsafe_allow_html=True)

    if not totals.empty:
        gp       = len(games)
        team_ab  = int(totals["AB"].sum())
        team_h   = int(totals["H"].sum())
        team_tb  = int(totals["TB"].sum())
        team_bb  = int(totals["BB"].sum()) if "BB" in totals.columns else 0
        team_avg = round(team_h / team_ab, 3) if team_ab else 0
        team_slg = round(team_tb / team_ab, 3) if team_ab else 0
        team_obp = team_avg if walks_as_hits else (round((team_h + team_bb) / (team_ab + team_bb), 3) if (team_ab + team_bb) else 0)
        team_ops = round(team_obp + team_slg, 3)
        team_hr  = int(totals["HR"].sum())
        team_otf = int(totals["HR_OTF"].sum())
        team_itp = int(totals["HR_ITP"].sum())

        st.markdown(
            '<div class="kpi-grid">'
            f'<div class="kpi-card"><div class="label">Runs / Game</div><div class="value">{rf/gp:.1f}</div></div>'
            f'<div class="kpi-card"><div class="label">Team AVG</div><div class="value">{team_avg:.3f}</div></div>'
            f'<div class="kpi-card"><div class="label">Team OPS</div><div class="value">{team_ops:.3f}</div></div>'
            f'<div class="kpi-card"><div class="label">Home Runs</div><div class="value">{team_hr}</div>'
            f'<div class="hint">{team_otf} OTF · {team_itp} ITP</div></div>'
            f'<div class="kpi-card"><div class="label">Total Hits</div><div class="value">{team_h}</div></div>'
            '</div>',
            unsafe_allow_html=True,
        )

    _ts = team_streaks(games)
    if _ts["current"][0]:
        def _span(sp):
            return "" if not sp else (sp[0] if sp[0] == sp[1] else f"{sp[0]} – {sp[1]}")
        _cr, _cn, _cs = _ts["current"]
        _cls = {"W": "win", "L": "loss"}.get(_cr, "")
        _word = {"W": "win", "L": "loss", "T": "tie"}[_cr] + ("" if _cn == 1 else ("es" if _cr == "L" else "s"))
        st.markdown(
            '<div class="kpi-grid" style="grid-template-columns:repeat(3,1fr)">'
            f'<div class="kpi-card"><div class="label">Current streak</div><div class="value {_cls}">{_cr}{_cn}</div>'
            f'<div class="hint">{_cn} {_word} in a row · since {_cs}</div></div>'
            f'<div class="kpi-card"><div class="label">Longest win streak</div><div class="value win">{_ts["W"][0]}</div>'
            f'<div class="hint">{_span(_ts["W"][1])}</div></div>'
            f'<div class="kpi-card"><div class="label">Longest losing streak</div><div class="value loss">{_ts["L"][0]}</div>'
            f'<div class="hint">{_span(_ts["L"][1])}</div></div>'
            '</div>',
            unsafe_allow_html=True,
        )

    tab_ovr, tab_lead, tab_cmp, tab_tbl, tab_log, tab_player, tab_awards, tab_sum = st.tabs(
        ["📈 Overview", "🏆 Leaders", "⚔️ Compare", "📊 Stats Table", "🗓️ Game Log", "👤 Player", "🎖️ Awards",
         "🧾 Summary"]
    )

    with tab_ovr:
        if totals.empty:
            st.info("No stats yet.")
        else:
            left, right = st.columns([1.2, 1])

            with left:
                st.markdown("##### Team hit mix")
                singles = int(totals["1B"].sum())
                hit_mix = pd.DataFrame([
                    {"Type": "Singles",   "Count": singles},
                    {"Type": "Doubles",   "Count": int(totals["2B"].sum())},
                    {"Type": "Triples",   "Count": int(totals["3B"].sum())},
                    {"Type": "Home Runs", "Count": int(totals["HR"].sum())},
                ])
                total_hits = hit_mix["Count"].sum()
                hit_mix["Pct"] = (hit_mix["Count"] / total_hits * 100).round(1) if total_hits else 0.0
                chart = (
                    alt.Chart(hit_mix).mark_bar()
                    .encode(
                        x=alt.X("Type:N", sort=["Singles", "Doubles", "Triples", "Home Runs"],
                                title=None, axis=alt.Axis(labelAngle=0)),
                        y=alt.Y("Count:Q", title="Hits"),
                        color=alt.Color("Type:N",
                            scale=alt.Scale(
                                domain=["Singles", "Doubles", "Triples", "Home Runs"],
                                range=["#6b5b8f", "#9a6fa8", "#c47aa5", "#e8789f"],
                            ), legend=None),
                        tooltip=["Type:N", "Count:Q", alt.Tooltip("Pct:Q", format=".1f", title="% of hits")],
                    ).properties(height=260)
                )
                st.altair_chart(_alt_theme(chart, dark_mode), use_container_width=True)

            with right:
                st.markdown("##### Top 8 by OPS")
                min_ab = max(1, int(totals["AB"].max() * 0.5))
                chart_df = totals[totals["AB"] >= min_ab].sort_values("OPS", ascending=False).head(8)
                if not chart_df.empty:
                    st.altair_chart(
                        _alt_theme(
                            alt.Chart(chart_df).mark_bar(color="#e8789f")
                            .encode(
                                y=alt.Y("player:N", sort="-x", title=None),
                                x=alt.X("OPS:Q", axis=alt.Axis(format=".3f")),
                                tooltip=["player", "AB", "H", "HR",
                                         alt.Tooltip("AVG:Q", format=".3f"),
                                         alt.Tooltip("OPS:Q", format=".3f")],
                            ).properties(height=260),
                            dark_mode,
                        ),
                        use_container_width=True,
                    )
                    st.caption(f"Qualified: ≥{min_ab} AB")

            st.markdown("##### Home run tracker")
            hr_df = totals[(totals["HR_OTF"] + totals["HR_ITP"]) > 0] if not totals.empty else pd.DataFrame()
            if hr_df.empty:
                st.caption("No home runs yet.")
            else:
                rows_html = ""
                for _, r in hr_df.sort_values("HR", ascending=False).iterrows():
                    otf, itp = int(r["HR_OTF"]), int(r["HR_ITP"])
                    dots = ('<span class="hr-dot hr-otf"></span>' * otf
                            + '<span class="hr-dot hr-itp"></span>' * itp)
                    rows_html += (
                        f'<div class="hr-row">'
                        f'<span class="hr-name">{r["player"]}</span>'
                        f'<span class="hr-markers">{dots}</span>'
                        f'<span class="hr-count">{otf + itp} HR</span>'
                        f'</div>'
                    )
                st.markdown(
                    '<div style="font-size:13px;opacity:0.8;margin-bottom:8px">'
                    '<span class="hr-dot hr-otf"></span> Over the fence &nbsp;·&nbsp; '
                    '<span class="hr-dot hr-itp"></span> Inside the park'
                    '</div>' + rows_html,
                    unsafe_allow_html=True,
                )

    with tab_lead:
        if totals.empty:
            st.info("No stats yet.")
        else:
            max_ab = int(totals["AB"].max())
            default_min = max(1, min(max_ab, 2 * len(games)))
            min_ab = st.slider("Min AB (rate stats)", 0, max(max_ab, 1), value=default_min)
            qual = totals[totals["AB"] >= min_ab]

            r1 = st.columns(3)
            r1[0].markdown(leader_html("Batting Average", qual, "AVG"), unsafe_allow_html=True)
            r1[1].markdown(leader_html("OPS", qual, "OPS"), unsafe_allow_html=True)
            r1[2].markdown(leader_html("Slugging", qual, "SLG"), unsafe_allow_html=True)

            r2 = st.columns(3)
            r2[0].markdown(leader_html("Home Runs", totals, "HR", "{:.0f}"), unsafe_allow_html=True)
            r2[1].markdown(leader_html("RBIs", totals, "RBI", "{:.0f}"), unsafe_allow_html=True)
            r2[2].markdown(leader_html("Runs Scored", totals, "R", "{:.0f}"), unsafe_allow_html=True)

            r3 = st.columns(3)
            r3[0].markdown(leader_html("Hits", totals, "H", "{:.0f}"), unsafe_allow_html=True)
            r3[1].markdown(leader_html("Extra-Base Hits", totals, "XBH", "{:.0f}"), unsafe_allow_html=True)
            if not walks_as_hits:
                r3[2].markdown(leader_html("Walks", totals, "BB", "{:.0f}"), unsafe_allow_html=True)

    with tab_cmp:
        if totals.empty or len(totals) < 2:
            st.info("Need at least 2 players with stats to compare.")
        else:
            pl = sorted(totals["player"].tolist(), key=str.lower)
            ca, cb = st.columns(2)
            p1 = ca.selectbox("Player A", pl, index=0)
            p2 = cb.selectbox("Player B", pl, index=min(1, len(pl) - 1))

            if p1 == p2:
                st.warning("Pick two different players.")
            else:
                r1 = totals[totals["player"] == p1].iloc[0]
                r2 = totals[totals["player"] == p2].iloc[0]

                specs = [
                    ("G",   "Games",           "{:.0f}", "high"),
                    ("AB",  "At-Bats",         "{:.0f}", "high"),
                    ("H",   "Hits",            "{:.0f}", "high"),
                    ("AVG", "Batting Avg",     "{:.3f}", "high"),
                    ("OBP", "On-Base %",       "{:.3f}", "high"),
                    ("SLG", "Slugging",        "{:.3f}", "high"),
                    ("OPS", "OPS",             "{:.3f}", "high"),
                    ("HR",  "Home Runs",       "{:.0f}", "high"),
                    ("XBH", "Extra-Base Hits", "{:.0f}", "high"),
                    ("R",   "Runs Scored",     "{:.0f}", "high"),
                    ("RBI", "RBIs",            "{:.0f}", "high"),
                    ("K",   "Strikeouts",      "{:.0f}", "low"),
                ]
                if not walks_as_hits:
                    specs.insert(-1, ("BB", "Walks", "{:.0f}", "high"))

                lw = rw = tc = 0
                rows_html = ""
                for stat, label, fmt, direction in specs:
                    if stat not in r1.index:
                        continue
                    v1, v2 = r1[stat], r2[stat]
                    if direction == "high":
                        w = "left" if v1 > v2 else ("right" if v2 > v1 else "tie")
                    else:
                        w = "left" if v1 < v2 else ("right" if v2 < v1 else "tie")
                    if w == "left":    lw += 1; lc, rc = "winner", ""
                    elif w == "right": rw += 1; lc, rc = "", "winner"
                    else:              tc += 1; lc = rc = "tie"
                    rows_html += (
                        f'<div class="cmp-row">'
                        f'<div class="cmp-val left {lc}">{fmt.format(v1)}</div>'
                        f'<div class="cmp-stat">{label}</div>'
                        f'<div class="cmp-val right {rc}">{fmt.format(v2)}</div>'
                        f'</div>'
                    )
                st.markdown(
                    '<div class="cmp-wrap">'
                    f'<div class="cmp-header">'
                    f'<div class="cmp-name left">{p1}</div>'
                    f'<div class="vs">vs</div>'
                    f'<div class="cmp-name right">{p2}</div>'
                    f'</div>'
                    + rows_html +
                    f'<div class="cmp-tally">'
                    f'<b>{p1}</b> leads in <b>{lw}</b> &nbsp;·&nbsp; '
                    f'<b>{p2}</b> leads in <b>{rw}</b> &nbsp;·&nbsp; '
                    f'Tied in <b>{tc}</b></div>'
                    '</div>',
                    unsafe_allow_html=True,
                )

    with tab_tbl:
        if totals.empty:
            st.info("No stats yet.")
        else:
            cols = ["player", "G", "AB", "H", "1B", "2B", "3B", "HR", "HR_OTF", "HR_ITP"]
            if not walks_as_hits:
                cols.append("BB")
            cols += ["SF", "R", "RBI", "K", "AVG", "OBP", "SLG", "OPS"]
            cols = [c for c in cols if c in totals.columns]
            sort_opts = sorted((c for c in cols if c != "player"), key=str.lower)
            _def_sort = sort_opts.index("OPS") if "OPS" in sort_opts else 0
            sort_by = st.selectbox("Sort by", sort_opts, index=_def_sort)

            # filter by playing time; keys follow the selection so the sliders reset when the range changes
            _fkey = f"{active_event}_{active_tournament_id}"
            _max_ab, _max_g = int(totals["AB"].max()), int(totals["G"].max())
            _qual_ab = min(qual_min_ab(len(games)), _max_ab)
            _qual_only = st.toggle(f"Qualified hitters only ({_qual_ab}+ AB)", key=f"tbl_qual_{_fkey}",
                                   help=f"{QUAL_AB_PER_GAME:g} at-bats per team game in this selection, "
                                        "the same bar used for rankings and the player card.")
            _f1, _f2 = st.columns(2)
            _min_ab = _f1.slider("Min at-bats", 0, max(_max_ab, 1), _qual_ab if _qual_only else 0,
                                 key=f"tbl_min_ab_{_fkey}_{_qual_only}", disabled=_qual_only)
            _min_g = _f2.slider("Min games", 0, max(_max_g, 1), 0, key=f"tbl_min_g_{_fkey}")
            _shown = totals[(totals["AB"] >= _min_ab) & (totals["G"] >= _min_g)]
            st.caption(f"Showing {len(_shown)} of {len(totals)} players.")
            if _shown.empty:
                st.info("No players meet those minimums. Lower them to see more.")
            else:
                render_stats_table(
                    _shown[cols].sort_values(sort_by, ascending=False).reset_index(drop=True)
                )

    with tab_log:
        glog = pd.DataFrame([{
            "Game": g["game_id"], "Date": g["date"], "Place": " · ".join(x for x in (g.get("location"), g.get("field")) if x) or "—", "Opponent": g["opponent"],
            "Result": g.get("result") or "Live",
            "Score": (f'{g["team_runs"]}-{g["opp_runs"]}' if g.get("result") else "In progress"),
            "Type": g.get("type", "regular").title(),
            "Event": _tid_event.get(g.get("tournament_id"), "—"),
            "Stage": g.get("stage", "—"),
            "Tournament": next((t["name"] for t in tournaments if t["id"] == g.get("tournament_id")), "—"),
        } for g in games])
        st.dataframe(glog, hide_index=True, use_container_width=True)

        if not pg.empty:
            st.markdown("##### Per-player game log")
            sel = st.selectbox("Player", sorted(pg["player"].unique(), key=str.lower))
            pdf = pg[pg["player"] == sel].sort_values("game_id")
            cols = ["date", "event", "opponent", "AB", "H", "1B", "2B", "3B", "HR", "HR_OTF", "HR_ITP"]
            if not walks_as_hits:
                cols.append("BB")
            cols += ["R", "RBI", "K", "AVG", "SLG", "OPS"]
            cols = [c for c in cols if c in pdf.columns]
            st.dataframe(
                pdf[cols], column_config=_fmt3(["AVG", "SLG", "OPS"]),
                hide_index=True, use_container_width=True,
            )

    with tab_player:
        if pg.empty:
            st.info("No game data yet.")
        else:
            _tid_to_name = {t["id"]: t["name"] for t in tournaments}
            _p_sel = st.selectbox("Player", sorted(pg["player"].unique(), key=str.lower), key="player_tab_sel")
            _pdf = pg[pg["player"] == _p_sel].sort_values("game_id").copy()
            _pcols = ["date", "opponent", "AB", "H", "2B", "3B", "HR"]
            if not walks_as_hits:
                _pcols.append("BB")
            _pcols += ["R", "RBI", "K", "AVG", "SLG", "OPS"]
            _pcols = [c for c in _pcols if c in _pdf.columns]
            _fmt = {c: "{:.3f}" for c in ["AVG", "OBP", "SLG", "OPS"]}
            _seen_tids = list(dict.fromkeys(_pdf["tournament_id"].tolist()))
            def _tlabel(t): return _tid_to_name.get(t, "Regular Season") if t else "Regular Season"

            def _agg_stats(df):
                """Sum counting cols and recompute rate stats for a group of per-game rows."""
                ab  = int(df["AB"].sum()) if "AB" in df.columns else 0
                h   = int(df["H"].sum())  if "H"  in df.columns else 0
                bb  = int(df["BB"].sum()) if "BB" in df.columns else 0
                sf  = int(df["SF"].sum()) if "SF" in df.columns else 0
                tb  = int(df["TB"].sum()) if "TB" in df.columns else (
                      int(df["1B"].sum()) + 2*int(df["2B"].sum()) +
                      3*int(df["3B"].sum()) + 4*int(df["HR"].sum()))
                pa  = ab + bb + sf
                avg = round(h / ab,          3) if ab else 0.0
                obp = (avg if walks_as_hits
                       else round((h + bb) / pa, 3) if pa else 0.0)
                slg = round(tb / ab,          3) if ab else 0.0
                return {"AVG": avg, "OBP": obp, "SLG": slg, "OPS": round(obp + slg, 3)}

            # ── Controls ──────────────────────────────────────────────────────
            _c1, _c2 = st.columns([1, 2])
            _group_by  = _c1.radio("Group by", ["Game", "Tournament"],
                                   horizontal=True, key="player_group_by")
            _stat_opts  = ["AVG", "OBP", "SLG", "OPS"]
            _stat_clrs  = ["#FF69B4", "#4FC3F7", "#81C784", "#FFB74D"]
            _sel_stats  = _c2.multiselect("Stats to display", _stat_opts,
                                          default=_stat_opts, key="player_stat_sel")

            # ── Line chart ────────────────────────────────────────────────────
            if _sel_stats:
                if _group_by == "Game":
                    _cd = _pdf[["date", "opponent"] + _sel_stats].copy()
                    _cd["X"]     = range(1, len(_cd) + 1)
                    _cd["Label"] = _cd["date"] + " vs " + _cd["opponent"]
                    _x_title = "Game"
                else:
                    _t_rows = []
                    for _tid in _seen_tids:
                        _r = _agg_stats(_pdf[_pdf["tournament_id"] == _tid])
                        _r["X"] = _tlabel(_tid)
                        _r["Label"] = _tlabel(_tid)
                        _t_rows.append(_r)
                    _cd = pd.DataFrame(_t_rows)
                    _x_title = "Tournament"

                _melted = _cd.melt(
                    id_vars=["X", "Label"],
                    value_vars=[s for s in _sel_stats if s in _cd.columns],
                    var_name="Stat", value_name="Value",
                )
                _y_max = max(1.0, float(_melted["Value"].max()) + 0.05) if not _melted.empty else 1.0
                _sel_clrs = [_stat_clrs[_stat_opts.index(s)] for s in _sel_stats]
                _line_chart = (
                    alt.Chart(_melted)
                    .mark_line(point=alt.OverlayMarkDef(size=60))
                    .encode(
                        x=alt.X("X:O", axis=alt.Axis(title=_x_title, labelAngle=-20)),
                        y=alt.Y("Value:Q", axis=alt.Axis(title="", format=".3f"),
                                scale=alt.Scale(domain=[0, _y_max])),
                        color=alt.Color("Stat:N", scale=alt.Scale(
                            domain=_sel_stats, range=_sel_clrs)),
                        tooltip=[
                            alt.Tooltip("Label:N", title=_x_title),
                            alt.Tooltip("Stat:N",  title="Stat"),
                            alt.Tooltip("Value:Q", format=".3f", title="Value"),
                        ],
                    )
                    .properties(height=280)
                )
                st.altair_chart(_alt_theme(_line_chart, dark_mode), use_container_width=True)

            # ── Per-tournament game tables with totals row ─────────────────────
            for _tid in _seen_tids:
                _grp = _pdf[_pdf["tournament_id"] == _tid].copy()
                _tl  = _tlabel(_tid)
                _tot_stats = _agg_stats(_grp)
                _tot_row = {"date": "TOTAL", "opponent": ""}
                for _c in ["AB", "H", "1B", "2B", "3B", "HR", "BB", "SF", "R", "RBI", "K"]:
                    if _c in _grp.columns:
                        _tot_row[_c] = int(_grp[_c].sum())
                _tot_row.update(_tot_stats)
                _disp = pd.concat(
                    [_grp[_pcols], pd.DataFrame([_tot_row])[_pcols]],
                    ignore_index=True,
                )
                with st.expander(f"**{_tl}** — {len(_grp)} game(s)", expanded=True):
                    st.dataframe(
                        _disp, column_config=_fmt3(_fmt),
                        hide_index=True, use_container_width=True,
                    )

    with tab_awards:
        _by_player = _cached_awards(all_games, tournaments, (*_data_ver, walks_as_hits))
        _won = [dict(a, player=p) for p, aw in _by_player.items() for a in aw]
        _aw_tids = list(dict.fromkeys(a["tid"] for a in sorted(_won, key=lambda a: a["date"], reverse=True)))
        if not _aw_tids:
            st.info("No awards yet. They're handed out per tournament once games are logged.")
        else:
            from html import escape as _esc
            _tn = {a["tid"]: a["tname"] for a in _won}
            # follow the sidebar: when its pick changes, jump to that tournament, else the newest in its event
            _side = (active_tournament_id, active_event)
            if st.session_state.get("_awards_side") != _side or st.session_state.get("awards_tourn") not in _aw_tids:
                st.session_state["_awards_side"] = _side
                _in_event = [t for t in _aw_tids if active_event is None or _tid_event.get(t) == active_event]
                st.session_state["awards_tourn"] = (active_tournament_id if active_tournament_id in _aw_tids
                                                    else (_in_event or _aw_tids)[0])
            _pick = st.selectbox("Tournament", _aw_tids, format_func=_tn.get, key="awards_tourn")
            _ta = [a for a in _won if a["tid"] == _pick]

            # medal table: most trophies at this tournament (golds first, then silvers, bronzes)
            _medals = {}
            for a in _ta:
                _medals.setdefault(a["player"], [0, 0, 0])[a["place"] - 1] += 1
            _mt = sorted(_medals.items(), key=lambda kv: (-kv[1][0], -kv[1][1], -kv[1][2], kv[0].lower()))
            st.markdown("##### 🏅 Medal table")
            st.markdown('<div class="trophy-sum">' + "".join(
                f'<span class="pill">{_esc(p)} · 🥇{m[0]} 🥈{m[1]} 🥉{m[2]}</span>' for p, m in _mt[:8])
                + "</div>", unsafe_allow_html=True)

            st.markdown("##### 🎖️ Awards by category")
            _cards = ""
            for col, label, rate in AWARD_CATS:
                _ca = [a for a in _ta if a["col"] == col]
                if not _ca:
                    continue
                _rows = ""
                for place in (1, 2, 3):
                    _pa = sorted((a for a in _ca if a["place"] == place), key=lambda a: a["player"].lower())
                    if _pa:
                        _rows += (f'<div class="award-row"><span class="md">{MEDALS[place]}</span>'
                                  f'<span class="nm">{_esc(", ".join(a["player"] for a in _pa))}</span>'
                                  f'<span class="vl">{_pa[0]["value"]}</span></div>')
                _title = ("Best " if rate else "Most ") + label
                _cards += f'<div class="award-card"><h4>{_esc(_title)}</h4>{_rows}</div>'
            st.markdown(f'<div class="award-grid">{_cards}</div>', unsafe_allow_html=True)
            st.caption(f"Top 3 on the team in each category for this tournament. AVG, OBP, SLG and OPS need "
                       f"{QUAL_AB_PER_GAME:g} at-bats per game played in the tournament; counting stats are open "
                       "to everyone. Ties share a medal. Each player's trophies are in their Trophy case on My Stats.")

    with tab_sum:
        # Tournament summary: each player's hits/at-bats game by game, team totals and leaders
        _t_with_games = [t for t in _chrono(tournaments) if any(g.get("tournament_id") == t["id"] for g in all_games)]
        if not _t_with_games:
            st.info("No tournament games yet.")
        else:
            from html import escape as _esc
            _tids = [t["id"] for t in reversed(_t_with_games)]  # newest first
            _tn = {t["id"]: t["name"] for t in _t_with_games}
            _side = (active_tournament_id, active_event)
            if st.session_state.get("_sum_side") != _side or st.session_state.get("sum_tourn") not in _tids:
                st.session_state["_sum_side"] = _side
                _in_event = [t for t in _tids if active_event is None or _tid_event.get(t) == active_event]
                st.session_state["sum_tourn"] = (active_tournament_id if active_tournament_id in _tids
                                                 else (_in_event or _tids)[0])
            _sel = st.selectbox("Tournament", _tids, format_func=_tn.get, key="sum_tourn")
            _tg = sorted((g for g in all_games if g.get("tournament_id") == _sel and g.get("result")),
                         key=lambda g: (g["date"], g["game_id"]))
            _h = lambda s: s["1B"] + s["2B"] + s["3B"] + s["HR_OTF"] + s["HR_ITP"]
            _fmt_avg = lambda h, ab: (f"{h / ab:.3f}".lstrip("0") if h < ab else f"{h / ab:.3f}") if ab else "—"

            # per player, per game
            _players = {}
            for i, g in enumerate(_tg):
                for pl in {pa["player"] for pa in g.get("plate_appearances", [])}:
                    s_ = pas_to_stat_row([pa for pa in g["plate_appearances"] if pa["player"] == pl], walks_as_hits)
                    _players.setdefault(pl, {})[i] = s_
            _rows = []
            for pl, by_g in _players.items():
                h = sum(_h(s_) for s_ in by_g.values()); ab = sum(s_["AB"] for s_ in by_g.values())
                hr = sum(s_["HR_OTF"] + s_["HR_ITP"] for s_ in by_g.values()); rbi = sum(s_["RBI"] for s_ in by_g.values())
                _sum = {k: sum(s_[k] for s_ in by_g.values()) for k in ("AB", "1B", "2B", "3B", "HR_OTF", "HR_ITP", "BB", "SF")}
                _d = add_derived(pd.DataFrame([_sum]), walks_as_hits).iloc[0]
                _rows.append({"pl": pl, "by_g": by_g, "H": h, "AB": ab, "HR": hr, "RBI": rbi, "avg": h / ab if ab else -1,
                              "XBH": _sum["2B"] + _sum["3B"] + hr, "R": sum(s_["R"] for s_ in by_g.values()),
                              "OBP": _d["OBP"], "SLG": _d["SLG"], "OPS": _d["OPS"],
                              "PA": ab + (0 if walks_as_hits else _sum["BB"]) + _sum["SF"]})
            _rows.sort(key=lambda r: (-r["avg"], -r["H"], r["pl"].lower()))

            _condensed = st.toggle("Condensed view", key="sum_condensed",
                                   help="Hide the game-by-game columns, XBH, runs and SLG.")
            _rate_cols = ["SLG", "OPS"] if walks_as_hits else ["OBP", "SLG", "OPS"]
            _count_cols = ["XBH", "HR", "RBI", "R"]
            if _condensed:
                _rate_cols = [c for c in _rate_cols if c != "SLG"]
                _count_cols = ["HR", "RBI"]
            _gidx = [] if _condensed else list(range(len(_tg)))  # game columns to show
            _fmt_rate = lambda v, ok: (f"{v:.3f}".lstrip("0") if v < 1 else f"{v:.3f}") if ok else "—"
            _head = "".join(
                f'<th>Game {i + 1}<span class="opp">{g["result"]} {g["team_runs"]}-{g["opp_runs"]} '
                f'{"vs" if g.get("home_away") != "Away" else "@"} {_esc(g["opponent"])}</span></th>'
                for i, g in enumerate(_tg) if i in _gidx)
            _body = ""
            for rk, r in enumerate(_rows, 1):
                cells = "".join(
                    (f'<td>{_h(r["by_g"][i])}-{r["by_g"][i]["AB"]}</td>' if i in r["by_g"] else '<td class="na">—</td>')
                    for i in _gidx)
                _body += (f'<tr><td class="rk">{rk}</td><td class="pl">{_esc(r["pl"])}</td>{cells}'
                          f'<td class="tot">{r["H"]} / {r["AB"]}</td>'
                          + "".join(f'<td>{r[c]}</td>' for c in _count_cols)
                          + "".join(f'<td class="rate">{_fmt_rate(r[c], r["AB"] if c == "SLG" else r["PA"] if c == "OBP" else r["AB"])}</td>'
                                    for c in _rate_cols)
                          + f'<td class="avg">{_fmt_avg(r["H"], r["AB"])}</td></tr>')
            st.markdown(f'<div class="sum-wrap"><table class="sum-table"><thead><tr><th class="rk">#</th>'
                        f'<th class="pl">Player</th>{_head}<th>Total (H/AB)</th>{"".join(f"<th>{c}</th>" for c in _count_cols + _rate_cols)}<th class="avg">AVG</th></tr></thead>'
                        f'<tbody>{_body}</tbody></table></div>', unsafe_allow_html=True)

            # team totals and per game
            _tH, _tAB = sum(r["H"] for r in _rows), sum(r["AB"] for r in _rows)
            _tsum = {k: sum(s_[k] for r in _rows for s_ in r["by_g"].values())
                     for k in ("AB", "1B", "2B", "3B", "HR_OTF", "HR_ITP", "BB", "SF")}
            _td = add_derived(pd.DataFrame([_tsum]), walks_as_hits).iloc[0]
            _gstats = []
            for i, g in enumerate(_tg):
                h = sum(_h(r["by_g"][i]) for r in _rows if i in r["by_g"]); ab = sum(r["by_g"][i]["AB"] for r in _rows if i in r["by_g"])
                _gstats.append((i, h, ab, h / ab if ab else 0))
            _best = max(_gstats, key=lambda x: x[3]) if _gstats else None
            _gm = "".join(f'<tr class="{"best" if _best and i == _best[0] else ""}"><td>Game {i + 1}</td>'
                          f'<td>{h} / {ab}</td><td>{_fmt_avg(h, ab)}</td></tr>' for i, h, ab, _ in _gstats)

            # leaders: AVG among players with enough at-bats in this tournament
            _need = qual_min_ab(len(_tg))
            _q = [r for r in _rows if r["AB"] >= _need]
            def _lead(rows, key, fmt):
                if not rows:
                    return "—"
                top = max(rows, key=key); v = key(top)
                if v <= 0:
                    return "—"
                names = [r["pl"] for r in rows if key(r) == v]
                return f'{_esc(", ".join(names[:2]))}{" +" + str(len(names) - 2) if len(names) > 2 else ""} – {fmt(top)}'
            _q_sorted = sorted(_q, key=lambda r: (-r["avg"], -r["H"]))
            _second = ([r for r in _q_sorted if r["avg"] < _q_sorted[0]["avg"]] or [None])[0] if _q_sorted else None
            _leads = [
                ("🏆", "Highest AVG", _lead(_q, lambda r: r["avg"], lambda r: _fmt_avg(r["H"], r["AB"]))),
                ("🎯", "Most hits", _lead(_rows, lambda r: r["H"], lambda r: str(r["H"]))),
                ("⭐", "2nd highest AVG", (f'{_esc(_second["pl"])} – {_fmt_avg(_second["H"], _second["AB"])}' if _second else "—")),
                ("💣", "Most HR", _lead(_rows, lambda r: r["HR"], lambda r: str(r["HR"]))),
                ("🏃", "Most RBI", _lead(_rows, lambda r: r["RBI"], lambda r: str(r["RBI"]))),
                ("📈", "Best team game", (f'Game {_best[0] + 1} – {_fmt_avg(_best[1], _best[2])}' if _best else "—")),
            ]
            _lead_html = "".join(f'<div class="row"><span class="ic">{ic}</span><span class="lab">{lab}</span>'
                                 f'<span class="val">{val}</span></div>' for ic, lab, val in _leads)
            st.markdown(
                '<div class="sum-cards">'
                '<div class="sum-card"><h4>Team Summary</h4><div class="sum-tiles">'
                f'<div class="sum-tile hi"><div class="k">Team AVG</div><div class="v">{_fmt_avg(_tH, _tAB)}</div></div>'
                + "".join(f'<div class="sum-tile"><div class="k">Team {c}</div><div class="v">{_fmt_rate(_td[c], _tAB)}</div></div>'
                          for c in _rate_cols)
                + f'<div class="sum-tile"><div class="k">Total Hits</div><div class="v">{_tH}</div></div>'
                f'<div class="sum-tile"><div class="k">Total At-Bats</div><div class="v">{_tAB}</div></div></div></div>'
                '<div class="sum-card"><h4>Team AVG by Game</h4><table class="sum-mini"><tr><th>Game</th><th>Hits / AB</th>'
                f'<th>AVG</th></tr>{_gm}</table></div>'
                f'<div class="sum-card"><h4>Tournament Leaders</h4><div class="sum-lead">{_lead_html}</div></div>'
                '</div>', unsafe_allow_html=True)
            st.caption(f"Hits / at-bats per game. Highest AVG needs {_need}+ at-bats in this tournament "
                       f"({QUAL_AB_PER_GAME:g} per game). "
                       + ("Walks count as hits (sidebar setting)." if walks_as_hits else
                          "Walks don't count as hits or at-bats; turn on \"Walks count as hits\" in the sidebar to count them."))

            # the whole summary as one image: every column, no scrolling, ready to share
            import html as _html
            _tobj = next(t for t in _t_with_games if t["id"] == _sel)
            _tw, _tl = sum(g["result"] == "W" for g in _tg), sum(g["result"] == "L" for g in _tg)
            _dates = sorted({g["date"] for g in _tg})
            _span = pd.Timestamp(_dates[0]).strftime("%b %-d") + (
                "" if len(_dates) == 1 else " – " + pd.Timestamp(_dates[-1]).strftime("%b %-d")) + pd.Timestamp(_dates[-1]).strftime(", %Y")
            _export = {
                "title": f"{active_team_name} · {_tobj['name']}",
                "subtitle": " · ".join(x for x in (f"Record {_tw}-{_tl}", _tobj.get("finish"), _tobj.get("location"), _span) if x),
                "game_heads": [(f"Game {i + 1}", f'{g["result"]} {g["team_runs"]}-{g["opp_runs"]} '
                                f'{"vs" if g.get("home_away") != "Away" else "@"} {g["opponent"]}') for i, g in enumerate(_tg) if i in _gidx],
                "cols": _count_cols, "rate_cols": _rate_cols,
                "rows": [{"rank": rk, "name": r["pl"],
                          "games": [f'{_h(r["by_g"][i])}-{r["by_g"][i]["AB"]}' if i in r["by_g"] else "—" for i in _gidx],
                          "h_ab": f'{r["H"]}/{r["AB"]}', "cols": [str(r[c]) for c in _count_cols],
                          "rates": [_fmt_rate(r[c], r["PA"] if c == "OBP" else r["AB"]) for c in _rate_cols],
                          "avg": _fmt_avg(r["H"], r["AB"])} for rk, r in enumerate(_rows, 1)],
                "tiles": [("Team AVG", _fmt_avg(_tH, _tAB), True)]
                         + [(f"Team {c}", _fmt_rate(_td[c], _tAB), False) for c in _rate_cols]
                         + [("Total Hits", _tH, False), ("Total At-Bats", _tAB, False)],
                "by_game": [(f"Game {i + 1}", f"{h} / {ab}", _fmt_avg(h, ab), bool(_best and i == _best[0]))
                            for i, h, ab, _ in _gstats],
                "leaders": [(lab, _html.unescape(val)) for _, lab, val in _leads],
                "note": ("Hits-at-bats per game. Walks count as hits." if walks_as_hits else
                         "Hits-at-bats per game. Walks don't count as hits or at-bats.")
                        + f" Highest AVG needs {_need}+ AB.  reapers-stats.streamlit.app",
            }
            _png = _summary_png(json.dumps(_export, default=str))
            _fname = (re.sub(r"[^a-z0-9]+", "-", _tobj["name"].lower()).strip("-")
                      + ("-summary-condensed.png" if _condensed else "-summary.png"))
            # Instagram story: tall 9:16, always the condensed columns in large type
            # story table: each game's hits-at-bats, then the tournament H/AB and AVG
            _story = dict(_export, cols=["HR", "RBI"], rate_cols=["OPS"],
                          game_heads=[(f"Game {i + 1}", f'{g["result"]} {g["team_runs"]}-{g["opp_runs"]}') for i, g in enumerate(_tg)],
                          rows=[{"rank": rk, "name": r["pl"],
                                 "games": [f'{_h(r["by_g"][i])}-{r["by_g"][i]["AB"]}' if i in r["by_g"] else "—"
                                           for i in range(len(_tg))],
                                 "h_ab": f'{r["H"]}/{r["AB"]}', "cols": [str(r["HR"]), str(r["RBI"])],
                                 "rates": [_fmt_rate(r["OPS"], r["AB"])],
                                 "avg": _fmt_avg(r["H"], r["AB"])} for rk, r in enumerate(_rows, 1)],
                          tiles=[("Team AVG", _fmt_avg(_tH, _tAB), True), ("Team OPS", _fmt_rate(_td["OPS"], _tAB), False),
                                 ("Record", f"{_tw}-{_tl}", False)],
                          leaders=[x for x in _export["leaders"] if x[0] != "2nd highest AVG"])
            _story_img = _story_png(json.dumps(_story, default=str))
            _b1, _b2 = st.columns(2)
            _b1.download_button("📸 Save summary as image", _png, _fname, "image/png", type="primary",
                                use_container_width=True,
                                help="One wide picture with every column and the team cards, ready to send.")
            _b2.download_button("📱 Save for IG story", _story_img, _fname.replace("-summary", "-story")
                                .replace("-condensed", ""), "image/png", type="primary", use_container_width=True,
                                help="Tall 9:16 picture sized for an Instagram story, with large text.")
            with st.expander("Preview the images"):
                st.image(_png, caption="Summary image", use_container_width=True)
                st.image(_story_img, caption="IG story", width=320)

# ═══════════════════════════════════════════════════════════════════════════════
# PAGE: ROSTER
# ═══════════════════════════════════════════════════════════════════════════════

elif page == "🧢 My Stats":
    st.markdown("## 🧢 My Stats")
    if pg.empty:
        st.info("No games for this selection yet.")
        st.stop()

    _names = sorted(pg["player"].unique(), key=str.lower)
    _qp = st.query_params.get("player", "")
    if st.session_state.get("mystats_player") not in _names:
        st.session_state["mystats_player"] = _qp if _qp in _names else _names[0]
    _me = st.selectbox("Pick your name", _names, key="mystats_player")
    st.query_params["player"] = _me
    st.caption("Tip: bookmark this page after picking your name and it will open on your stats.")

    _row = totals[totals["player"] == _me].iloc[0]
    _pos = next((", ".join(p.get("positions") or []) for p in roster_data.get("players", []) if p["name"] == _me), "")
    _scope = "All games" if not active_tournament_id and not active_event else (
        next((t["name"] for t in tournaments if t["id"] == active_tournament_id), active_event))
    _c_av, _c_nm = st.columns([1, 4])
    _c_av.markdown(_avatar_html(_me), unsafe_allow_html=True)
    _c_nm.markdown(f"### {_me}" + (f" · {_pos}" if _pos else ""))
    _c_nm.caption(f"{_scope} · change the Event / Tournament filter in the sidebar to narrow this down.")
    _me_entry = next((p for p in roster_data.get("players", []) if p["name"] == _me), None)
    with _c_nm.expander("#️⃣ Jersey number (team login)"):
        if _me_entry is None:
            st.caption(f"{_me} isn't on the roster, so there's nowhere to save a number.")
        elif _team_gate("mynum"):
            _num = st.text_input("Number", value=_me_entry.get("number", ""), max_chars=2, key=f"num_{_me}",
                                 help="0–99. 0 and 00 are different numbers. Leave blank to clear it.").strip()
            if st.button("Save number", key="num_save"):
                if _num and not _num.isdigit():
                    st.error("Use digits only, like 7 or 00.")
                else:
                    if _num:
                        _me_entry["number"] = _num
                    else:
                        _me_entry.pop("number", None)
                    save_roster(roster_data, active_team_id)
                    st.success("Number saved." if _num else "Number cleared.")
                    st.rerun()
    def _kpis(items):
        st.markdown('<div class="kpi-grid">' + "".join(
            f'<div class="kpi-card"><div class="label">{it[0]}</div><div class="value">{it[1]}</div>'
            + (f'<div class="hint">{it[2]}</div>' if len(it) > 2 and it[2] else "") + "</div>"
            for it in items) + "</div>", unsafe_allow_html=True)

    st.markdown("##### 🃏 Player card")
    _card_slot = st.container()  # filled in once team-leader categories are known (below)

    with st.expander("✂️ Crop or change photo (team login)"):
        if _team_gate("mystats"):
            import base64, io
            from PIL import Image
            _photo, _orig = _player_photo(_me), _player_photo_original(_me)
            _up = st.file_uploader("Upload a new photo (optional)", type=["jpg", "jpeg", "png", "webp"],
                                   key=f"pp_{_me}")
            _saved_crop = (_me_entry or {}).get("photo_crop")
            if _up is not None:
                _src, _sid, _dflt = _upload_src(_up.file_id, _up.getvalue()), _up.file_id, None
            elif _orig.exists():  # re-crop from the full original
                _sid = f"orig{_file_ver(_orig)}"
                _src, _dflt = _upload_src(_sid, _orig.read_bytes()), _saved_crop
            elif _photo.exists():  # older photo with no original: can zoom in and move within it
                _sid = f"cur{_file_ver(_photo)}"
                _src, _dflt = _upload_src(_sid, _photo.read_bytes()), [1.0, 50, 50]
            else:
                _src = None
            _crop = None
            if _src is None:
                st.caption("No photo yet. Upload one above, then crop it here.")
            else:
                _w, _h = _src.size
                st.caption("Zoom in, then slide to frame yourself. The preview shows the round photo and the card.")
                _z0, _x0, _y0 = _dflt or [1.0, 50, 35 if _h > _w else 50]
                _ck = f"{_me}_{_sid}"  # a different photo → sliders start fresh
                _z = st.slider("🔍 Zoom", 1.0, 4.0, float(_z0), 0.05, key=f"crop_z_{_ck}")
                _x = st.slider("↔ Left / right", 0, 100, int(_x0), disabled=_w <= _h and _z == 1.0, key=f"crop_x_{_ck}")
                _y = st.slider("↕ Up / down", 0, 100, int(_y0), disabled=_h <= _w and _z == 1.0, key=f"crop_y_{_ck}")
                _crop = _square_crop(_src, _z, _x, _y).resize((600, 600), Image.LANCZOS)
                _pb = io.BytesIO()
                _crop.resize((300, 300), Image.LANCZOS).save(_pb, "JPEG", quality=85)
                _pu = "data:image/jpeg;base64," + base64.b64encode(_pb.getvalue()).decode()
                st.markdown(
                    '<div style="display:flex;gap:18px;align-items:flex-end;flex-wrap:wrap;margin:4px 0 10px">'
                    f'<div style="text-align:center"><img class="avatar" src="{_pu}" style="width:120px;height:120px">'
                    '<div style="font-size:11px;opacity:0.6;margin-top:4px">Round photo</div></div>'
                    f'<div style="text-align:center"><div style="width:120px;height:139px;border-radius:10px;'
                    f'border:3px solid #e8789f;background:#272d3d url({_pu}) center 30% / cover no-repeat"></div>'
                    '<div style="font-size:11px;opacity:0.6;margin-top:4px">Player card</div></div></div>',
                    unsafe_allow_html=True)
                if _up is None and not _orig.exists():
                    st.caption("This photo was saved before cropping existed, so you can zoom in and move but "
                               "not zoom out. Upload it again to get the full picture back.")
            if st.button("Save photo", disabled=_crop is None, key="pp_save", type="primary"):
                PLAYERS_DIR.mkdir(parents=True, exist_ok=True)
                if _up is not None:  # keep the full upload so it can be re-cropped later
                    _ob = io.BytesIO()
                    _src.save(_ob, "JPEG", quality=85)
                    _orig.parent.mkdir(parents=True, exist_ok=True)
                    _orig.write_bytes(_ob.getvalue())
                    _github_sync(_orig, _ob.getvalue())
                _buf = io.BytesIO()
                _crop.save(_buf, "JPEG", quality=88)
                _photo.write_bytes(_buf.getvalue())
                _github_sync(_photo, _buf.getvalue())
                if _me_entry is not None and (_up is not None or _orig.exists()):
                    _me_entry["photo_crop"] = [round(_z, 2), _x, _y]
                    save_roster(roster_data, active_team_id)
                st.success("Photo saved.")
                st.rerun()

    _r3 = lambda k: f"{_row[k]:.3f}"
    _kpis([("Games", int(_row["G"])), ("AVG", _r3("AVG")), ("OBP", _r3("OBP")), ("SLG", _r3("SLG")), ("OPS", _r3("OPS"))])
    _kpis([("Hits", int(_row["H"])), ("Home runs", int(_row["HR"])), ("RBI", int(_row["RBI"])),
           ("Runs", int(_row["R"])), ("Walks", int(_row["BB"]))])

    _sk_cache = _cached_streaks(all_games, (*_data_ver, walks_as_hits))
    _st = _sk_cache.get(_me) or player_streaks(all_games, _me, walks_as_hits)

    def _sp(sk, unit):
        cur = f"since {sk['current_since']}" if sk["current"] else "no active streak"
        sp = sk["best_span"]
        best = "" if not sp else (sp[0] if sp[0] == sp[1] else f"{sp[0]} – {sp[1]}")
        return cur, best

    st.markdown("##### 🔥 Hit streaks")
    _gc, _gb = _sp(_st["games"], "games")
    _ac, _ab = _sp(_st["abs"], "at-bats")
    _kpis([("Current game streak", _st["games"]["current"], _gc),
           ("Longest game streak", _st["games"]["best"], _gb),
           ("Current at-bat streak", _st["abs"]["current"], _ac),
           ("Longest at-bat streak", _st["abs"]["best"], _ab)])
    st.caption("Streaks use all games, not the filter. Walks and sac flies don't count as at-bats, so they "
               "don't break a streak. Games you missed or had no at-bats in are skipped.")

    st.markdown("##### 🏅 Where you rank on the team")
    _min_ab = qual_min_ab(len(games))
    _qual = totals[totals["AB"] >= _min_ab].set_index("player")
    _all = totals.set_index("player")
    _sk_all = {p: _sk_cache.get(p) or player_streaks(all_games, p, walks_as_hits) for p in _all.index}
    _streak_df = pd.DataFrame({"GSTREAK": {p: v["games"]["best"] for p, v in _sk_all.items()},
                               "ABSTREAK": {p: v["abs"]["best"] for p, v in _sk_all.items()}})
    _cats = [("AVG", "Batting average", True, "{:.3f}", _qual), ("OBP", "On-base %", True, "{:.3f}", _qual),
             ("SLG", "Slugging", True, "{:.3f}", _qual), ("OPS", "OPS", True, "{:.3f}", _qual),
             ("H", "Hits", False, "{:.0f}", _all), ("2B", "Doubles", False, "{:.0f}", _all),
             ("3B", "Triples", False, "{:.0f}", _all), ("HR", "Home runs", False, "{:.0f}", _all),
             ("XBH", "Extra-base hits", False, "{:.0f}", _all), ("TB", "Total bases", False, "{:.0f}", _all),
             ("RBI", "RBI", False, "{:.0f}", _all), ("R", "Runs", False, "{:.0f}", _all),
             ("BB", "Walks", False, "{:.0f}", _all),
             ("GSTREAK", "Longest game hit streak", False, "{:.0f}", _streak_df),
             ("ABSTREAK", "Longest at-bat hit streak", False, "{:.0f}", _streak_df)]
    _rows, _chips, _leads = [], [], []
    for _col, _lab, _is_rate, _fmt, _src in _cats:
        _ser = _src[_col]
        if _me not in _ser.index:
            _rows.append({"Category": _lab, "You": "—", "Rank": f"needs {_min_ab}+ AB", "Team leader": ""})
            continue
        _v = _ser[_me]
        _rank = int((_ser > _v).sum()) + 1
        _tied = int((_ser == _v).sum()) > 1
        _top = _ser.max()
        _ldrs = ", ".join(_ser[_ser == _top].index[:3])
        _rk_txt = ("T-" if _tied else "") + f"#{_rank} of {len(_ser)}"
        _rows.append({"Category": _lab, "You": _fmt.format(_v), "Rank": _rk_txt,
                      "Team leader": f"{_ldrs} ({_fmt.format(_top)})"})
        if _rank <= 5 and _v > 0:
            _medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(_rank, "")
            _chips.append((_rank, f'<span class="badge{" green" if _rank == 1 else ""}">{_medal} {_lab} · '
                                  f'{"T-" if _tied else ""}#{_rank}</span>'))
        if _rank == 1 and _v > 0:
            _leads.append(_lab)
    if _me in _qual.index:
        _card_ranks = {k: rank_label(_qual[k], _me) for k in
                       ["AVG", "OBP", "OPS", "G", "AB", "H", "HR", "RBI", "R", "2B", "3B", "BB"]}
        _qnote = f"Ranked among {len(_qual)} players with {_min_ab}+ AB"
    else:
        _card_ranks = {}
        _qnote = f"Not ranked yet: needs {_min_ab} AB ({int(_row['AB'])} so far)"
    _num = (_me_entry or {}).get("number", "")
    _card_slot.markdown(_player_card_html(_me, _pos, active_team_name, _scope, _row, _st, _leads,
                                          _card_ranks, _qnote, _num), unsafe_allow_html=True)
    with _card_slot:
        _, _share_col, _ = st.columns([1, 2, 1])
        with _share_col:
            _share_key = f"share_{_me}"
            if st.button("🎬 Make a shareable card", key=f"{_share_key}_btn", use_container_width=True,
                         help="A looping animation of your card (front 3 s, flip, back 3 s) to download and send."):
                st.session_state[_share_key] = True
            if st.session_state.get(_share_key):
                _photo = _player_photo(_me)
                _d = {"name": _me, "positions": _pos, "team": active_team_name, "number": _num, "scope": _scope,
                      "cells": [(k, v, _card_ranks.get(k, ""), hi) for k, v, hi in _card_cells(_row)],
                      "streaks": {"games": _st["games"]["best"], "abs": _st["abs"]["best"]},
                      "leads": _leads, "qual_note": _qnote,
                      "photo": str(_photo) if _photo.exists() else "", "logo": str(LOGO_FILE) if LOGO_FILE.exists() else ""}
                _key = json.dumps([_d, _file_ver(_photo), _file_ver(LOGO_FILE)], default=str)
                with st.spinner("Making your card… (a few seconds)"):
                    _gif, _mp4 = _card_media(_key, _d)
                # GIF preview: it animates in every browser, where autoplaying video can be blocked
                st.markdown(f'<img src="data:image/gif;base64,{base64.b64encode(_gif).decode()}" '
                            f'alt="{_me} card animation" style="width:100%;border-radius:12px">', unsafe_allow_html=True)
                _fn = re.sub(r"[^a-z0-9]+", "-", _me.lower()).strip("-") + "-reapers-card"
                _dl1, _dl2 = st.columns(2)
                _dl1.download_button("⬇️ GIF", _gif, f"{_fn}.gif", "image/gif", use_container_width=True,
                                     key=f"{_share_key}_gif", help="Plays automatically in texts and group chats.")
                if _mp4:
                    _dl2.download_button("⬇️ Video (MP4)", _mp4, f"{_fn}.mp4", "video/mp4", use_container_width=True,
                                         key=f"{_share_key}_mp4", help="Sharper. Best for Instagram or WhatsApp status.")
                st.caption("On a phone: download it, then share from your Photos or Files app.")
    if _leads:
        st.markdown("**👑 Leads the team in:** " + ", ".join(_leads))
    if _chips:
        st.markdown('<div class="badges" style="display:flex;gap:8px;flex-wrap:wrap;margin:6px 0 10px">'
                    + "".join(c for _, c in sorted(_chips, key=lambda x: x[0])) + "</div>", unsafe_allow_html=True)
    else:
        st.caption("No top-5 finishes yet in this selection. Keep swinging!")
    with st.expander("See every category"):
        st.dataframe(pd.DataFrame(_rows), hide_index=True, use_container_width=True)
    st.caption(f"Top 5 shown. Rate stats (AVG, OBP, SLG, OPS) only rank players with {_min_ab}+ at-bats "
               f"({QUAL_AB_PER_GAME:g} per team game in this selection). Streak ranks use all games. Ties share a rank.")

    _pp = pg[pg["player"] == _me].sort_values("game_id")
    _sumc = [c for c in ["AB", "1B", "2B", "3B", "HR_OTF", "HR_ITP", "BB", "SF", "R", "RBI", "K"] if c in _pp.columns]

    st.markdown("##### 🏆 Trophy case")
    _awards = _cached_awards(all_games, tournaments, (*_data_ver, walks_as_hits)).get(_me, [])
    if not _awards:
        st.caption("No trophies yet. Finish top 3 on the team in a tournament (hits, HR, RBI, AVG and more) to earn one.")
    else:
        from html import escape as _esc
        _cnt = {k: sum(a["place"] == k for a in _awards) for k in (1, 2, 3)}
        st.markdown('<div class="trophy-sum">' + "".join(
            f'<span class="pill">{MEDALS[k]} {_cnt[k]}</span>' for k in (1, 2, 3))
            + (lambda n: f'<span class="pill">{n} tournament{"" if n == 1 else "s"}</span></div>')(
                len({a["tid"] for a in _awards})),
            unsafe_allow_html=True)
        _html = ""
        for _tid in dict.fromkeys(a["tid"] for a in _awards):
            _ta = sorted((a for a in _awards if a["tid"] == _tid), key=lambda a: (a["place"], not a["rate"]))
            _html += (f'<div class="trophy-t">{_esc(_ta[0]["tname"])}</div><div class="trophy-grid">' + "".join(
                f'<div class="trophy p{a["place"]}"><div class="m">{MEDALS[a["place"]]}</div>'
                f'<div class="ti">{_esc(a["title"])}</div><div class="v">{a["value"]}</div></div>' for a in _ta)
                + "</div>")
        st.markdown(_html, unsafe_allow_html=True)
    st.caption(f"Top 3 on the team in each tournament. AVG, OBP, SLG and OPS need {QUAL_AB_PER_GAME:g} at-bats per "
               "game in that tournament; counting stats are open to everyone. Ties share a trophy. "
               "Covers every tournament, whatever the sidebar filter says.")

    st.markdown("##### By tournament")
    _bt = _pp.groupby("tournament_id", sort=False)[_sumc].sum()
    _bt["G"] = _pp.groupby("tournament_id", sort=False)["game_id"].nunique()
    _bt = add_derived(_bt.reset_index(), walks_as_hits)
    _tname = {t["id"]: t["name"] for t in tournaments}
    _bt.insert(0, "Tournament", _bt["tournament_id"].map(lambda t: _tname.get(t, "Regular season")))
    _bcols = [c for c in ["Tournament", "G", "AB", "H", "HR", "BB", "R", "RBI", "AVG", "OBP", "SLG", "OPS"] if c in _bt.columns]
    st.dataframe(_bt[_bcols], column_config=_fmt3(["AVG", "OBP", "SLG", "OPS"]),
                 hide_index=True, use_container_width=True)

    st.markdown("##### Trend (cumulative)")
    _cum = add_derived(_pp[_sumc].cumsum().reset_index(drop=True), walks_as_hits)
    _cum["Game"] = range(1, len(_cum) + 1)
    _long = _cum.melt(id_vars="Game", value_vars=["AVG", "OBP", "SLG"], var_name="Stat", value_name="Value")
    _tr = (alt.Chart(_long).mark_line(point=True)
           .encode(x=alt.X("Game:O", title="Game #"), y=alt.Y("Value:Q", title=None),
                   color=alt.Color("Stat:N", scale=alt.Scale(domain=["AVG", "OBP", "SLG"],
                                                             range=["#e8789f", "#7fb8e6", "#8ee8a8"])))
           .properties(height=240))
    st.altair_chart(_alt_theme(_tr, dark_mode), use_container_width=True)

    st.markdown("##### Game by game")
    _res = {g["game_id"]: (f'{g.get("result", "")} {g.get("team_runs")}–{g.get("opp_runs")}') for g in games}
    _gl = _pp.assign(Result=_pp["game_id"].map(_res))
    _glc = [c for c in ["date", "event", "opponent", "Result", "AB", "H", "2B", "3B", "HR", "BB", "R", "RBI"] if c in _gl.columns]
    st.dataframe(_gl[_glc].sort_values("date", ascending=False), hide_index=True, use_container_width=True)

elif page == "👥 Roster":
    st.markdown(f"## 👥 Roster — {active_team_name}")

    players = roster_data.get("players", [])

    if "editing_player" not in st.session_state:
        st.session_state.editing_player = None

    if players:
        for i, p in enumerate(players):
            if st.session_state.editing_player == i:
                c1, c2, c3 = st.columns([3, 1, 1])
                new_name = c1.text_input(
                    "Name", value=p["name"], key=f"edit_nm_{i}",
                    label_visibility="collapsed"
                )
                if c2.button("Save", key=f"save_p_{i}"):
                    stripped = new_name.strip()
                    if stripped and stripped.lower() != p["name"].lower() and stripped.lower() in {x["name"].lower() for j, x in enumerate(players) if j != i}:
                        st.error(f"{stripped} already exists.")
                    elif stripped:
                        players[i]["name"] = stripped
                        save_roster(roster_data, active_team_id)
                        st.session_state.editing_player = None
                        st.rerun()
                if c3.button("Cancel", key=f"cancel_p_{i}"):
                    st.session_state.editing_player = None
                    st.rerun()
            else:
                c1, c2, c3 = st.columns([3, 1, 1])
                c1.markdown(f"**{p['name']}**")
                if c2.button("✏️ Edit", key=f"edit_p_{i}"):
                    st.session_state.editing_player = i
                    st.rerun()
                if c3.button("✕", key=f"del_p_{i}"):
                    players.pop(i)
                    save_roster(roster_data, active_team_id)
                    st.rerun()
    else:
        st.info("No players on the roster yet.")

    st.markdown("---")
    st.markdown("#### Add Player")

    with st.form("add_player"):
        new_name = st.text_input("Name")
        if st.form_submit_button("Add Player"):
            if not new_name.strip():
                st.error("Name is required.")
            elif new_name.strip().lower() in {p["name"].lower() for p in players}:
                st.error(f"{new_name} is already on the roster.")
            else:
                players.append({"name": new_name.strip()})
                save_roster(roster_data, active_team_id)
                st.success(f"Added {new_name.strip()}.")
                st.rerun()

# ═══════════════════════════════════════════════════════════════════════════════
# PAGE: LOG GAME
# ═══════════════════════════════════════════════════════════════════════════════

elif page == "⚾ Log Game":
    st.markdown("## ⚾ Log Game")

    if not player_names:
        st.warning("Add players to the roster first.")
        st.stop()

    if "lg_game" not in st.session_state:
        st.session_state.lg_game = None

    # ── Create new game ───────────────────────────────────────────────────────────

    if st.session_state.lg_game is None:
        game_mode = st.radio(
            "Mode",
            ["▶  Live — log as you play", "📋  Log a finished game"],
            horizontal=True, label_visibility="collapsed",
        )
        is_live = "Live" in game_mode
        st.markdown(f"#### {'Start a live game' if is_live else 'Log a finished game'}")

        tourn_list    = games_data.get("tournaments", [])
        tourn_display = [t["name"] for t in tourn_list]

        result = "W"; team_runs = 0; opp_runs = 0  # defaults for finished path

        with st.form("new_game"):
            c1, c2 = st.columns(2)
            opponent  = c1.text_input("Opponent")
            game_date = c2.date_input("Date", value=date.today())
            ha1, ha2 = st.columns(2)
            home_away = ha1.radio("Home or Away?", ["Away", "Home"], horizontal=True)
            game_type = ha2.selectbox("Type", ["tournament", "regular", "playoff", "scrimmage"])

            if not is_live:
                r1, r2, r3 = st.columns(3)
                result    = r1.selectbox("Result", ["W", "L", "T"])
                team_runs = r2.number_input("Your runs", min_value=0, value=0, step=1)
                opp_runs  = r3.number_input("Opp runs",  min_value=0, value=0, step=1)

            default_tidx = 0
            if active_tournament_id:
                for i, t in enumerate(tourn_list):
                    if t["id"] == active_tournament_id:
                        default_tidx = i; break

            if tourn_display:
                tourn_choice = st.selectbox(
                    "Tournament", tourn_display + ["+ New tournament"],
                    index=default_tidx,
                )
            else:
                tourn_choice = "+ New tournament"
                st.caption("No tournaments yet — create one below.")

            new_tourn_name = new_tourn_year = ""
            if tourn_choice == "+ New tournament" or not tourn_display:
                nc1, nc2 = st.columns(2)
                new_tourn_name = nc1.text_input("Tournament name", placeholder="e.g. Summer 2026")
                new_tourn_year = nc2.text_input("Year", value=str(date.today().year))

            go = st.form_submit_button("▶ Start Game" if is_live else "Create Game →")

        if go:
            if not opponent.strip():
                st.error("Opponent name is required.")
            elif tourn_choice == "+ New tournament" and not new_tourn_name.strip():
                st.error("Tournament name is required.")
            else:
                if tourn_choice == "+ New tournament":
                    tourn_id = _slug(new_tourn_name.strip(), {t["id"] for t in tourn_list})
                    tourn_list.append({
                        "id": tourn_id, "name": new_tourn_name.strip(),
                        "year": new_tourn_year.strip() or str(date.today().year),
                    })
                    games_data["tournaments"] = tourn_list
                    save_games_data(games_data, active_team_id)
                    st.session_state.active_tournament_id = tourn_id
                else:
                    tourn_id = next(t["id"] for t in tourn_list if t["name"] == tourn_choice)

                ids = [g["game_id"] for g in all_games]
                new_id = max(ids) + 1 if ids else 1
                st.session_state.lg_game = {
                    "game_id":   new_id,
                    "date":      str(game_date),
                    "opponent":  opponent.strip(),
                    "result":    None if is_live else result,
                    "team_runs": None if is_live else int(team_runs),
                    "opp_runs":  None if is_live else int(opp_runs),
                    "type":      game_type,
                    "live_mode":  is_live,
                    "home_away":  home_away,
                    "tournament_id": tourn_id,
                    "current_inning": 1,
                    "lineup":        [],
                    "bench_players": [],
                    "substitutions": [],
                    "plate_appearances": [],
                }
                st.session_state.lg_current_inning = 1
                st.rerun()

    # ── In-progress / editing ─────────────────────────────────────────────────────

    else:
        g = st.session_state.lg_game
        editing_id = st.session_state.get("editing_game_id")
        g_tourn    = next((t["name"] for t in tournaments if t["id"] == g.get("tournament_id", "")), "")

        # Live score strip (always editable for live games)
        if g.get("live_mode"):
            st.markdown(
                f"<div style='padding:8px 0;font-size:16px;font-weight:700'>"
                f"🔴 <span style='color:#e8789f'>LIVE</span>"
                f" vs {g['opponent']}"
                f"{'  ·  ' + g_tourn if g_tourn else ''}"
                f"<span style='opacity:0.45;font-size:12px;margin-left:8px'>{g['date']}</span></div>",
                unsafe_allow_html=True,
            )
        else:
            mode_label = "Editing" if editing_id else "In progress"
            score_str  = f"{g.get('result','?')} {g.get('team_runs','?')}–{g.get('opp_runs','?')}"
            st.markdown(
                f'<div class="recap">'
                f'<div class="title">{mode_label} · {g["date"]}'
                f'{("  ·  " + g_tourn) if g_tourn else ""}</div>'
                f'<div class="score">{score_str} vs {g["opponent"]}</div>'
                f'</div>',
                unsafe_allow_html=True,
            )

        tab_lu, tab_ab, tab_sv = st.tabs(["1 · Lineup", "2 · Scoresheet", "3 · Review & Save"])

        # ── Tab 1: Lineup ─────────────────────────────────────────────────────────

        with tab_lu:
            # Seed lineup/bench from roster on first open
            if not g["lineup"] and not g.get("bench_players"):
                g["lineup"]        = [{"order": i + 1, "player": p} for i, p in enumerate(player_names)]
                g["bench_players"] = []

            lineup_players = [s["player"] for s in sorted(g["lineup"], key=lambda x: x["order"])]
            bench_players  = list(g.get("bench_players", []))

            # Any new roster players land on bench by default
            for p in player_names:
                if p not in lineup_players and p not in bench_players:
                    bench_players.append(p)
            g["bench_players"] = bench_players

            st.markdown("**Batting order** — drag to reorder")
            _lu_key = "ls_" + "_".join(p[:5].replace(" ", "") for p in lineup_players)
            new_order = sort_items(lineup_players, direction="vertical", key=_lu_key)
            if new_order != lineup_players:
                g["lineup"] = [{"order": i + 1, "player": p}
                                for i, p in enumerate(new_order)]
                st.rerun()

            if lineup_players:
                bench_sel = st.pills(
                    "Tap a player to bench them",
                    lineup_players,
                    key="lu_bench_sel",
                )
                if bench_sel:
                    g["lineup"] = [{"order": j + 1, "player": x["player"]}
                                   for j, x in enumerate(
                                       sorted([x for x in g["lineup"]
                                               if x["player"] != bench_sel],
                                              key=lambda x: x["order"]))]
                    bench_players.append(bench_sel)
                    g["bench_players"] = bench_players
                    st.session_state.pop("lu_bench_sel", None)
                    st.rerun()

            if bench_players:
                st.markdown("---")
                st.markdown("**Bench**")
                for player in bench_players:
                    lc, rc = st.columns([5, 1])
                    lc.markdown(f"<div style='padding:7px 0;opacity:0.5'>{player}</div>",
                                unsafe_allow_html=True)
                    if rc.button("⬆", key=f"to_lineup_{player}", help="Add to lineup"):
                        bench_players.remove(player)
                        g["bench_players"] = bench_players
                        next_ord = max((x["order"] for x in g["lineup"]), default=0) + 1
                        g["lineup"].append({"order": next_ord, "player": player})
                        st.rerun()

        # ── Tab 2: Scoresheet ─────────────────────────────────────────────────────

        with tab_ab:
            pas = g["plate_appearances"]

            # cur_inn must be known before lineup computation (subs are inning-aware)
            if "lg_current_inning" not in st.session_state:
                st.session_state.lg_current_inning = g.get("current_inning", 1)
            cur_inn = st.session_state.lg_current_inning

            lineup_order = _active_lineup_at(g["lineup"], g["substitutions"], cur_inn)
            order_map    = {p: (i + 1) for i, p in enumerate(lineup_order)}
            _known_all   = ([s["player"] for s in g["lineup"]]
                            + g.get("bench_players", [])
                            + [s["in"] for s in g["substitutions"]])
            _seen_set    = set()
            bench_ab     = [p for p in _known_all
                            if p not in set(lineup_order)
                            and not (p in _seen_set or _seen_set.add(p))]

            CELL_SHORT = {
                "1B":"1B","2B":"2B","3B":"3B","HR_OTF":"HR","HR_ITP":"ITP",
                "BB":"BB","K":"K","OUT":"OUT","FC":"FC","E":"E","DP":"DP","SF":"SF",
                "TP":"TP",
            }
            _OUTCOME_ROWS = [
                ["1B",    "2B",  "3B",  "HR_OTF"      ],
                ["BB",  "FC",  "E",   "HR_ITP"       ],
                ["OUT",   "K",   "DP",  "SF",  "TP"   ],
            ]
            _BTN_LABEL         = {k: CELL_SHORT[k] for k in CELL_SHORT}
            _BTN_LABEL["DP"]   = "DP (2)"
            _BTN_LABEL["TP"]   = "TP (3)"
            _ROW_CAPTION       = ["Hits", "On Base", "Outs"]

            # ── At-bat dialog ──────────────────────────────────────────────────────
            @st.dialog("Log At-Bat")
            def _ab_dialog(sel_player, sel_inning, existing, pa_count_in_inn):
                pa_label = f"PA #{pa_count_in_inn + 1} this inning" if existing is None else "Edit at-bat"
                cell_key = (f"{sel_player}__{sel_inning}__"
                            f"{existing['pa_num'] if existing else 'new'}")
                out_key    = f"dlg_out_{cell_key}"
                bases_key  = f"dlg_bases_{cell_key}"
                outat_key  = f"dlg_outat_{cell_key}"
                if out_key not in st.session_state:
                    st.session_state[out_key] = existing["outcome"] if existing else None
                if bases_key not in st.session_state:
                    _def_b = OUTCOME_BASES.get(existing["outcome"], 0) if existing else 0
                    st.session_state[bases_key] = existing.get("bases_reached", _def_b) if existing else 0
                if outat_key not in st.session_state:
                    st.session_state[outat_key] = existing.get("out_at", []) if existing else []

                cur_code = st.session_state[out_key]
                cur_name = OUTCOME_DISPLAY.get(cur_code, "") if cur_code else ""
                status_html = (
                    f"<span style='background:rgba(232,120,159,0.18);color:#f0a0bc;"
                    f"padding:3px 10px;border-radius:99px;font-size:13px;font-weight:700'>"
                    f"{cur_name}</span>" if cur_code else
                    "<span style='opacity:0.45;font-size:13px'>— select below —</span>"
                )
                st.markdown(
                    f"<div style='margin-bottom:14px'>"
                    f"<div style='font-size:20px;font-weight:800;margin-bottom:4px'>"
                    f"<span style='color:#e8789f'>{sel_player}</span>"
                    f"&nbsp;<span style='opacity:0.4;font-size:14px'>Inn {sel_inning} · {pa_label}</span></div>"
                    f"{status_html}</div>",
                    unsafe_allow_html=True,
                )

                # Outs already recorded this inning (excluding the current PA if editing)
                _dlg_outs = sum(
                    (1 if p.get("outcome") == "FC"
                     or (p.get("outcome") in HIT_CODES and p.get("fc_out_player"))
                     else OUT_WEIGHTS.get(p.get("outcome"), 0))
                    for p in pas if p.get("inning") == sel_inning
                )
                if existing:
                    _ex_oc = existing.get("outcome", "")
                    _ex_w  = (1 if _ex_oc == "FC"
                              or (_ex_oc in HIT_CODES and existing.get("fc_out_player"))
                              else OUT_WEIGHTS.get(_ex_oc, 0))
                    _dlg_outs -= _ex_w

                for row_idx, row_codes in enumerate(_OUTCOME_ROWS):
                    st.caption(_ROW_CAPTION[row_idx])
                    cols = st.columns(len(row_codes))
                    for col_idx, oc in enumerate(row_codes):
                        def _pick_oc(code=oc, okey=out_key, bkey=bases_key, oak=outat_key, ck=cell_key):
                            st.session_state[okey] = code
                            st.session_state[bkey] = OUTCOME_BASES.get(code, 0)
                            st.session_state[oak]  = []
                            st.session_state.pop(f"dlg_fc_player_{ck}", None)
                            st.session_state.pop(f"dlg_fc_base_{ck}", None)
                            if code == "SF":
                                st.session_state[f"dlg_rbi_{ck}"] = max(
                                    st.session_state.get(f"dlg_rbi_{ck}", 0), 1)
                        _disabled = (oc == "SF" and _dlg_outs >= 2)
                        cols[col_idx].button(
                            _BTN_LABEL[oc],
                            key=f"dlg_btn_{cell_key}_{oc}",
                            type="primary" if cur_code == oc else "secondary",
                            use_container_width=True, on_click=_pick_oc,
                            disabled=_disabled,
                        )

                outcome    = st.session_state.get(out_key)
                is_hr      = outcome in {"HR_OTF", "HR_ITP"}
                cur_bases  = st.session_state.get(bases_key, 0)
                is_out_oc  = outcome in OUT_WEIGHTS
                cur_out_at = st.session_state.get(outat_key, [])
                is_fc_dp   = outcome in {"FC", "DP"}

                # ── Base advancement diamond ───────────────────────────────────────
                st.markdown(_diamond_svg(cur_bases, out_at=cur_out_at), unsafe_allow_html=True)
                if outcome and not is_hr and not is_out_oc:
                    bc1, bc2, bc3, bc4 = st.columns(4)
                    for col, bval, blbl in [
                        (bc1, 1, "1st"), (bc2, 2, "2nd"),
                        (bc3, 3, "3rd"), (bc4, 4, "Scored"),
                    ]:
                        def _set_base(v=bval, bk=bases_key,
                                      rk=f"dlg_run_{cell_key}"):
                            st.session_state[bk] = v
                            if v >= 4:
                                st.session_state[rk] = True
                        col.button(
                            blbl, key=f"base_{cell_key}_{bval}",
                            type="primary" if cur_bases == bval else "secondary",
                            use_container_width=True, on_click=_set_base,
                        )

                # ── Runner thrown out (FC / hits) or DP runner out ────────────────
                _runner_out_oc = outcome in {"FC", "1B", "2B", "3B"}
                if is_fc_dp or _runner_out_oc:
                    if _runner_out_oc:
                        fc_player_key = f"dlg_fc_player_{cell_key}"
                        fc_base_key   = f"dlg_fc_base_{cell_key}"
                        if fc_player_key not in st.session_state:
                            st.session_state[fc_player_key] = (existing.get("fc_out_player", "")
                                                                if existing else "")
                        if fc_base_key not in st.session_state:
                            st.session_state[fc_base_key] = (existing.get("fc_out_at", 0)
                                                              if existing else 0)
                        _others = [p for p in lineup_order if p != sel_player]
                        st.markdown(
                            "<div style='font-size:12px;opacity:0.6;margin-top:8px'>"
                            "Runner thrown out:</div>",
                            unsafe_allow_html=True)
                        _fp_opts = ["— pick runner —"] + _others
                        _cur_fp  = st.session_state.get(fc_player_key, "")
                        _fp_idx  = _fp_opts.index(_cur_fp) if _cur_fp in _fp_opts else 0
                        def _set_fc_player(pk=fc_player_key, ck=cell_key):
                            sel = st.session_state.get(f"_fc_psel_{ck}", "")
                            st.session_state[pk] = sel if sel != "— pick runner —" else ""
                        st.selectbox("", _fp_opts, index=_fp_idx,
                                     key=f"_fc_psel_{cell_key}",
                                     label_visibility="collapsed",
                                     on_change=_set_fc_player)
                        # FC: runner must be ahead of batter. Hits: any base.
                        _valid_fb = [(bval, blbl) for bval, blbl in
                                     [(1,"1st"),(2,"2nd"),(3,"3rd"),(4,"Home")]
                                     if outcome != "FC" or bval > cur_bases]
                        if _valid_fb:
                            st.markdown(
                                "<div style='font-size:12px;opacity:0.6;margin-top:6px'>"
                                "Out at:</div>",
                                unsafe_allow_html=True)
                            cur_fc_base = st.session_state.get(fc_base_key, 0)
                            _fbc = st.columns(len(_valid_fb))
                            for col, (bval, blbl) in zip(_fbc, _valid_fb):
                                def _set_fc_base(v=bval, bk=fc_base_key):
                                    st.session_state[bk] = v
                                col.button(blbl, key=f"fcbase_{cell_key}_{bval}",
                                           type="primary" if cur_fc_base == bval else "secondary",
                                           use_container_width=True, on_click=_set_fc_base)
                    else:  # DP — pick who got out where (2 outs)
                        st.markdown(
                            "<div style='font-size:12px;opacity:0.6;margin-top:8px'>"
                            "Players thrown out:</div>",
                            unsafe_allow_html=True)
                        _dp_base_lbl = {1:"1st",2:"2nd",3:"3rd",4:"Home"}
                        _ex_dp_outs  = existing.get("dp_outs", []) if existing else []
                        for _dpi in range(2):
                            _dp_pk = f"dlg_dp_p{_dpi}_{cell_key}"
                            _dp_bk = f"dlg_dp_b{_dpi}_{cell_key}"
                            _ex_dpo = _ex_dp_outs[_dpi] if len(_ex_dp_outs) > _dpi else {}
                            if _dp_pk not in st.session_state:
                                st.session_state[_dp_pk] = _ex_dpo.get("player", "")
                            if _dp_bk not in st.session_state:
                                st.session_state[_dp_bk] = _ex_dpo.get("base", 0)
                            _dp_all = ["— pick player —"] + lineup_order
                            _cur_dp_p = st.session_state.get(_dp_pk, "")
                            _dp_p_idx = _dp_all.index(_cur_dp_p) if _cur_dp_p in _dp_all else 0
                            def _set_dp_p(pk=_dp_pk, ck=cell_key, di=_dpi):
                                v = st.session_state.get(f"_dpps_{di}_{ck}", "")
                                st.session_state[pk] = v if v != "— pick player —" else ""
                            _dpc = st.columns([2,1,1,1,1])
                            _dpc[0].selectbox("", _dp_all, index=_dp_p_idx,
                                              key=f"_dpps_{_dpi}_{cell_key}",
                                              label_visibility="collapsed",
                                              on_change=_set_dp_p)
                            _cur_dp_b = st.session_state.get(_dp_bk, 0)
                            for _dci, (bval, blbl) in enumerate(
                                    [(1,"1st"),(2,"2nd"),(3,"3rd"),(4,"H")]):
                                def _set_dp_b(v=bval, bk=_dp_bk):
                                    st.session_state[bk] = v
                                _dpc[_dci+1].button(
                                    blbl, key=f"dpbase_{cell_key}_{_dpi}_{bval}",
                                    type="primary" if _cur_dp_b == bval else "secondary",
                                    use_container_width=True, on_click=_set_dp_b)

                # ── Batter thrown out extending the hit ───────────────────────
                if outcome in {"1B", "2B", "3B"}:
                    _bout_key      = f"dlg_bout_{cell_key}"
                    _bout_base_key = f"dlg_bout_base_{cell_key}"
                    if _bout_key not in st.session_state:
                        st.session_state[_bout_key] = bool(existing.get("batter_out_at", 0)) if existing else False
                    if _bout_base_key not in st.session_state:
                        st.session_state[_bout_base_key] = existing.get("batter_out_at", 0) if existing else 0
                    _batter_thrown_out = st.checkbox(
                        "Batter thrown out extending?", key=_bout_key)
                    if _batter_thrown_out:
                        _valid_ext = [(bval, blbl) for bval, blbl in
                                      [(1,"1st"),(2,"2nd"),(3,"3rd"),(4,"Home")]
                                      if bval > cur_bases]
                        if _valid_ext:
                            st.markdown(
                                "<div style='font-size:12px;opacity:0.6;margin-top:4px'>"
                                "Out at:</div>", unsafe_allow_html=True)
                            cur_bout = st.session_state.get(_bout_base_key, 0)
                            _ext_cols = st.columns(len(_valid_ext))
                            for _ec, (_bv, _bl) in zip(_ext_cols, _valid_ext):
                                def _set_bout(v=_bv, bk=_bout_base_key):
                                    st.session_state[bk] = v
                                _ec.button(_bl, key=f"bout_{cell_key}_{_bv}",
                                           type="primary" if cur_bout == _bv else "secondary",
                                           use_container_width=True, on_click=_set_bout)

                st.markdown("<div style='margin-top:6px'></div>", unsafe_allow_html=True)

                if is_hr:
                    hr_rbi_key = f"hr_rbi_{cell_key}"
                    if hr_rbi_key not in st.session_state:
                        st.session_state[hr_rbi_key] = existing.get("rbi", 1) if existing else 1
                    st.markdown("**Runs scored on this HR:**")
                    hr_cols = st.columns(4)
                    for rv, rl in [(1,"Solo"),(2,"2-Run"),(3,"3-Run"),(4,"Grand Slam")]:
                        def _pick_hr_rbi(v=rv, k=hr_rbi_key):
                            st.session_state[k] = v
                        hr_cols[rv - 1].button(
                            rl, key=f"hr_rbi_{cell_key}_{rv}",
                            type="primary" if st.session_state[hr_rbi_key] == rv else "secondary",
                            use_container_width=True, on_click=_pick_hr_rbi,
                        )
                    rbi = st.session_state[hr_rbi_key]
                    run_scored = True
                    st.markdown(
                        "<div style='font-size:12px;color:#4CAF50;margin-top:6px'>"
                        "● Run scored automatically</div>",
                        unsafe_allow_html=True,
                    )
                else:
                    cr, cs2 = st.columns(2)
                    rbi = cr.number_input("RBIs", min_value=0, max_value=4,
                                          value=existing.get("rbi", 0) if existing else 0,
                                          step=1, key=f"dlg_rbi_{cell_key}")
                    _run_key = f"dlg_run_{cell_key}"
                    def _sync_run(bk=bases_key, ok=out_key, rk=_run_key):
                        if st.session_state.get(rk):
                            st.session_state[bk] = 4
                        else:
                            st.session_state[bk] = OUTCOME_BASES.get(
                                st.session_state.get(ok), 0
                            )
                    _auto_scored = cur_bases >= 4
                    if _auto_scored:
                        run_scored = True
                        cs2.markdown(
                            "<div style='font-size:12px;color:#4CAF50;padding-top:28px'>"
                            "🏠 Run scored</div>",
                            unsafe_allow_html=True,
                        )
                    else:
                        run_scored = cs2.checkbox(
                            "Run scored",
                            value=existing.get("run_scored", False) if existing else False,
                            key=_run_key,
                            on_change=_sync_run,
                        )
                    if run_scored:
                        _drv_key = f"dlg_drv_{cell_key}"
                        if _drv_key not in st.session_state:
                            st.session_state[_drv_key] = (existing.get("driven_in_by", "")
                                                           if existing else "")
                        # Only show players who batted AFTER runner reached base
                        # (driver pa_num must be > runner pa_num — the 4-hitter
                        #  can't drive in the 7-hitter unless 7 already had a PA)
                        _runner_pa_num = existing["pa_num"] if existing else 0
                        _batted_after = {
                            p["player"] for p in g.get("plate_appearances", [])
                            if p.get("pa_num", 0) > _runner_pa_num
                        } if _runner_pa_num else set(lineup_order)
                        _drv_opts = (["— select —"]
                                     + [p for p in lineup_order
                                        if p != sel_player and p in _batted_after]
                                     + ["Error — no RBI"])
                        _cur_drv = st.session_state.get(_drv_key, "")
                        _drv_idx = _drv_opts.index(_cur_drv) if _cur_drv in _drv_opts else 0
                        def _set_drv(dk=_drv_key, ck=cell_key):
                            v = st.session_state.get(f"_drv_sel_{ck}", "")
                            st.session_state[dk] = v if v != "— select —" else ""
                        st.selectbox("🏠 Who drove him in?", _drv_opts, index=_drv_idx,
                                     key=f"_drv_sel_{cell_key}", on_change=_set_drv)

                cb1, cb2 = st.columns(2)
                if cb1.button("✓  Save", type="primary", use_container_width=True,
                              key=f"dlg_save_{cell_key}"):
                    if not outcome:
                        st.warning("Select an outcome first.")
                    else:
                        # Edit: remove only the specific PA being replaced
                        if existing:
                            g["plate_appearances"] = [
                                p for p in g["plate_appearances"]
                                if p.get("pa_num") != existing["pa_num"]
                            ]
                        bases_reached_val  = st.session_state.get(bases_key, OUTCOME_BASES.get(outcome, 0))
                        run_scored_final   = bool(run_scored) or (bases_reached_val >= 4)
                        # DP: build dp_outs list and derive out_at from it
                        if outcome == "DP":
                            dp_outs_val = []
                            for _dpi in range(2):
                                _p = st.session_state.get(f"dlg_dp_p{_dpi}_{cell_key}", "")
                                _b = st.session_state.get(f"dlg_dp_b{_dpi}_{cell_key}", 0)
                                if _p and _b:
                                    dp_outs_val.append({"player": _p, "base": _b})
                            out_at_val = [o["base"] for o in dp_outs_val]
                        else:
                            dp_outs_val = []
                            out_at_val  = st.session_state.get(outat_key, [])
                        fc_out_player_val  = st.session_state.get(f"dlg_fc_player_{cell_key}", "")
                        fc_out_at_val      = st.session_state.get(f"dlg_fc_base_{cell_key}", 0)
                        _bout_val = 0
                        if outcome in {"1B", "2B", "3B"} and st.session_state.get(f"dlg_bout_{cell_key}"):
                            _bout_val = st.session_state.get(f"dlg_bout_base_{cell_key}", 0)
                        _drv_val = st.session_state.get(f"dlg_drv_{cell_key}", "") if run_scored_final else ""
                        # Preserve original pa_num on edits so sequence order stays stable
                        new_num = (existing["pa_num"] if existing
                                   else max((p.get("pa_num", 0) for p in g["plate_appearances"]), default=0) + 1)
                        # Auto-credit driver's RBI and get the driving PA's pa_num
                        _old_driven_by_pnum = existing.get("driven_by_pa_num") if existing else None
                        _driven_by_pa_num = _credit_rbi(
                            g["plate_appearances"], new_num, _drv_val, _old_driven_by_pnum
                        ) if existing else None
                        g["plate_appearances"].append({
                            "pa_num": new_num, "inning": sel_inning,
                            "player": sel_player, "outcome": outcome,
                            "rbi": int(rbi), "run_scored": run_scored_final,
                            "bases_reached": bases_reached_val,
                            "out_at": out_at_val,
                            "fc_out_player": fc_out_player_val if outcome in {"FC","1B","2B","3B"} else "",
                            "fc_out_at":     fc_out_at_val     if outcome in {"FC","1B","2B","3B"} else 0,
                            "batter_out_at": _bout_val,
                            "driven_in_by":  _drv_val,
                            "driven_by_pa_num": _driven_by_pa_num,
                            "dp_outs":       dp_outs_val,
                        })
                        st.session_state.pop(out_key, None)
                        st.session_state.pop(bases_key, None)
                        st.session_state.pop(outat_key, None)
                        st.session_state.pop(f"dlg_fc_player_{cell_key}", None)
                        st.session_state.pop(f"dlg_fc_base_{cell_key}", None)
                        st.session_state.pop(f"dlg_bout_{cell_key}", None)
                        st.session_state.pop(f"dlg_bout_base_{cell_key}", None)
                        st.session_state.pop(f"dlg_drv_{cell_key}", None)
                        for _dpi in range(2):
                            st.session_state.pop(f"dlg_dp_p{_dpi}_{cell_key}", None)
                            st.session_state.pop(f"dlg_dp_b{_dpi}_{cell_key}", None)
                        _eid = st.session_state.get("editing_game_id")
                        if _eid is not None:
                            games_data["games"] = [g if x["game_id"] == _eid else x for x in games_data["games"]]
                        save_games_data(games_data, active_team_id)
                        st.session_state["ss_sel"] = st.session_state["ss_edit_pa"] = None
                        st.rerun()

                if existing and cb2.button("✕  Clear", use_container_width=True,
                                           key=f"dlg_clear_{cell_key}"):
                    # Remove any RBI credit from the driver before deleting
                    _old_dbpn = existing.get("driven_by_pa_num")
                    if _old_dbpn is not None and existing.get("run_scored"):
                        _credit_rbi(g["plate_appearances"], existing["pa_num"],
                                    "", _old_dbpn)
                    g["plate_appearances"] = [
                        p for p in g["plate_appearances"]
                        if p.get("pa_num") != existing["pa_num"]
                    ]
                    _eid = st.session_state.get("editing_game_id")
                    if _eid is not None:
                        games_data["games"] = [g if x["game_id"] == _eid else x for x in games_data["games"]]
                    save_games_data(games_data, active_team_id)
                    st.session_state.pop(out_key, None)
                    st.session_state["ss_sel"] = st.session_state["ss_edit_pa"] = None
                    st.rerun()

            # Open dialog if a cell is selected
            sel = st.session_state.get("ss_sel")
            if sel:
                sp, si = sel
                edit_pa      = st.session_state.get("ss_edit_pa")
                pa_cnt_in_inn = sum(1 for pa in pas
                                    if pa["player"] == sp and pa.get("inning") == si)
                _ab_dialog(sp, si, edit_pa, pa_cnt_in_inn)

            # ── Box score ──────────────────────────────────────────────────────────
            _max_inn  = max(
                [pa.get("inning", 1) for pa in pas] + [g.get("current_inning", 1)]
            )
            _all_inn  = list(range(1, max(_max_inn, 7) + 1))
            _inn_r    = {i: sum(1 for pa in pas
                                if pa.get("inning") == i and pa.get("run_scored"))
                         for i in _all_inn}
            _total_r  = sum(_inn_r.values())
            _total_h  = sum(1 for pa in pas if pa.get("outcome") in HIT_CODES)
            _total_e  = g.get("errors", 0)
            _opp_name = g.get("opponent", "Opp")
            g.setdefault("opp_innings", {})

            _is_home = g.get("home_away", "Away") == "Home"

            # ── Box score HTML table ───────────────────────────────────────────────
            _td  = "border-right:1px solid rgba(255,255,255,0.10);padding:5px 4px;text-align:center;"
            _td_cur = ("border-right:1px solid rgba(232,120,159,0.45);"
                       "border-left:1px solid rgba(232,120,159,0.45);"
                       "background:rgba(232,120,159,0.13);padding:5px 4px;text-align:center;")
            _td_rhe = "padding:5px 6px;text-align:center;border-left:1px solid rgba(255,255,255,0.14);"
            _row_sep = "border-top:1px solid rgba(255,255,255,0.08);"

            # Header row
            _hdr_inn = ""
            for _inn in _all_inn:
                if _inn == cur_inn:
                    _hdr_inn += (f"<th style='{_td_cur}font-size:15px;font-weight:800;"
                                 f"color:#e8789f;letter-spacing:0.5px'>{_inn}</th>")
                else:
                    _hdr_inn += (f"<th style='{_td}font-size:11px;font-weight:600;"
                                 f"opacity:0.45'>{_inn}</th>")
            _hdr = (f"<tr style='border-bottom:1px solid rgba(255,255,255,0.12)'>"
                    f"<th style='text-align:left;padding:5px 8px;font-size:11px;"
                    f"opacity:0.4;font-weight:600'>Team</th>"
                    f"{_hdr_inn}"
                    f"<th style='{_td_rhe}font-size:11px;opacity:0.45;font-weight:600'>R</th>"
                    f"<th style='{_td_rhe}font-size:11px;opacity:0.45;font-weight:600'>H</th>"
                    f"<th style='{_td_rhe}font-size:11px;opacity:0.45;font-weight:600'>E</th>"
                    f"</tr>")

            # Our team row
            _our_inn = ""
            for _inn in _all_inn:
                _v  = _inn_r[_inn]
                _st = _td_cur if _inn == cur_inn else _td
                _cl = "color:#e8789f;" if _v else ""
                _our_inn += f"<td style='{_st}font-weight:700;{_cl}'>{_v}</td>"
            _our_row = (f"<tr style='{_row_sep}'>"
                        f"<td style='text-align:left;padding:5px 8px;font-size:13px;"
                        f"font-weight:700;color:#e8789f'>{active_team_name}</td>"
                        f"{_our_inn}"
                        f"<td style='{_td_rhe}font-weight:700;color:#e8789f'>{_total_r}</td>"
                        f"<td style='{_td_rhe}font-weight:700'>{_total_h}</td>"
                        f"<td style='{_td_rhe}font-weight:700'>{_total_e}</td>"
                        f"</tr>")

            # Opp row (display only — input handled below)
            _opp_inn_total = 0
            _opp_inn_cells = ""
            for _inn in _all_inn:
                _stored = g["opp_innings"].get(str(_inn), 0)
                _st = _td_cur if _inn == cur_inn else _td
                if _inn < cur_inn:
                    _opp_inn_cells += f"<td style='{_st}font-weight:700'>{_stored}</td>"
                    _opp_inn_total += _stored
                elif _inn == cur_inn:
                    _opp_inn_cells += (f"<td style='{_st}font-weight:700;"
                                       f"color:#e8789f'>{_stored if _stored else '—'}</td>")
                    _opp_inn_total += _stored
                else:
                    _opp_inn_cells += f"<td style='{_st}opacity:0.3'>-</td>"
            _opp_row = (f"<tr style='{_row_sep}'>"
                        f"<td style='text-align:left;padding:5px 8px;font-size:13px;"
                        f"font-weight:700;opacity:0.65'>{_opp_name}</td>"
                        f"{_opp_inn_cells}"
                        f"<td style='{_td_rhe}font-weight:700'>{_opp_inn_total}</td>"
                        f"<td style='{_td_rhe}opacity:0.3'>-</td>"
                        f"<td style='{_td_rhe}opacity:0.3'>-</td>"
                        f"</tr>")

            _body_rows = (_opp_row + _our_row) if _is_home else (_our_row + _opp_row)
            st.markdown(
                f"<table style='width:100%;border-collapse:collapse;font-size:13px;"
                f"border:1px solid rgba(255,255,255,0.10);border-radius:8px;"
                f"overflow:hidden;margin-bottom:6px'>"
                f"<thead>{_hdr}</thead>"
                f"<tbody>{_body_rows}</tbody>"
                f"</table>",
                unsafe_allow_html=True,
            )

            # Opp current-inning runs input
            _stored_cur = g["opp_innings"].get(str(cur_inn), 0)
            _inp_c, _ = st.columns([1, 3])
            _raw = _inp_c.text_input(
                f"{_opp_name} — inn. {cur_inn}",
                value=str(_stored_cur) if _stored_cur else "",
                placeholder="0",
                key=f"opp_inn_{g['game_id']}_{cur_inn}",
            )
            try:
                _nv = max(0, int(_raw)) if _raw.strip() else 0
            except ValueError:
                _nv = _stored_cur
            if _nv != _stored_cur:
                g["opp_innings"][str(cur_inn)] = _nv
                _opp_inn_total = _opp_inn_total - _stored_cur + _nv

            g["opp_runs"]  = _opp_inn_total
            g["team_runs"] = _total_r
            if _total_r > _opp_inn_total:
                g["result"] = "W"
            elif _total_r < _opp_inn_total:
                g["result"] = "L"
            else:
                g["result"] = "T"

            st.markdown(
                "<hr style='margin:6px 0 10px;border-color:rgba(232,120,159,0.15)'>",
                unsafe_allow_html=True)

            # ── Inning situation summary ───────────────────────────────────────────
            outs_this_inn = sum(
                (1 if pa.get("outcome") == "FC"
                 or (pa.get("outcome") in HIT_CODES and pa.get("fc_out_player"))
                 or (pa.get("outcome") in HIT_CODES and pa.get("batter_out_at"))
                 else OUT_WEIGHTS.get(pa.get("outcome"), 0))
                for pa in pas if pa.get("inning") == cur_inn
            )
            _cur_inn_runs = _inn_r.get(cur_inn, 0)

            # Approximate who is on base: replay PAs in order, track player→base
            _runners_on = {}
            for _rpa in sorted([p for p in pas if p.get("inning") == cur_inn],
                                key=lambda p: p.get("pa_num", 0)):
                _rpl = _rpa.get("player")
                _rbr = _rpa.get("bases_reached", 0)
                _roc = _rpa.get("outcome", "")
                if _roc not in OUT_WEIGHTS:
                    if (1 <= _rbr <= 3
                            and not _rpa.get("run_scored")
                            and not _rpa.get("batter_out_at")):
                        _runners_on[_rpl] = _rbr
                    else:
                        _runners_on.pop(_rpl, None)
                tout = _rpa.get("fc_out_player")
                if tout:
                    _runners_on.pop(tout, None)

            _out_circles = "".join(
                f"<span style='color:#e03030;font-size:17px'>●</span>" if i < outs_this_inn
                else f"<span style='opacity:0.18;font-size:17px'>●</span>"
                for i in range(3)
            )
            _out_lbl = f"{outs_this_inn} out{'s' if outs_this_inn != 1 else ''}"

            _base_names = {1: "1st", 2: "2nd", 3: "3rd"}
            if _runners_on:
                _runner_chips = " ".join(
                    f"<span style='background:rgba(255,200,50,0.14);"
                    f"border:1px solid rgba(255,200,50,0.3);padding:2px 8px;"
                    f"border-radius:6px;font-size:12px;white-space:nowrap'>"
                    f"{p.split()[0]} @{_base_names[b]}</span>"
                    for p, b in sorted(_runners_on.items(), key=lambda x: -x[1])
                )
            else:
                _runner_chips = "<span style='opacity:0.3;font-size:12px'>bases empty</span>"

            # Warn if two runners share a base
            _base_counts = {}
            for _p, _b in _runners_on.items():
                _base_counts.setdefault(_b, []).append(_p.split()[0])
            _collisions = [
                f"{' & '.join(names)} both on {_base_names[base]}"
                for base, names in _base_counts.items() if len(names) > 1
            ]
            if _collisions:
                st.warning("Base conflict: " + " · ".join(_collisions))

            # Warn if a runner may not have been advanced after a subsequent hit
            _inn_pas_ordered = sorted(
                [p for p in pas if p.get("inning") == cur_inn],
                key=lambda p: p.get("pa_num", 0),
            )
            _force_warns = []
            for _rpl, _rbase in _runners_on.items():
                # Find this runner's most recent PA in the inning
                _rpl_pa = next(
                    (p for p in reversed(_inn_pas_ordered) if p.get("player") == _rpl), None
                )
                if not _rpl_pa:
                    continue
                _rpl_panum = _rpl_pa.get("pa_num", 0)
                # Check every subsequent batter who reached a base >= this runner's base
                for _npa in _inn_pas_ordered:
                    if _npa.get("pa_num") <= _rpl_panum:
                        continue
                    _noc = _npa.get("outcome", "")
                    _nbr = _npa.get("bases_reached", 0)
                    if _noc in OUT_WEIGHTS:
                        continue
                    if _nbr >= _rbase:
                        _force_warns.append(
                            f"{_rpl.split()[0]} still at {_base_names[_rbase]} "
                            f"after {_npa['player'].split()[0]}'s "
                            f"{CELL_SHORT.get(_noc, _noc)}"
                        )
                        break
            if _force_warns:
                st.warning("Runner may not have advanced: " + " · ".join(_force_warns))

            st.markdown(
                f"<div style='background:rgba(255,255,255,0.04);"
                f"border:1px solid rgba(255,255,255,0.07);border-radius:10px;"
                f"padding:9px 14px;margin-bottom:10px;"
                f"display:flex;gap:18px;align-items:center;flex-wrap:wrap'>"
                f"<div style='display:flex;gap:3px;align-items:center'>"
                f"{_out_circles}"
                f"<span style='font-size:11px;opacity:0.5;margin-left:5px'>{_out_lbl}</span>"
                f"</div>"
                f"<div style='flex:1'>{_runner_chips}</div>"
                f"<div><span style='font-size:20px;font-weight:800;color:#e8789f'>"
                f"{_cur_inn_runs}</span>"
                f"<span style='font-size:11px;opacity:0.45'> R this inning</span></div>"
                f"</div>",
                unsafe_allow_html=True,
            )

            # ── Inning navigation ──────────────────────────────────────────────────
            inn_ab_count = sum(1 for pa in pas if pa.get("inning") == cur_inn)
            nav_prev, nav_mid, nav_next = st.columns([1, 5, 2])
            if nav_prev.button("◀", key="inn_prev", disabled=(cur_inn <= 1)):
                st.session_state.lg_current_inning -= 1
                st.rerun()
            nav_mid.markdown(
                f"<div style='text-align:center;padding:6px 0'>"
                f"<span style='font-size:22px;font-weight:800'>Inning {cur_inn}</span>"
                f"<span style='opacity:0.4;font-size:13px;margin-left:10px'>{inn_ab_count} AB</span>"
                f"</div>",
                unsafe_allow_html=True,
            )
            if nav_next.button("▶ Next inn.", key="inn_next", type="primary"):
                st.session_state.lg_current_inning += 1
                g["current_inning"] = max(g.get("current_inning", 1),
                                          st.session_state.lg_current_inning)
                st.rerun()

            # ── 3-outs prompt ──────────────────────────────────────────────────────
            if outs_this_inn >= 3:
                inn_runs   = sum(1 for pa in pas
                                 if pa.get("inning") == cur_inn and pa.get("run_scored"))
                total_runs = sum(1 for pa in g["plate_appearances"] if pa.get("run_scored"))
                run_detail = (f"  ·  {inn_runs} run{'s' if inn_runs != 1 else ''} this inning"
                              f"  ·  {total_runs} total")
                pc, bc = st.columns([3, 1])
                pc.success(f"3 outs — inning {cur_inn} over{run_detail}")
                if bc.button(f"→ Inning {cur_inn + 1}", key="three_outs_next", type="primary"):
                    st.session_state.lg_current_inning = cur_inn + 1
                    g["current_inning"] = max(g.get("current_inning", 1), cur_inn + 1)
                    st.rerun()

            st.markdown(
                "<div style='text-align:right;font-size:11px;opacity:0.4;margin:2px 0 4px'>"
                "<span style='color:#e8789f'>●</span> = leads off this inning</div>",
                unsafe_allow_html=True,
            )
            st.markdown("<hr style='margin:2px 0 10px;border-color:rgba(232,120,159,0.2)'>",
                        unsafe_allow_html=True)

            # ── Previous inning recap strip ────────────────────────────────────────
            if cur_inn > 1:
                prev_inn     = cur_inn - 1
                all_prev_pas = sorted(
                    [pa for pa in pas if pa.get("inning") == prev_inn],
                    key=lambda p: p.get("pa_num", 0),
                )
                prev_pas = all_prev_pas[-3:]  # last 3 ABs only
                if prev_pas:
                    prev_runs = sum(1 for pa in all_prev_pas if pa.get("run_scored"))
                    chip_parts = []
                    for pa in prev_pas:
                        lbl   = CELL_SHORT.get(pa["outcome"], pa["outcome"])
                        pname = pa["player"].split()[0]
                        if pa.get("rbi"):        lbl += f"+{pa['rbi']}"
                        if pa.get("run_scored"): lbl += " RS"
                        cat = ("hit" if pa["outcome"] in HIT_CODES
                               else "out" if pa["outcome"] in OUT_WEIGHTS else "base")
                        fg_bg = {
                            "hit":  ("#8ee89a", "rgba(50,205,80,0.12)",  "rgba(50,205,80,0.35)"),
                            "out":  ("#f09898", "rgba(220,60,60,0.10)",  "rgba(220,60,60,0.30)"),
                            "base": ("#88bbf0", "rgba(60,140,220,0.10)", "rgba(60,140,220,0.30)"),
                        }
                        fg, bg, border = (
                            ("#b0f5b0", "rgba(50,205,80,0.25)", "rgba(50,205,80,0.6)")
                            if pa.get("run_scored") else fg_bg[cat]
                        )
                        chip_parts.append(
                            f"<span style='white-space:nowrap;margin-right:8px'>"
                            f"<span style='font-size:11px;opacity:0.5;margin-right:3px'>{pname}</span>"
                            f"<span style='background:{bg};color:{fg};border:1px solid {border};"
                            f"border-radius:99px;padding:1px 8px;font-size:12px;font-weight:700'>"
                            f"{lbl}</span></span>"
                        )

                    run_txt = f"{prev_runs} run{'s' if prev_runs != 1 else ''}"
                    ab_txt  = f"{len(all_prev_pas)} AB"
                    st.markdown(
                        f"<div style='background:rgba(255,255,255,0.04);"
                        f"border:1px solid rgba(255,255,255,0.1);"
                        f"border-radius:8px;padding:8px 12px;margin-bottom:10px'>"
                        f"<div style='font-size:11px;font-weight:700;text-transform:uppercase;"
                        f"letter-spacing:.5px;opacity:0.4;margin-bottom:6px'>"
                        f"← Inning {prev_inn} · {run_txt} · {ab_txt}</div>"
                        f"<div style='display:flex;flex-wrap:wrap;align-items:center;line-height:2.4'>"
                        f"{''.join(chip_parts)}</div>"
                        f"</div>",
                        unsafe_allow_html=True,
                    )

            # ── Player rows ────────────────────────────────────────────────────────
            inning_full  = outs_this_inn >= 3

            # Find who leads off this inning (use the lineup from the inning the last AB occurred in)
            leadoff_this_inn = None
            if lineup_order:
                _prev_inn_nums = [pa.get("inning", 0) for pa in pas
                                  if pa.get("inning", 0) < cur_inn]
                if _prev_inn_nums:
                    _last_prev_inn = max(_prev_inn_nums)
                    _last_inn_lu   = _active_lineup_at(
                        g["lineup"], g["substitutions"], _last_prev_inn)
                    _n = len(_last_inn_lu)
                    # Use lineup slot (not pa_num) to determine who batted last —
                    # pa_num is unreliable because edits assign a new high pa_num.
                    _slots_batted = set()
                    for _pa in pas:
                        if _pa.get("inning") == _last_prev_inn:
                            try:
                                _slots_batted.add(
                                    _last_inn_lu.index(_pa["player"]) + 1)
                            except ValueError:
                                pass
                    if _slots_batted:
                        # Find the end of the consecutive batting sequence,
                        # handling wrap-around (e.g. slots 8,9,1,2 → last is 2).
                        _last_slot = None
                        for _s in range(1, _n + 1):
                            if _s in _slots_batted and (_s % _n) + 1 not in _slots_batted:
                                _last_slot = _s
                                break
                        if _last_slot is None:
                            _last_slot = max(_slots_batted)
                        nxt_slot = (_last_slot % _n) + 1
                    else:
                        nxt_slot = 1
                else:
                    nxt_slot = 1
                if 1 <= nxt_slot <= len(lineup_order):
                    leadoff_this_inn = lineup_order[nxt_slot - 1]

            all_scoresheet_players = lineup_order + [p for p in bench_ab if p not in lineup_order]

            # Runners thrown out this inning (FC or runner thrown out on a hit)
            _fc_outs_inn = {}
            for _fpa in pas:
                if (_fpa.get("inning") == cur_inn
                        and _fpa.get("fc_out_player")
                        and _fpa.get("fc_out_at")):
                    _fc_outs_inn[_fpa["fc_out_player"]] = _fpa["fc_out_at"]

            _bn_lbl = {1: "1st", 2: "2nd", 3: "3rd", 4: "Home"}
            _circ   = {1: "①", 2: "②", 3: "③"}

            # Map pa_num → first out number it accounts for in this inning
            _out_nums = {}
            _out_run  = 0
            for _pa in sorted([p for p in pas if p.get("inning") == cur_inn],
                               key=lambda p: p.get("pa_num", 0)):
                _oc = _pa.get("outcome", "")
                _w  = (1 if _oc == "FC"
                       or (_oc in HIT_CODES and _pa.get("fc_out_player"))
                       or (_oc in HIT_CODES and _pa.get("batter_out_at"))
                       else OUT_WEIGHTS.get(_oc, 0))
                if _w > 0:
                    _out_nums[_pa.get("pa_num")] = _out_run + 1
                    _out_run += _w

            for player in all_scoresheet_players:
                on_bench = player in bench_ab and player not in lineup_order
                player_inn_pas = sorted(
                    [pa for pa in pas
                     if pa["player"] == player and pa.get("inning") == cur_inn],
                    key=lambda p: p.get("pa_num", 0),
                )
                has_scored = any(pa.get("run_scored") for pa in player_inn_pas)

                n_chips  = min(len(player_inn_pas), 3)
                overflow = len(player_inn_pas) > 3
                col_ws   = [2.5] + [1.1] * n_chips
                if overflow:   col_ws += [0.55]
                col_ws += [0.7]
                if g.get("live_mode"): col_ws += [0.7]
                row = st.columns(col_ws)

                name_color  = ("#4CAF50" if has_scored
                               else "rgba(255,255,255,0.42)" if on_bench else "inherit")
                ord_lbl     = str(order_map.get(player, "")) if not on_bench else "·"
                dot         = (" <span style='color:#e8789f;font-size:10px;vertical-align:middle'>●</span>"
                               if player == leadoff_this_inn else "")
                subbed_in   = {sub["in"] for sub in g["substitutions"]}
                italic_style = "font-style:italic;" if player in subbed_in else ""
                _fc_out_base = _fc_outs_inn.get(player)
                _fc_pa_num   = next((p.get("pa_num") for p in pas
                                     if p.get("inning") == cur_inn
                                     and p.get("fc_out_player") == player), None)
                _fc_out_num  = _out_nums.get(_fc_pa_num)
                _fc_out_circ = _circ.get(_fc_out_num, "") if _fc_out_num else ""
                _fc_ann      = (f"<div style='font-size:9px;color:#e03030;margin-top:1px'>"
                                f"✕ {_fc_out_circ} out at {_bn_lbl.get(_fc_out_base,'?')}</div>"
                                if _fc_out_base else "")
                row[0].markdown(
                    f"<div style='padding:7px 0;font-weight:{'400' if on_bench else '600'};"
                    f"{italic_style}font-size:16px;color:{name_color}'>"
                    f"<span style='opacity:0.55;font-size:13px;margin-right:6px'>{ord_lbl}</span>"
                    f"{player}{dot}</div>{_fc_ann}",
                    unsafe_allow_html=True,
                )

                ci = 1
                _n_chips_shown = min(len(player_inn_pas), 3)
                for ei, pa in enumerate(player_inn_pas[:3]):
                    lbl     = _chip_label(pa["outcome"], pa.get("rbi", 0))
                    _br      = pa.get("bases_reached",
                                      OUTCOME_BASES.get(pa.get("outcome", "OUT"), 0))
                    _batter_oa = pa.get("batter_out_at", 0)
                    _is_out  = pa.get("outcome") in OUT_WEIGHTS or bool(_batter_oa)
                    _out_n   = _out_nums.get(pa.get("pa_num"))
                    if _is_out and _out_n:
                        _oc_w = OUT_WEIGHTS.get(pa.get("outcome"), 1)
                        lbl += "".join(_circ.get(_out_n + i, str(_out_n + i))
                                       for i in range(_oc_w))
                    # On the last chip: if this player was thrown out on an FC, show the red X
                    _is_last = (ei == _n_chips_shown - 1)
                    def _edit_chip(p=player, i=cur_inn, pa=pa):
                        st.session_state["ss_sel"]     = (p, i)
                        st.session_state["ss_edit_pa"] = pa
                    with row[ci]:
                        st.button(lbl, key=f"chip_{player}_{cur_inn}_{ei}",
                                  use_container_width=True, on_click=_edit_chip)
                        if pa.get("outcome") == "FC":
                            _chip_out_at = []
                            _disp_br = _br
                        elif _batter_oa:
                            _chip_out_at = [_batter_oa]
                            _disp_br = _batter_oa
                        elif _is_last and _fc_out_base and _br > 0:
                            _chip_out_at = [_fc_out_base]
                            _disp_br = _fc_out_base
                        else:
                            _chip_out_at = pa.get("out_at", [])
                            _disp_br = _br
                        st.markdown(_mini_diamond_svg(_disp_br, out_at=_chip_out_at),
                                    unsafe_allow_html=True)
                        if pa.get("run_scored"):
                            _dib = pa.get("driven_in_by", "")
                            if _dib == "Error — no RBI":
                                _rs_lbl = "RS · Error"
                            elif _dib:
                                _rs_lbl = f"Driven in by {_dib.split()[0]}"
                            else:
                                _rs_lbl = "RS"
                            st.markdown(
                                f"<div style='font-size:9px;text-align:center;"
                                f"color:#50cd78;margin-top:-2px'>{_rs_lbl}</div>",
                                unsafe_allow_html=True)
                        if pa.get("rbi"):
                            st.markdown(
                                f"<div style='font-size:9px;text-align:center;"
                                f"color:#f0c040;margin-top:-2px'>+{pa['rbi']} RBI</div>",
                                unsafe_allow_html=True)
                        if pa.get("fc_out_player") and pa.get("fc_out_at"):
                            _bn = {1:"1st",2:"2nd",3:"3rd",4:"H"}
                            st.markdown(
                                f"<div style='font-size:9px;opacity:0.55;text-align:center;"
                                f"color:#e03030'>✕ {pa['fc_out_player'].split()[0]}"
                                f"→{_bn.get(pa['fc_out_at'],'?')}</div>",
                                unsafe_allow_html=True)
                        if pa.get("outcome") == "DP" and pa.get("dp_outs"):
                            _bn = {1:"1st",2:"2nd",3:"3rd",4:"H"}
                            for _dpo in pa["dp_outs"]:
                                if _dpo.get("player") and _dpo.get("base"):
                                    st.markdown(
                                        f"<div style='font-size:9px;opacity:0.55;"
                                        f"text-align:center;color:#e03030'>"
                                        f"✕ {_dpo['player'].split()[0]}"
                                        f"→{_bn.get(_dpo['base'],'?')}</div>",
                                        unsafe_allow_html=True)
                        if not _is_out:
                            _opts = ["1B", "2B", "3B", "H"]
                            _cv   = _opts[_br - 1] if 1 <= _br <= 4 else None
                            _pk   = f"qbp_{player}_{cur_inn}_{ei}_{_br}"
                            def _save_qb(pn=pa.get("pa_num"), pk=_pk):
                                sel = st.session_state.get(pk)
                                bv  = {"1B": 1, "2B": 2, "3B": 3, "H": 4}.get(sel, 0)
                                for _pa in g["plate_appearances"]:
                                    if _pa.get("pa_num") == pn:
                                        _pa["bases_reached"] = bv
                                        if bv >= 4:
                                            _pa["run_scored"] = True
                                        break
                                _eid = st.session_state.get("editing_game_id")
                                if _eid is not None:
                                    games_data["games"] = [g if x["game_id"] == _eid else x for x in games_data["games"]]
                                save_games_data(games_data, active_team_id)
                            st.pills("", _opts, default=_cv, key=_pk,
                                     label_visibility="collapsed",
                                     on_change=_save_qb)
                    ci += 1

                if overflow:
                    row[ci].markdown(
                        f"<div style='padding:8px 0;text-align:center;opacity:0.4;font-size:11px'>"
                        f"+{len(player_inn_pas)-3}</div>",
                        unsafe_allow_html=True,
                    )
                    ci += 1

                def _new_pa(p=player, i=cur_inn):
                    st.session_state["ss_sel"]     = (p, i)
                    st.session_state["ss_edit_pa"] = None
                row[ci].button("+ AB", key=f"add_{player}_{cur_inn}",
                               use_container_width=True, on_click=_new_pa,
                               disabled=inning_full or on_bench)
                ci += 1

                if g.get("live_mode"):
                    def _toggle_run(p=player, i=cur_inn):
                        paps = sorted(
                            [pa for pa in g["plate_appearances"]
                             if pa["player"] == p and pa.get("inning") == i],
                            key=lambda x: x.get("pa_num", 0),
                        )
                        if paps:
                            new_val = not paps[-1].get("run_scored", False)
                            paps[-1]["run_scored"] = new_val
                            if new_val:
                                paps[-1]["bases_reached"] = 4
                            else:
                                paps[-1]["bases_reached"] = OUTCOME_BASES.get(
                                    paps[-1].get("outcome", "OUT"), 0
                                )
                    row[ci].button(
                        "Run Scored" if has_scored else "Run Scored",
                        key=f"run_{player}_{cur_inn}",
                        type="primary" if has_scored else "secondary",
                        use_container_width=True, on_click=_toggle_run,
                    )

            # ── Substitution form ──────────────────────────────────────────────────
            st.markdown(
                "<hr style='margin:16px 0 10px;border-color:rgba(255,255,255,0.08)'>",
                unsafe_allow_html=True,
            )
            with st.expander("🔄 Sub / lineup change"):
                st.caption("Re-entry is allowed — the original player can come back in later.")
                _cur_active, _cur_bench = _active_bench_at(
                    g["lineup"], g.get("bench_players", []), g["substitutions"]
                )
                out_opts = sorted(_cur_active or player_names, key=str.lower)
                in_opts  = sorted(_cur_bench or player_names, key=str.lower)
                with st.form("add_sub"):
                    cs1, cs2, cs3 = st.columns(3)
                    out_p   = cs1.selectbox("Out", out_opts)
                    in_p    = cs2.selectbox("In",  in_opts)
                    sub_inn = cs3.number_input("Inning", min_value=1,
                                               value=cur_inn, step=1)
                    if st.form_submit_button("Log Sub"):
                        if out_p == in_p:
                            st.error("In and Out must be different.")
                        else:
                            g["substitutions"].append(
                                {"out": out_p, "in": in_p, "inning": int(sub_inn)}
                            )
                            if in_p not in lineup_order and in_p not in bench_ab:
                                g["bench_players"].append(in_p)
                            st.success(f"{in_p} in for {out_p} (inning {sub_inn})")
                            st.rerun()
                if g["substitutions"]:
                    for sub in g["substitutions"]:
                        st.markdown(f"- Inn {sub['inning']}: **{sub['in']}** in for **{sub['out']}**")

        # ── Tab 3: Review & Save ──────────────────────────────────────────────────

        with tab_sv:
            pas = g["plate_appearances"]
            if pas:
                st.markdown("**Per-player summary:**")
                summary = []
                for player in sorted({pa["player"] for pa in pas}):
                    ppas = [pa for pa in pas if pa["player"] == player]
                    s = pas_to_stat_row(ppas, walks_as_hits)
                    h = s["1B"] + s["2B"] + s["3B"] + s["HR_OTF"] + s["HR_ITP"]
                    summary.append({
                        "Player": player, "PA": len(ppas), "AB": s["AB"],
                        "H": h, "HR": s["HR_OTF"] + s["HR_ITP"],
                        "BB": s["BB"], "SF": s["SF"], "R": s["R"], "RBI": s["RBI"], "K": s["K"],
                    })
                summary_df = pd.DataFrame(summary)
                num_cols = [c for c in ["PA","AB","H","HR","BB","SF","R","RBI","K"]
                            if c in summary_df.columns]
                totals_row = {"Player": "TOTAL",
                              **{c: int(summary_df[c].sum()) for c in num_cols}}
                summary_df = pd.concat([summary_df, pd.DataFrame([totals_row])],
                                       ignore_index=True)
                st.dataframe(summary_df, hide_index=True, use_container_width=True)
            else:
                st.info("No at-bats logged yet.")

            st.markdown("---")
            cs, cc = st.columns(2)
            if cs.button("💾 Save Game", type="primary"):
                editing_id = st.session_state.get("editing_game_id")
                if editing_id is not None:
                    games_data["games"] = [
                        g if x["game_id"] == editing_id else x
                        for x in games_data["games"]
                    ]
                    st.session_state.pop("editing_game_id", None)
                else:
                    games_data["games"].append(g)
                save_games_data(games_data, active_team_id)
                st.session_state.lg_game = None
                st.session_state.pop("lg_current_inning", None)
                st.success(f"Saved game vs {g['opponent']}!")
                st.balloons()
                st.rerun()
            if cc.button("🗑️ Discard"):
                st.session_state.pop("editing_game_id", None)
                st.session_state.pop("lg_current_inning", None)
                st.session_state.lg_game = None
                st.rerun()

# ═══════════════════════════════════════════════════════════════════════════════
# PAGE: HISTORY
# ═══════════════════════════════════════════════════════════════════════════════

elif page == "📋 History":
    st.markdown("## 📋 Game History")

    if not games:
        if active_tournament_id:
            st.info("No games in this tournament yet.")
        else:
            st.info("No games logged yet.")
    else:
        for g in reversed(games):
            rw = {"W": "Won", "L": "Lost", "T": "Tied"}.get(g.get("result"), "🔴 Live")
            g_tourn = _tid_event.get(g.get("tournament_id", ""), "")
            tourn_tag = f"  [{g_tourn}{' · ' + g['stage'] if g.get('stage') else ''}]" if g_tourn else ""
            score_part = (f"{g.get('team_runs','?')}-{g.get('opp_runs','?')}"
                          if g.get("result") else "In progress")
            place = f'  ·  📍 {" · ".join(x for x in (g["location"], g.get("field")) if x)}' if g.get("location") else ""
            label = f'{g["date"]}  ·  {rw} {score_part}  vs  {g["opponent"]}  [{g.get("type","regular").title()}]{tourn_tag}{place}'
            with st.expander(label):
                pas = g.get("plate_appearances", [])
                if pas:
                    rows = []
                    for player in sorted({pa["player"] for pa in pas}):
                        ppas = [pa for pa in pas if pa["player"] == player]
                        s = pas_to_stat_row(ppas, walks_as_hits)
                        h = s["1B"] + s["2B"] + s["3B"] + s["HR_OTF"] + s["HR_ITP"]
                        rows.append({
                            "Player": player, "AB": s["AB"], "H": h,
                            "HR": s["HR_OTF"] + s["HR_ITP"],
                            "BB": s["BB"], "R": s["R"], "RBI": s["RBI"], "K": s["K"],
                        })
                    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)

                    if st.checkbox("Full PA log", key=f"pa_chk_{g['game_id']}"):
                        pa_rows = [{
                            "#": pa["pa_num"],
                            "Inn": pa.get("inning", ""),
                            "Player": pa["player"],
                            "Outcome": OUTCOME_DISPLAY.get(pa["outcome"], pa["outcome"]),
                            "RBI": pa["rbi"],
                            "Scored": "✓" if pa.get("run_scored") else "",
                        } for pa in pas]
                        st.dataframe(pd.DataFrame(pa_rows), hide_index=True, use_container_width=True)
                else:
                    st.caption("No plate appearances logged.")

                if g.get("substitutions"):
                    st.markdown("**Subs:**")
                    for sub in g["substitutions"]:
                        st.markdown(f"- Inning {sub['inning']}: **{sub['in']}** for {sub['out']}")

                ec, dc = st.columns(2)
                if ec.button("✏️ Edit game", key=f"edit_g_{g['game_id']}", use_container_width=True):
                    import copy
                    st.session_state.lg_game = copy.deepcopy(g)
                    st.session_state["editing_game_id"] = g["game_id"]
                    st.session_state["lg_current_inning"] = g.get("current_inning", 1)
                    st.session_state["_nav_idx"] = _pages.index("⚾ Log Game")
                    st.rerun()
                if dc.button("🗑️ Delete game", key=f"del_g_{g['game_id']}", use_container_width=True):
                    games_data["games"] = [x for x in games_data["games"] if x["game_id"] != g["game_id"]]
                    save_games_data(games_data, active_team_id)
                    st.rerun()

# ═══════════════════════════════════════════════════════════════════════════════
# PAGE: SETTINGS
# ═══════════════════════════════════════════════════════════════════════════════

elif page == "🆚 Opponents":
    st.markdown("## 🆚 Opponents")
    st.caption("Every team we've played, all time. The sidebar's Event and Tournament filters don't apply here; "
               "use the event buttons below instead.")
    _played = [g for g in all_games if g.get("result")]
    if not _played:
        st.info("No finished games yet.")
        st.stop()

    _tname = {t["id"]: t["name"] for t in tournaments}
    _ev_of = lambda g: _tid_event.get(g.get("tournament_id"), "Regular season")
    _events = sorted({_ev_of(g) for g in _played}, key=str.lower)
    _q = st.text_input("🔎 Search for an opponent", placeholder="e.g. Lobos, Nightrydas, Cocodrilos").strip().lower()
    _sel_ev = st.pills("Event", _events, selection_mode="multi", default=_events, key="opp_events",
                       help="Show only games from these events. USSSA tournaments are under UTRIP (USSSA).")
    _games_ev = [g for g in _played if _ev_of(g) in (_sel_ev or [])]

    # one row per opponent; names are grouped regardless of capitalization (Lobos = LOBOS)
    _opp_name, _opp_games = {}, {}
    for g in sorted(_games_ev, key=lambda g: (g["date"], g["game_id"])):
        k = g["opponent"].strip().lower()
        _opp_name[k] = g["opponent"].strip()  # newest spelling wins
        _opp_games.setdefault(k, []).append(g)
    _keys = [k for k in _opp_games if _q in k]

    if not _sel_ev:
        st.info("Pick at least one event above.")
    elif not _keys:
        st.info("No opponent matches that search in the selected events." if _q else "No games in the selected events.")
    else:
        def _rec(gs):
            w, l, t = (sum(g["result"] == r for g in gs) for r in ("W", "L", "T"))
            return f"{w}-{l}" + (f"-{t}" if t else "")

        def _win_pct(gs):  # ties count as half a win
            return round(100 * (sum(g["result"] == "W" for g in gs) + 0.5 * sum(g["result"] == "T" for g in gs)) / len(gs))

        _rows = []
        for k in _keys:
            gs = _opp_games[k]
            rs, ra = sum(g["team_runs"] or 0 for g in gs), sum(g["opp_runs"] or 0 for g in gs)
            _rows.append({"Opponent": _opp_name[k], "GP": len(gs), "W-L": _rec(gs), "Win %": _win_pct(gs),
                          "Diff": rs - ra, "Runs": f"{rs}-{ra}",
                          "Events": ", ".join(sorted({_ev_of(g) for g in gs}, key=str.lower)),
                          "Last": gs[-1]["date"]})
        _sorts = {
            "Most games played": (["GP", "Last"], [False, False]),
            "Best win %": (["Win %", "GP"], [False, False]),
            "Worst win %": (["Win %", "GP"], [True, False]),
            "Best run diff": (["Diff"], [False]),
            "Worst run diff": (["Diff"], [True]),
            "Most recent": (["Last"], [False]),
            "Name (A-Z)": (["_name"], [True]),
        }
        _sort = st.selectbox("Sort by", list(_sorts), key="opp_sort")
        _tbl = pd.DataFrame(_rows)
        _tbl["_name"] = _tbl["Opponent"].str.lower()
        _by, _asc = _sorts[_sort]
        _tbl = _tbl.sort_values(_by, ascending=_asc, kind="stable").drop(columns="_name")
        _tbl["Last"] = pd.to_datetime(_tbl["Last"]).dt.strftime("%m/%d/%y")
        st.markdown(f"##### {len(_tbl)} opponent{'s' if len(_tbl) != 1 else ''}")
        st.dataframe(_tbl, hide_index=True, use_container_width=True, column_config={
            # pixel widths keep the key columns on a phone screen; the rest scroll sideways
            "Opponent": st.column_config.TextColumn(width=110, pinned=True),
            "GP": st.column_config.NumberColumn(width=36, help="Games played"),
            "W-L": st.column_config.TextColumn(width=44),
            "Win %": st.column_config.NumberColumn(width=56, format="%d%%"),
            "Diff": st.column_config.NumberColumn(width=46, format="%+d", help="Run differential"),
            "Runs": st.column_config.TextColumn(width=60, help="Runs for - runs against"),
            "Events": st.column_config.TextColumn(width=150),
            "Last": st.column_config.TextColumn(width=70, help="Last played"),
        })

        _order = _tbl["Opponent"].tolist()
        _pick = st.selectbox("See every game against", _order, key=f"opp_pick_{_q}")
        _pg = _opp_games[_pick.lower()]
        _rs, _ra = sum(g["team_runs"] or 0 for g in _pg), sum(g["opp_runs"] or 0 for g in _pg)
        _w, _l = sum(g["result"] == "W" for g in _pg), sum(g["result"] == "L" for g in _pg)
        _cls = "green" if _w > _l else ("red" if _l > _w else "")
        st.markdown(
            f'<div class="badges" style="display:flex;gap:8px;flex-wrap:wrap;margin:4px 0 12px">'
            f'<span class="badge {_cls}">{_rec(_pg)} vs {_pick}</span>'
            f'<span class="badge">{_win_pct(_pg)}% wins</span>'
            f'<span class="badge">Runs {_rs}-{_ra} ({_rs - _ra:+d})</span></div>', unsafe_allow_html=True)

        # one compact two-line row per game, so it fits a phone without sideways scrolling
        from html import escape as _esc
        _gl = ""
        for g in reversed(_pg):
            _ha = {"Home": "vs", "Away": "@"}.get(g.get("home_away"), "vs")
            _bits = [pd.Timestamp(g["date"]).strftime("%b %-d, %Y"), _tname.get(g.get("tournament_id"), _ev_of(g))]
            _bits += [x for x in (g.get("stage"), " · ".join(y for y in (g.get("location"), g.get("field")) if y)) if x]
            _gl += (f'<div class="opp-game"><span class="res {g["result"]}">{g["result"]}</span>'
                    f'<div class="body"><div class="top">{g["team_runs"]}-{g["opp_runs"]} {_ha} {_esc(g["opponent"])}</div>'
                    f'<div class="sub">{_esc(" · ".join(_bits))}</div></div></div>')
        st.markdown(f'<div class="opp-games">{_gl}</div>', unsafe_allow_html=True)

        _vs = build_per_game_df(_pg, walks_as_hits)
        if not _vs.empty:
            st.markdown(f"##### Our hitting vs {_pick}")
            _vt = season_totals(_vs, walks_as_hits).sort_values(["OPS", "H"], ascending=False)
            # key stats fit on a phone screen; swipe right for hit types and the rest
            _want = ["player", "AB", "H", "HR", "RBI", "AVG", "OBP", "OPS",
                     "1B", "2B", "3B", "HR_OTF", "HR_ITP", "SLG", "BB", "SF", "R", "G"]
            _cfg = {c: st.column_config.NumberColumn(width=30) for c in _want if c != "player"}
            _cfg.update({c: st.column_config.NumberColumn(width=48, format="%.3f") for c in ("AVG", "OBP", "SLG", "OPS")})
            _cfg["RBI"] = st.column_config.NumberColumn(width=36)
            _cfg["HR_OTF"] = st.column_config.NumberColumn("OTF", width=40, help="Home runs over the fence")
            _cfg["HR_ITP"] = st.column_config.NumberColumn("ITP", width=40, help="Inside-the-park home runs")
            _cfg["SF"] = st.column_config.NumberColumn(width=36, help="Sac flies")
            _cfg["G"] = st.column_config.NumberColumn(width=36, help="Games")
            _cfg["Player"] = st.column_config.TextColumn(width=80, pinned=True)
            st.dataframe(_vt[[c for c in _want if c in _vt.columns]].rename(columns={"player": "Player"}),
                         column_config=_cfg, hide_index=True, use_container_width=True)

elif page == "📸 Photos":
    st.markdown("## 📸 Photos")
    PHOTOS_DIR.mkdir(parents=True, exist_ok=True)
    _captions = _load(CAPTIONS_FILE, {})
    _exts = {".jpg", ".jpeg", ".png", ".webp"}
    _pics = sorted((p for p in PHOTOS_DIR.iterdir() if p.suffix.lower() in _exts),
                   key=lambda p: p.stat().st_mtime, reverse=True)

    with st.expander("➕ Add photos (team login)"):
        if _team_gate("photos"):
            _ups = st.file_uploader("Choose one or more photos", type=["jpg", "jpeg", "png", "webp"],
                                    accept_multiple_files=True)
            _cap = st.text_input("Caption (optional, applied to every photo in this upload)")
            if st.button("Save photos", disabled=not _ups):
                import io, re, time
                from PIL import Image
                for up in _ups:
                    img = Image.open(up).convert("RGB")
                    img.thumbnail((1600, 1600))
                    buf = io.BytesIO()
                    img.save(buf, "JPEG", quality=85)
                    stem = re.sub(r"[^a-z0-9]+", "-", Path(up.name).stem.lower()).strip("-") or "photo"
                    dest = PHOTOS_DIR / f"{stem}-{int(time.time())}.jpg"
                    dest.write_bytes(buf.getvalue())
                    _github_sync(dest, buf.getvalue())
                    if _cap:
                        _captions[dest.name] = _cap
                if _cap:
                    _save(CAPTIONS_FILE, _captions)
                st.success(f"Saved {len(_ups)} photo(s).")
                st.rerun()

    if not _pics:
        st.info("No photos yet. Use **Add photos** above.")
    else:
        _cols = st.columns(3)
        for i, p in enumerate(_pics):
            with _cols[i % 3]:
                st.image(_img_bytes(p, 900), caption=_captions.get(p.name, ""), use_container_width=True)

elif page == "⚙️ Settings":
    st.markdown("## ⚙️ Settings")

    tab_teams, tab_tourns = st.tabs(["🏟️ Teams", "🏆 Tournaments"])

    with tab_teams:
        st.markdown("#### Teams")
        teams = config.get("teams", [])

        for i, team in enumerate(teams):
            game_count = len(_load(_games_file(team["id"]), {"games": []}).get("games", []))
            player_count = len(_load(_roster_file(team["id"]), {"players": []}).get("players", []))
            c1, c2 = st.columns([4, 1])
            c1.markdown(f"**{team['name']}** · {player_count} player{'s' if player_count != 1 else ''} · {game_count} game{'s' if game_count != 1 else ''}")
            active_indicator = " ← active" if team["id"] == active_team_id else ""
            c1.caption(f"`{team['id']}`{active_indicator}")
            del_disabled = len(teams) <= 1 or team["id"] == active_team_id
            if c2.button("✕", key=f"del_team_{i}", disabled=del_disabled,
                         help="Switch to another team before deleting this one" if team["id"] == active_team_id else "Cannot delete the only team" if len(teams) <= 1 else ""):
                config["teams"].pop(i)
                save_config(config)
                st.rerun()

        st.markdown("---")
        st.markdown("#### Add New Team")
        with st.form("add_team"):
            new_team_name = st.text_input("Team name", placeholder="e.g. Outlaws")
            if st.form_submit_button("Create Team"):
                if not new_team_name.strip():
                    st.error("Name required.")
                else:
                    tid = _slug(new_team_name.strip(), {t["id"] for t in teams})
                    config["teams"].append({"id": tid, "name": new_team_name.strip()})
                    save_config(config)
                    save_roster({"players": []}, tid)
                    save_games_data({"tournaments": [], "games": []}, tid)
                    st.success(f"Team **{new_team_name.strip()}** created! Switch to it using the team selector in the sidebar.")
                    st.rerun()

    with tab_tourns:
        st.markdown(f"#### Tournaments — {active_team_name}")
        tourn_list = games_data.get("tournaments", [])

        if "editing_tourn" not in st.session_state:
            st.session_state.editing_tourn = None

        if tourn_list:
            for i, t in enumerate(tourn_list):
                game_count = sum(1 for g in all_games if g.get("tournament_id") == t["id"])
                if st.session_state.editing_tourn == i:
                    ec1, ec2, ec3, ec4 = st.columns([3, 1, 1, 1])
                    new_tname = ec1.text_input("Name", value=t["name"], key=f"ren_tname_{i}",
                                               label_visibility="collapsed")
                    new_tyear = ec2.text_input("Year", value=t.get("year", ""), key=f"ren_tyear_{i}",
                                               label_visibility="collapsed")
                    if ec3.button("Save", key=f"ren_tsave_{i}"):
                        if new_tname.strip():
                            tourn_list[i]["name"] = new_tname.strip()
                            tourn_list[i]["year"] = new_tyear.strip()
                            games_data["tournaments"] = tourn_list
                            save_games_data(games_data, active_team_id)
                            st.session_state.editing_tourn = None
                            st.rerun()
                    if ec4.button("Cancel", key=f"ren_tcancel_{i}"):
                        st.session_state.editing_tourn = None
                        st.rerun()
                else:
                    c1, c2, c3 = st.columns([4, 1, 1])
                    c1.markdown(f"**{t['name']}** · {t.get('year', '')} · {game_count} game{'s' if game_count != 1 else ''}")
                    if active_tournament_id == t["id"]:
                        c1.caption("← active filter")
                    if c2.button("✏️", key=f"ren_tourn_{i}", help="Rename"):
                        st.session_state.editing_tourn = i
                        st.rerun()
                    del_disabled = game_count > 0
                    if c3.button("✕", key=f"del_tourn_{i}", disabled=del_disabled,
                                 help="Remove all games from this tournament first"):
                        tourn_list.pop(i)
                        games_data["tournaments"] = tourn_list
                        save_games_data(games_data, active_team_id)
                        if active_tournament_id == t["id"]:
                            st.session_state.active_tournament_id = None
                        st.rerun()
        else:
            st.info("No tournaments yet.")

        st.markdown("---")
        st.markdown("#### Add Tournament")
        with st.form("add_tourn"):
            tc1, tc2 = st.columns(2)
            new_tourn_name = tc1.text_input("Name", placeholder="e.g. Summer 2026")
            new_tourn_year = tc2.text_input("Year", value=str(date.today().year))
            if st.form_submit_button("Add Tournament"):
                if not new_tourn_name.strip():
                    st.error("Name required.")
                else:
                    tid = _slug(new_tourn_name.strip(), {t["id"] for t in tourn_list})
                    tourn_list.append({
                        "id": tid,
                        "name": new_tourn_name.strip(),
                        "year": new_tourn_year.strip() or str(date.today().year),
                    })
                    games_data["tournaments"] = tourn_list
                    save_games_data(games_data, active_team_id)
                    st.success(f"Tournament **{new_tourn_name.strip()}** added!")
                    st.rerun()
