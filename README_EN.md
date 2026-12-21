<div align="center">

# Poetry Cloud (Wenxin · 文心诗云)

**Deterministic prosody verification, 330k-poem literary mining, and elite-guarded local evolution for human-AI classical Chinese poetry co-creation.**

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Zero Dependencies](https://img.shields.io/badge/Dependencies-Zero%20(Stdlib%20Only)-2EA44F)](#quick-start-copy--run)
[![Offline Tests](https://img.shields.io/badge/Offline%20Tests-160%20Passed-2EA44F)](#offline-verification--tests)
[![Agent Skill](https://img.shields.io/badge/Agent%20Skill-compose--wenxin-7B61FF)](#install-as-an-ai-agent-skill)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[中文](README.md) | **English**

</div>

---

**Poetry Cloud (Wenxin)** is a **zero-dependency (Python 3.10+ standard library only)** toolkit and portable Agent Skill for classical Chinese poetry composition, deterministic prosody checking, corpus-backed statistical hints, and structured human-AI revision.

Instead of asking LLMs to guess classical tone patterns and rhyme groups purely from probabilities, Poetry Cloud combines:

- **Deterministic prosody & repetition linting (`form/`)**: 16 regulated verse templates (5/7-char quatrains & octaves, *Pingshui* rhyme) + 22 authoritative Song *Ci* forms (*Cilin Zhengyun*), read-only Traditional/Simplified variant lookup fallback, and mandatory-repeat-aware character linting.
- **Top-1 gated poetics routing (`poetics/`)**: 49 paired close-reading craft cards routed strictly on demand (`NO_CARD_NEEDED` / `CARD_TRIGGERED` / `TOOL_REDIRECT`) to avoid context dilution.
- **Full-corpus literary mining (`round4/`)**: 50 ms statistical hints (`cliche`, `author`, `pivot`, `imagery`) mined from 332,867 Tang & Song poems (3.03M clauses) across 537 canonical imagery concepts.
- **Poetry Cloud v1.0 co-creation engine (`poetry-cloud/`)**: 0-token candidate recall, deterministic beam assembly, local weak-couplet burst with `elite_guard` (a revision only replaces the draft if it wins anonymous blind pairwise evaluation), and interactive slot drawers (`cloud swap`).
- **Portable Agent Skill (`.agents/skills/compose-wenxin/`)**: Self-contained 29-file skill bundle ready to drop into Claude Code, Codex, Cursor, or Antigravity.

---

## Real Showcase: Local Couplet Evolution (`Holdout-Cloud-6 / C706`)

From Round 7 cross-model blind evaluation ([`examples/wulv_draft.txt`](examples/wulv_draft.txt) → [`examples/wulv_final.txt`](examples/wulv_final.txt), full co-creation card in [`experiments/round7_cloud_eval/human_cloud_showcase.md`](experiments/round7_cloud_eval/human_cloud_showcase.md)):

> **Task**: Lock the author's first 4 lines (a modern winter railway platform farewell) and revise the remaining 4 lines under strict 5-character regulated verse (*Wulv*, *Pingshui* rhyme) with zero character repeats.

| Before (`examples/wulv_draft.txt`) | After Local Evolution (`examples/wulv_final.txt`) |
|---|---|
| `站台风色紧，挥手入车厢。` *(locked)*<br>`汽笛惊寒雾，残灯照铁梁。` *(locked)*<br>`此去路途远，相思夜未央。` *(tone violations + cliché)*<br>`回身归路黑，独看月如霜。` *(tone violations + repeated `路`)* | `站台风色紧，挥手入车厢。` *(locked)*<br>`汽笛惊寒雾，残灯照铁梁。` *(locked)*<br>`隔窗人影淡，轨外雪痕长。` *(L3 burst winner)*<br>`回望家山黑，凝眸月似霜。` *(adapted closing)* |
| - `form/check.py`: **FAIL** (4 prosody errors in lines 5–8)<br>- `form/lint.py`: high-severity repeat `路` (lines 5 & 7), lexical diversity `0.975` | - `form/check.py`: **0 prosody errors** (`errors: []`)<br>- `form/lint.py`: **0 repeats, 0 advisories**, 40/40 unique chars (`1.00`)<br>- Cross-model blind judge result: **2–0 unanimous win** over single-pass champion `B_gated` |

---

## Architecture

```mermaid
flowchart LR
    U["Prompt / Seed Lines / Draft"] --> M{"Opt-in Routing"}

    M -->|"Mode 1 · Lightweight"| G["Top-1 Route Gate<br/>poetics/route_gate.py (49 cards)"]
    G -->|"CARD_TRIGGERED"| C1["Single-pass Draft / Revision"]
    G -->|"NO_CARD_NEEDED"| C1

    M -->|"Mode 2 · Poetry Cloud"| L1["L0/L1 0-Token Multi-Source Recall<br/>cloud_miner.py"]
    DB1[("3.0M Clause Index<br/>concordance.sqlite3")] -.-> L1
    DB2[("330k Corpus Mining DB<br/>wenxin_knowledge.sqlite3")] -.-> L1
    G -.-> L1

    L1 --> L2["L2 Couplet Assembly & Hard Filter<br/>cloud_assembler.py (T1/T2/T3)"]
    L2 --> L3["L3 Local Burst + Elite Guard<br/>cloud_evolve.py"]
    L3 --> L4["L4 Slot Drawer Swap & Card Render<br/>cloud swap / cloud render"]

    C1 --> V["Deterministic Check & Lint<br/>form/check.py + form/lint.py"]
    L2 --> V
    L3 --> V
    V --> OUT["Verified Output with Line Provenance"]
```

---

## Quick Start (Copy & Run)

Requires **Python 3.10+** with **zero pip installs**. Everything below runs immediately out of the box without downloading the large corpus databases.

### 1. Prosody Checking & Character Repetition Linting

```powershell
# Diagnose the draft (catches 4 tone errors in lines 5-8; exit code 1)
python -X utf8 -B form/check.py check 五律 examples/wulv_draft.txt

# Lint character repetitions (catches high-severity repeat "路" in lines 5 & 7)
python -X utf8 -B form/lint.py --form 五律 --file examples/wulv_draft.txt

# Verify the evolved final poem (0 errors, 40/40 unique chars)
python -X utf8 -B form/check.py check 五律 examples/wulv_final.txt
python -X utf8 -B form/lint.py --form 五律 --file examples/wulv_final.txt

# Classic quatrain & Song Ci form check (auto-exempts mandatory repeats in Rumengling lines 5-6)
python -X utf8 -B form/check.py check 五绝 examples/wujue_classic.txt
python -X utf8 -B form/lint.py --form 如梦令/后唐庄宗体 --file examples/ci_rumengling.txt
```

### 2. Top-1 Craft Card Routing & 50 ms Cliché Hints

```powershell
# Retrieve the single Top-1 craft card when facing a structural bottleneck
python -X utf8 -B poetics/route_gate.py gate --query "律诗中间两联静态写景 怎么让空间时间动起来" --top 1

# Sub-second statistical cliché check backed by 3.03M classical clauses
python -X utf8 -B round4/mining/query.py cliche --text "明月照清风，相思夜未央" --limit 3

# Offline anthology & Song Ci close-reading lookup via the portable skill
python -X utf8 -B .agents/skills/compose-wenxin/scripts/find.py route "同一个动作 前后换义" --limit 2
```

### 3. Rebuild the Full 3.0M-Clause Corpus (Optional)

The large SQLite databases (`corpus/wenxin.sqlite3`, 304 MB; `concordance/concordance.sqlite3`, 565 MB) are excluded from Git and can be deterministically rebuilt from pinned upstream [`chinese-poetry/chinese-poetry`](https://github.com/chinese-poetry/chinese-poetry) commit `b8594f81a89752241442f2ce267d6f66f96704ee`:

```powershell
python -X utf8 corpus/corpus.py fetch --jobs 6
python -X utf8 corpus/corpus.py build --report corpus/coverage.json
python -X utf8 concordance/index.py build
python -X utf8 concordance/index.py status --check-current
```

Once built, full-corpus constrained cento search (`cento`) and contextual character refinement (`lianzi`) unlock immediately (see [`poetry-cloud/README.md`](poetry-cloud/README.md)).

---

## Install as an AI Agent Skill

Copy the self-contained [`.agents/skills/compose-wenxin/`](.agents/skills/compose-wenxin/) folder (51-line `SKILL.md` + 29 bundled references, 646 anthology entries, 22 *Ci* forms, `route_gate.py`, and `lint.py`) into your agent's skill directory:

- **Codex / Agent Skills**: `<workspace>/.agents/skills/compose-wenxin` or `~/.agents/skills/compose-wenxin`
- **Claude Code**: `~/.claude/skills/compose-wenxin`
- **Antigravity / Gemini CLI**: `~/.gemini/config/skills/compose-wenxin`

Design principle established by Round 6 cross-model ablations: all tools in `compose-wenxin` are strictly **opt-in**—mandatory pre-flight checklists degrade fluency on strong writer models, whereas on-demand Top-1 gating (`B-Gated`) and post-draft linting consistently improve quality.

---

## Cross-Model Blind Evaluation Summary (Rounds 5–7)

- **Round 5 (`Holdout-8`, 24 matchups / 48 votes, Gemini + DeepSeek, 79.2% agreement, κ = 0.583)**: Top-1 gated `B-Gated` achieved **78.1% overall win rate (25/32)** and beat the frozen Round 3 baseline **10–6 (62.5%, 8/8 judge agreement)**.
- **Round 6 (`Holdout-6B`, 30/30 hard checks passed)**: Single-pass `B_v2_lint` ranked first (**15/24, 62.5%**); cross-author ablations confirmed opt-in tooling outperforms forced pre-flight pipelines.
- **Round 7 (`Holdout-Cloud-6`, 6/6 hard checks both arms, 12 cross-model votes)**: `Cloud_v1` tied the Round 6 single-pass champion overall (**6/12 vs 6/12, 50.0%**) while winning **2–0 unanimously** on multi-couplet regulated verse assembly (`C703`) and local neck-couplet revision (`C706`). See [`experiments/round7_cloud_eval/results_cloud6.md`](experiments/round7_cloud_eval/results_cloud6.md).

---

## Offline Verification & Tests

Matches [`.github/workflows/ci.yml`](.github/workflows/ci.yml) (**160 offline tests**, zero large-DB dependencies):

```powershell
python -X utf8 -B integrations/build_skill.py --check
python -X utf8 -B -m unittest discover -s form
python -X utf8 -B -m unittest discover -s poetics
python -X utf8 -B -m unittest discover -s integrations
python -X utf8 -B -m unittest discover -s round4/mining
python -X utf8 -B -m unittest discover -s poetry-cloud -p "test_cloud*.py"
```

---

## License & Third-Party Notices

Original code and documentation are licensed under the **[MIT License](LICENSE)**. Upstream dataset and rhyme-table attributions (`chinese-poetry`, `chinese_word_rhyme`, *Ci* meter references) are listed in **[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)**.
