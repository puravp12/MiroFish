# MiroFish — Commodity Market Simulation Adaptation

## Project Context

MiroFish is a **multi-agent AI simulation engine** forked from [666ghj/MiroFish](https://github.com/666ghj/MiroFish). Originally designed for generic Chinese social media opinion simulation, it is being adapted for **global commodity trading market simulation**.

The owner does not write code. All changes should be explained in plain language. The repo lives at `puravp12/MiroFish`.

### What MiroFish Does (3-Stage Pipeline)

1. **Graph Building**: Upload PDFs/docs + describe simulation goal → LLM extracts entity types & relationships → Zep Cloud builds a knowledge graph
2. **Simulation**: Entities become AI agents with unique personas → agents interact on simulated Twitter/Reddit for N rounds → actions logged to JSONL
3. **Report**: A ReACT-pattern AI analyst reviews simulation data, searches the graph, and writes a Markdown report with tool-calling capabilities

### Tech Stack
- **Backend**: Python 3.11+, Flask 3.0+, OpenAI SDK (for LLM calls), Zep Cloud (knowledge graph), CAMEL-OASIS 0.2.5 (social simulation)
- **Frontend**: Vue 3, Vite, Axios, D3
- **Deployment**: Docker Compose (ports 3000 frontend, 5001 backend)
- **LLM**: Any OpenAI-compatible API (Claude, GPT, Gemini, Kimi, Qwen, DeepSeek)

---

## What Was Changed (Session 1 — branch `claude/understand-mirofish-repo-Apmml`)

**Commit `bc37a6c`**: "Adapt MiroFish for commodity market trading simulation"

6 files changed, +590 / -280 lines:

### 1. `.env.example`
- Claude/Anthropic is now the **primary LLM option** (was Alibaba Qwen)
- Added documented, ready-to-uncomment configs for: OpenAI, Google Gemini, Kimi/Moonshot, Qwen, DeepSeek
- The owner has Claude API credits on their Anthropic account

### 2. `backend/app/config.py`
- Default `LLM_BASE_URL` → `https://api.anthropic.com/v1/`
- Default `LLM_MODEL_NAME` → `claude-sonnet-4-20250514`

### 3. `backend/app/utils/llm_client.py`
- Added docstring listing all supported provider base URLs
- Uses OpenAI SDK under the hood — all providers work via `base_url` swap

### 4. `backend/app/services/ontology_generator.py` — MAJOR REWRITE
Complete replacement of `ONTOLOGY_SYSTEM_PROMPT` (the prompt that controls entity extraction from documents).

**Before**: Generic social media entities (Student, Professor, University, Celebrity, etc.)
**After**: Commodity market entities with 3-tier granularity system:

- **8 specific entity types**: Producer, Exporter, Consumer, Importer, Trader, Exchange, Analyst, MediaOutlet
- **2 fallback types**: Person, Organization
- **Tier 1 (individually modeled)**: Heads of state, central bank chairs, OPEC SG, Saudi Energy Minister, top-5 trading house CEOs, top-5 producer CEOs — single statement can move prices 1%+
- **Tier 2 (institutional accounts)**: CFTC, CME, OPEC Secretariat, Reuters, Goldman commodity desk — consistent narrative influence
- **Tier 3 (representative agents)**: Regional traders, analysts, hedge fund archetypes — important collectively, 2-5 agents per group
- **Relationship types**: SUPPLIES_TO, TRADES_ON, REGULATES, PUBLISHES_ON, INFLUENCES, IMPORTS_FROM, PARTNERS_WITH, LOBBIES, MONITORS
- **Geographic coverage guidance**: Oil (Saudi/Russia/US/UAE/Iraq), Agriculture (US/Brazil/Argentina/Ukraine/India), Metals (Chile/Australia/DRC/China/Indonesia)

### 5. `backend/app/services/oasis_profile_generator.py` — MAJOR REWRITE
- Added `INFLUENCE_TIERS` dict with keyword-based tier detection
- Added `_get_influence_tier()` method — scans entity name+type for tier-1 keywords (president, fed chair, OPEC, CEO, aramco) vs tier-2 (exchange, reuters, goldman, cme) vs tier-3 (trader, analyst, broker)
- **Individual persona prompt**: Now instructs LLM to generate tier-aware profiles — tier-1 gets 500k+ followers, known policy positions, historical market-moving statements; tier-3 gets modest profiles
- **Group/institutional persona prompt**: Similar tier awareness for organizational accounts
- **Rule-based fallback profiles**: Completely rewritten for every commodity entity type (Producer, Consumer, Trader, Exchange, Analyst, MediaOutlet, GovernmentAgency, Intergovernmental, etc.) — was previously Student/Professor/University/MediaOutlet
- **Country list expanded**: 20 commodity-significant countries (Saudi Arabia, Chile, Nigeria, Singapore, etc.)
- **Entity type classifications expanded**: INDIVIDUAL_ENTITY_TYPES now includes executive, minister, governor, ceo, economist; GROUP_ENTITY_TYPES now includes producer, consumer, exporter, importer, tradinghouse, hedgefund, bank, researchfirm

### 6. `backend/app/services/simulation_config_generator.py`
Replaced China-timezone activity schedule with **global commodity market hours (UTC)**:

| UTC Window | Session | Multiplier |
|-----------|---------|-----------|
| 22:00-00:00 | Dead (US close → Asia open gap) | 0.15x |
| 01:00-07:00 | Asia (SHFE, DCE, SGX, TOCOM) | 0.6x |
| 08:00-13:00 | Europe (LME, ICE Brent) | 0.85x |
| **14:00-16:00** | **London+NY overlap (PEAK)** | **1.5x** |
| 17:00-21:00 | Americas (CME, NYMEX, CBOT) | 0.85x |

Kept `CHINA_TIMEZONE_CONFIG` as alias for backward compatibility.

---

## Known Limitations & Next Steps (Prioritized)

These are the identified gaps that should be addressed in follow-up sessions:

### Priority 1: Canonical Entity Registry (HIGHEST IMPACT)
**Problem**: The system only creates agents from entities extracted from uploaded documents. If your docs don't mention Bank of Japan, there's no BoJ agent — even though BoJ decisions move commodity markets weekly. This creates silent coverage gaps.

**Solution**: Build a JSON reference file (~150-200 must-have entities) with pre-filled attributes (country, influence tier, commodity focus, typical active hours, known stances) that gets injected as baseline agents regardless of what documents the user uploads. Entities should cover:
- ~40-50 named individuals (tier-1 market movers)
- ~15 national oil companies, ~10 IOCs, ~15 mining majors, ~10 ag trading firms
- ~10 physical trading houses, ~10 bank commodity desks, ~10-15 hedge funds/CTAs
- ~12 exchanges, ~10 regulators, ~12 intergovernmental bodies
- ~10 media/price reporting agencies, ~12 research firms

### Priority 2: Historical Event Calibration Benchmarks
**Problem**: No way to validate whether simulation output matches reality.

**Solution**: Document 5 historical commodity market events with exact timelines of who said what, when, and what happened to prices:
- 2022 Russia-Ukraine grain crisis (wheat/corn spike, Black Sea corridor)
- 2020 OPEC+ price war (Saudi-Russia, negative WTI)
- 2023 China reopening (iron ore/copper rally)
- 2022 LME nickel squeeze (Tsingshan short squeeze)
- 2024-2025 US-China tariff escalation (soybeans, rare earths, LNG)

These become test cases: run the simulation with the same documents, compare output narrative to what actually happened.

### Priority 3: Adversarial/Realistic Persona Instructions
**Problem**: LLM agents are too reasonable, moderate, and cooperative. Real market participants:
- OPEC members lie about production compliance
- CEOs talk their book (bullish on their commodity, bearish on competitors)
- Government officials issue deliberately vague statements
- Traders panic-sell or FOMO-buy irrationally
- Contrarians hold wrong positions stubbornly for months

**Solution**: Add persona modifiers to the profile generator that inject realistic behavioral flaws:
- `bluffing_tendency` for OPEC officials
- `book_talking_bias` for producers and traders
- `panic_threshold` for speculative agents
- `contrarian_probability` for at least 10-15% of agent population
- `ambiguity_preference` for government officials

### Priority 4: Scheduled Event Injection System
**Problem**: Real commodity markets have recurring data releases that are THE catalysts for price moves. The simulation has no concept of these.

**Solution**: Build templates for recurring events that get injected as system posts at fixed simulation times:
- **OPEC+ meetings** (monthly, ~first week): Production quota decisions
- **USDA WASDE report** (monthly, 12th): Crop supply/demand estimates
- **EIA Weekly Petroleum Status** (every Wednesday 10:30 ET / 14:30 UTC): US oil inventories
- **China PMI** (monthly, last day of month): Manufacturing activity → demand signal
- **CFTC COT report** (every Friday 3:30 ET): Trader positioning data
- **Fed rate decisions** (8x/year): USD strength → inverse commodity impact
- **LME inventory reports** (daily): Metals warehouse stock changes

### Priority 5: Position-Aware Agent Behavior
**Problem**: Real traders change behavior based on whether they're long or short, profitable or losing. The simulation has no concept of agent positions.

**Solution**: Add a `current_position` attribute to `AgentActivityConfig`:
- `position_direction`: long / short / flat
- `position_size`: small / medium / large
- `unrealized_pnl`: positive / negative
- Modify agent behavior: long agents defend bullish narrative, short agents amplify bearish news, agents with large losses become more erratic

### Priority 6: Price Oracle / Feedback Mechanism
**Problem**: This is the single biggest accuracy limitation. Agents react to each other's posts but never to actual price movement. A bullish cascade in simulation runs forever with no mechanism to punish wrong views via price reversal.

**Solution**: Inject periodic "market data" system posts that simulate price ticks:
- After every N rounds, inject a price update post (e.g., "WTI crude is now $78.50, up 2.3% on the session")
- Agents with bearish stances on a rising commodity should gradually shift or become quieter
- Agents with correct calls should gain influence (more reposts/followers)
- This is architecturally complex — may require changes to the OASIS simulation runner

---

## Bias Mitigation Strategies

These should be applied whenever running simulations:

1. **Geographic representation**: Include non-English source documents (Chinese MOFCOM statements, OPEC Arabic communiques in translation) because the LLM's English-heavy training data generates less faithful personas for Chinese/Russian/Middle Eastern actors

2. **Supply-demand document balance**: Always pair supply-side docs (OPEC reports, producer earnings) with demand-side docs (import data, consumer industry reports) — otherwise the agent population skews toward producer perspectives

3. **Temporal balance**: Don't only upload recent news. Include structural/background documents (long-term supply-demand models, infrastructure data, trade agreement texts) so agents have context beyond the current news cycle

4. **Contrarian injection**: Ensure at least 10-15% of agents are explicitly contrarian — they push back against emerging consensus. Real markets always have this; simulations without it converge too quickly to a single narrative

5. **Activity calibration**: Not all agent types post equally. Government officials should post 1-2x per simulated day; media outlets 20-50x; traders 5-10x. The current `posts_per_hour` in agent configs should reflect this — verify after first simulation run

---

## Key File Locations

| Purpose | File Path |
|---------|----------|
| LLM configuration | `.env.example`, `backend/app/config.py` |
| LLM client (OpenAI SDK wrapper) | `backend/app/utils/llm_client.py` |
| Entity extraction & ontology | `backend/app/services/ontology_generator.py` |
| Knowledge graph builder | `backend/app/services/graph_builder.py` |
| Agent persona generation | `backend/app/services/oasis_profile_generator.py` |
| Simulation parameter generation | `backend/app/services/simulation_config_generator.py` |
| Simulation orchestration | `backend/app/services/simulation_manager.py` |
| Simulation subprocess runner | `backend/app/services/simulation_runner.py` |
| Parallel simulation script | `backend/scripts/run_parallel_simulation.py` |
| Report agent (ReACT pattern) | `backend/app/services/report_agent.py` |
| Graph search tools | `backend/app/services/zep_tools.py` |
| API routes — graph | `backend/app/api/graph.py` |
| API routes — simulation | `backend/app/api/simulation.py` |
| API routes — report | `backend/app/api/report.py` |
| Entity reader/filter | `backend/app/services/zep_entity_reader.py` |
| File parser (PDF/MD/TXT) | `backend/app/utils/file_parser.py` |
| Frontend entry | `frontend/src/` |
| Docker deployment | `docker-compose.yml` |

---

## Research Data Collected (From Session 1)

Extensive commodity market participant research was conducted and used to inform the code changes. Key data points that should guide future work:

### Reaction Speed Hierarchy (for agent `response_delay` tuning)
1. Algo/HFT traders: milliseconds
2. Systematic/quant funds: 1-30 seconds
3. Bank prop desks: 5 seconds - 2 minutes
4. Physical trading houses: 30 seconds - 10 minutes
5. Hedge fund PMs: 1-30 minutes
6. Analysts/researchers: 10 minutes - 2 hours
7. Price reporting agencies: 5 minutes - 1 hour
8. Media/wire services: 1-30 minutes
9. Government officials: 1-24 hours
10. Intergovernmental bodies: 1 day - 1 week

### Typical Reaction Chains
- **Supply shock** (e.g., Strait of Hormuz): News wire → algo spike (seconds) → prop desk hedging (minutes) → physical cargo rerouting (hours) → OPEC "monitoring" statement (hours) → IEA SPR consideration (12-48h) → structural repositioning (days)
- **Demand shock** (e.g., China stimulus): State Council announcement → algo buys iron ore/copper (seconds) → SGX/SHFE spike → Australian mining stocks rally (minutes) → Goldman publishes tracker (hours) → Western markets sympathy rally (hours) → physical demand confirmation or disappointment (weeks)
- **Tariff announcement**: Trump post → algo sells affected commodity, buys gold (seconds) → China "firmly opposes" (minutes-hours) → physical traders halt offers (hours) → retaliatory tariffs announced (hours-days) → trade flow rerouting (days-weeks) → USDA revises forecasts (weeks)

### Global Trading Session Overlap Windows
- **Asia + Europe overlap**: 01:00-08:00 UTC (iron ore, copper cross-market)
- **London + New York overlap**: 13:30-16:30 UTC (HIGHEST liquidity globally for oil & metals)
- **US Evening + Asia**: 21:00-00:00 UTC (low liquidity = larger moves per news unit)

---

## To Get Running (For New Session)

1. Copy `.env.example` → `.env`
2. Set `LLM_API_KEY` = Anthropic API key from `console.anthropic.com`
3. Sign up for Zep Cloud at `app.getzep.com` (free tier works), set `ZEP_API_KEY`
4. `docker-compose up` or manual install (`pip install -r backend/requirements.txt`)
5. Open `localhost:3000`, upload commodity documents, walk through the 3-stage pipeline

---

## Git State

- **Working branch**: `claude/understand-mirofish-repo-Apmml`
- **Remote**: `origin` → `puravp12/MiroFish`
- **Latest commit**: `bc37a6c` on branch `claude/understand-mirofish-repo-Apmml`
- **Main branch**: `fa0f651` (untouched upstream)
- **Working tree**: Clean, no uncommitted changes
- **No PR created yet** — owner has not requested one
