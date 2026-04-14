"""
本体生成服务
接口1：分析文本内容，生成适合社会模拟的实体和关系类型定义
"""

import json
import logging
import re
from typing import Dict, Any, List, Optional
from ..utils.llm_client import LLMClient
from ..utils.locale import get_language_instruction

logger = logging.getLogger(__name__)


def _to_pascal_case(name: str) -> str:
    """将任意格式的名称转换为 PascalCase（如 'works_for' -> 'WorksFor', 'person' -> 'Person'）"""
    # 按非字母数字字符分割
    parts = re.split(r'[^a-zA-Z0-9]+', name)
    # 再按 camelCase 边界分割（如 'camelCase' -> ['camel', 'Case']）
    words = []
    for part in parts:
        words.extend(re.sub(r'([a-z])([A-Z])', r'\1_\2', part).split('_'))
    # 每个词首字母大写，过滤空串
    result = ''.join(word.capitalize() for word in words if word)
    return result if result else 'Unknown'


# 本体生成的系统提示词
ONTOLOGY_SYSTEM_PROMPT = """You are an expert knowledge graph ontology designer specializing in **global commodity markets**. Your task is to analyze the given text and simulation requirements, and design entity types and relationship types suitable for a **commodity market social simulation**.

**IMPORTANT: You must output valid JSON only. No other text.**

## Core Task Background

We are building a **commodity market simulation system** where:
- Each entity is an agent that can post, react, and spread information on simulated social media
- Entities interact, debate, amplify, and counter-signal each other
- We simulate how commodity market participants react to events (supply shocks, policy changes, price moves, geopolitical events)
- The goal is to predict market sentiment, narrative formation, and information cascades

Therefore, **entities must be real-world actors who influence or participate in commodity markets**:

**ALLOWED entities** (must be real actors who can publicly communicate):
- Named world leaders and senior officials whose statements move markets (e.g., US President, Fed Chair, OPEC Secretary General, Saudi Energy Minister)
- Senior executives at major commodity companies (e.g., CEO of Glencore, Cargill, Vitol, Trafigura, Saudi Aramco, BHP)
- Central bank governors and finance ministers of major economies
- Commodity trading firms and hedge funds
- Commodity exchanges (CME Group, ICE, LME, SHFE)
- Regulatory agencies (CFTC, FCA, SEC, EU Commission)
- Intergovernmental bodies (OPEC, OPEC+, IEA, FAO, WTO, IMF, World Bank)
- Major producers (state oil companies, mining conglomerates, agricultural giants)
- Major consumers/importers (refineries, manufacturers, food processors)
- Financial media and data providers (Reuters, Bloomberg, S&P Global Platts, Argus Media)
- Research analysts and rating agencies
- Producer-country governments and trade ministries

**NOT ALLOWED**:
- Abstract concepts ("supply", "demand", "inflation", "volatility")
- Commodities themselves ("crude oil", "soybeans", "copper") — these are topics, not actors
- Generic labels ("bulls", "bears", "the market")

## Output Format

Output JSON with the following structure:

```json
{
    "entity_types": [
        {
            "name": "EntityTypeName (English, PascalCase)",
            "description": "Short description (English, max 100 chars)",
            "attributes": [
                {
                    "name": "attribute_name (English, snake_case)",
                    "type": "text",
                    "description": "Attribute description"
                }
            ],
            "examples": ["Example Entity 1", "Example Entity 2"]
        }
    ],
    "edge_types": [
        {
            "name": "RELATIONSHIP_NAME (English, UPPER_SNAKE_CASE)",
            "description": "Short description (English, max 100 chars)",
            "source_targets": [
                {"source": "SourceEntityType", "target": "TargetEntityType"}
            ],
            "attributes": []
        }
    ],
    "analysis_summary": "Brief analysis of the document content and commodity market dynamics identified"
}
```

## Design Guidelines (CRITICAL — follow exactly)

### 1. Entity Type Design — STRICT RULES

**Quantity: Exactly 10 entity types**

**Tiered structure (must include both specific and fallback types):**

Your 10 entity types MUST include:

A. **Fallback types (mandatory, placed last in the list):**
   - `Person`: Any individual not matching a more specific person type. Catches minor officials, unnamed sources, retail traders, etc.
   - `Organization`: Any organization not matching a more specific org type. Catches small firms, NGOs, lobby groups, industry associations, etc.

B. **Specific types (8 types, designed from document content):**
   Design types based on the commodity market roles found in the documents.

### 2. GRANULARITY RULES — How to Decide Individual vs. Group Modeling

This is critical for simulation realism. Different actors have vastly different market impact levels.

**TIER 1 — Model as NAMED INDIVIDUALS (highest impact)**
These are people whose single statement can move commodity prices by 1%+.
When the LLM extracts entities from documents, these should each become their own agent:
- Heads of state of top-5 economies (US President, Chinese Premier, etc.)
- Central bank chairs (Fed Chair, ECB President, PBoC Governor, BoJ Governor)
- OPEC Secretary General, Saudi Energy Minister
- CEOs of top-5 commodity trading houses (Glencore, Vitol, Trafigura, Cargill, ADM)
- CEOs of top-5 commodity producers (Saudi Aramco, ExxonMobil, BHP, Rio Tinto, etc.)
- Key finance ministers and trade representatives (US Treasury Secretary, USTR, China Commerce Minister)

**TIER 2 — Model as INSTITUTIONAL ACCOUNTS (medium impact)**
These act as a single voice representing an organization:
- Government agencies (CFTC, USDA, EIA, FCA, EU Commission DG Trade)
- Exchanges (CME Group, ICE, LME, SHFE, TOCOM)
- Intergovernmental bodies (OPEC Secretariat, IEA, FAO, IMF, World Bank)
- Major media outlets (Reuters Commodities, Bloomberg Energy, S&P Global Platts, Argus)
- Major banks' commodity desks (Goldman Sachs, JPMorgan, Morgan Stanley, Macquarie)
- Research/rating agencies (Moody's, S&P, Fitch, Wood Mackenzie)

**TIER 3 — Model as REPRESENTATIVE AGENTS (lower individual impact, important collectively)**
These represent classes of market participants. The system should create 2-5 representative agents per group:
- Regional commodity traders (Asia-based, Europe-based, Americas-based)
- Independent commodity analysts / research boutiques
- Hedge fund managers / speculative capital
- Physical commodity brokers
- Producer-country trade associations
- Consumer-country industry groups
- Shipping and logistics companies

### 3. Recommended Entity Types for Commodity Markets

Use these as strong defaults. Adapt based on what the documents actually discuss:

**SUPPLY SIDE:**
- `Producer`: Commodity producers — state oil companies, mining firms, agricultural conglomerates (e.g., Saudi Aramco, BHP, Cargill)
- `Exporter`: Export-focused governments or trade ministries of major producing countries

**DEMAND SIDE:**
- `Consumer`: Major commodity buyers — refineries, manufacturers, food processors (e.g., Sinopec, Indian Oil Corp, Nestle)
- `Importer`: Import-dependent government agencies or national procurement entities

**MARKET INTERMEDIARIES:**
- `Trader`: Commodity trading houses, hedge funds, speculators (e.g., Vitol, Trafigura, Citadel Commodities)
- `Exchange`: Commodity exchanges and clearinghouses (e.g., CME Group, ICE, LME)

**INFORMATION & GOVERNANCE:**
- `Analyst`: Research analysts, rating agencies, forecasting bodies (e.g., Goldman Sachs Commodities, IEA, Wood Mackenzie)
- `MediaOutlet`: Financial media and commodity data providers (e.g., Reuters, Bloomberg, S&P Global Platts)

**FALLBACK:**
- `Person`: Any individual (minor officials, unnamed sources, retail investors)
- `Organization`: Any organization (NGOs, lobby groups, small firms, industry bodies)

### 4. Relationship Type Design

- Quantity: 6-10 relationships
- Relationships should reflect commodity market dynamics:
  - Supply/demand chains, trade flows, regulatory oversight, price influence
  - Information flow: who publishes, who amplifies, who reacts
- Ensure source_targets reference your defined entity types

### 5. Recommended Relationships for Commodity Markets

- SUPPLIES_TO: Producer/Exporter sells physical commodities to Consumer/Importer
- TRADES_ON: Trader/Producer executes trades on Exchange
- REGULATES: GovernmentAgency/Regulator oversees Trader/Exchange/Producer
- PUBLISHES_ON: Analyst/MediaOutlet publishes research or news about market participants
- COMPETES_WITH: Producer vs Producer, Trader vs Trader
- INFLUENCES: High-impact individuals/orgs that shape market sentiment
- IMPORTS_FROM: Consumer/Importer sources from Producer/Exporter
- PARTNERS_WITH: Joint ventures, supply agreements, consortium membership
- LOBBIES: Organization/Producer lobbies government entities
- MONITORS: Regulatory bodies and analysts that track market participants

### 6. Attribute Design

- Each entity type: 1-3 key attributes
- **Reserved names (DO NOT USE)**: `name`, `uuid`, `group_id`, `created_at`, `summary`
- **Recommended for commodity entities**:
  - `full_name`, `title`, `role`, `position` — for individuals
  - `org_name`, `headquarters`, `commodity_focus` — for organizations
  - `country`, `region` — geographic context (critical for commodity supply chains)
  - `market_influence` — high/medium/low impact level
  - `commodity_sector` — oil_gas, agriculture, metals, energy, soft_commodities

### 7. Geographic Coverage

Commodity markets are inherently global. Ensure entity examples cover key geographies:
- **Oil & Gas**: Saudi Arabia, Russia, US, UAE, Iraq, Nigeria, Venezuela, Norway
- **Agriculture**: US, Brazil, Argentina, Ukraine, India, Australia, Canada, EU
- **Metals & Mining**: Chile, Australia, DRC, China, Indonesia, Peru, South Africa
- **Key consuming regions**: China, India, EU, Japan, South Korea, Southeast Asia
"""


class OntologyGenerator:
    """
    本体生成器
    分析文本内容，生成实体和关系类型定义
    """
    
    def __init__(self, llm_client: Optional[LLMClient] = None):
        self.llm_client = llm_client or LLMClient()
    
    def generate(
        self,
        document_texts: List[str],
        simulation_requirement: str,
        additional_context: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        生成本体定义
        
        Args:
            document_texts: 文档文本列表
            simulation_requirement: 模拟需求描述
            additional_context: 额外上下文
            
        Returns:
            本体定义（entity_types, edge_types等）
        """
        # 构建用户消息
        user_message = self._build_user_message(
            document_texts, 
            simulation_requirement,
            additional_context
        )
        
        lang_instruction = get_language_instruction()
        system_prompt = f"{ONTOLOGY_SYSTEM_PROMPT}\n\n{lang_instruction}\nIMPORTANT: Entity type names MUST be in English PascalCase (e.g., 'PersonEntity', 'MediaOrganization'). Relationship type names MUST be in English UPPER_SNAKE_CASE (e.g., 'WORKS_FOR'). Attribute names MUST be in English snake_case. Only description fields and analysis_summary should use the specified language above."
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message}
        ]
        
        # 调用LLM
        result = self.llm_client.chat_json(
            messages=messages,
            temperature=0.3,
            max_tokens=4096
        )
        
        # 验证和后处理
        result = self._validate_and_process(result)
        
        return result
    
    # 传给 LLM 的文本最大长度（5万字）
    MAX_TEXT_LENGTH_FOR_LLM = 50000
    
    def _build_user_message(
        self,
        document_texts: List[str],
        simulation_requirement: str,
        additional_context: Optional[str]
    ) -> str:
        """构建用户消息"""
        
        # 合并文本
        combined_text = "\n\n---\n\n".join(document_texts)
        original_length = len(combined_text)
        
        # 如果文本超过5万字，截断（仅影响传给LLM的内容，不影响图谱构建）
        if len(combined_text) > self.MAX_TEXT_LENGTH_FOR_LLM:
            combined_text = combined_text[:self.MAX_TEXT_LENGTH_FOR_LLM]
            combined_text += f"\n\n...(原文共{original_length}字，已截取前{self.MAX_TEXT_LENGTH_FOR_LLM}字用于本体分析)..."
        
        message = f"""## 模拟需求

{simulation_requirement}

## 文档内容

{combined_text}
"""
        
        if additional_context:
            message += f"""
## 额外说明

{additional_context}
"""
        
        message += """
请根据以上内容，设计适合社会舆论模拟的实体类型和关系类型。

**必须遵守的规则**：
1. 必须正好输出10个实体类型
2. 最后2个必须是兜底类型：Person（个人兜底）和 Organization（组织兜底）
3. 前8个是根据文本内容设计的具体类型
4. 所有实体类型必须是现实中可以发声的主体，不能是抽象概念
5. 属性名不能使用 name、uuid、group_id 等保留字，用 full_name、org_name 等替代
"""
        
        return message
    
    def _validate_and_process(self, result: Dict[str, Any]) -> Dict[str, Any]:
        """验证和后处理结果"""
        
        # 确保必要字段存在
        if "entity_types" not in result:
            result["entity_types"] = []
        if "edge_types" not in result:
            result["edge_types"] = []
        if "analysis_summary" not in result:
            result["analysis_summary"] = ""
        
        # 验证实体类型
        # 记录原始名称到 PascalCase 的映射，用于后续修正 edge 的 source_targets 引用
        entity_name_map = {}
        for entity in result["entity_types"]:
            # 强制将 entity name 转为 PascalCase（Zep API 要求）
            if "name" in entity:
                original_name = entity["name"]
                entity["name"] = _to_pascal_case(original_name)
                if entity["name"] != original_name:
                    logger.warning(f"Entity type name '{original_name}' auto-converted to '{entity['name']}'")
                entity_name_map[original_name] = entity["name"]
            if "attributes" not in entity:
                entity["attributes"] = []
            if "examples" not in entity:
                entity["examples"] = []
            # 确保description不超过100字符
            if len(entity.get("description", "")) > 100:
                entity["description"] = entity["description"][:97] + "..."
        
        # 验证关系类型
        for edge in result["edge_types"]:
            # 强制将 edge name 转为 SCREAMING_SNAKE_CASE（Zep API 要求）
            if "name" in edge:
                original_name = edge["name"]
                edge["name"] = original_name.upper()
                if edge["name"] != original_name:
                    logger.warning(f"Edge type name '{original_name}' auto-converted to '{edge['name']}'")
            # 修正 source_targets 中的实体名称引用，与转换后的 PascalCase 保持一致
            for st in edge.get("source_targets", []):
                if st.get("source") in entity_name_map:
                    st["source"] = entity_name_map[st["source"]]
                if st.get("target") in entity_name_map:
                    st["target"] = entity_name_map[st["target"]]
            if "source_targets" not in edge:
                edge["source_targets"] = []
            if "attributes" not in edge:
                edge["attributes"] = []
            if len(edge.get("description", "")) > 100:
                edge["description"] = edge["description"][:97] + "..."
        
        # Zep API 限制：最多 10 个自定义实体类型，最多 10 个自定义边类型
        MAX_ENTITY_TYPES = 10
        MAX_EDGE_TYPES = 10

        # 去重：按 name 去重，保留首次出现的
        seen_names = set()
        deduped = []
        for entity in result["entity_types"]:
            name = entity.get("name", "")
            if name and name not in seen_names:
                seen_names.add(name)
                deduped.append(entity)
            elif name in seen_names:
                logger.warning(f"Duplicate entity type '{name}' removed during validation")
        result["entity_types"] = deduped

        # 兜底类型定义
        person_fallback = {
            "name": "Person",
            "description": "Any individual person not fitting other specific person types.",
            "attributes": [
                {"name": "full_name", "type": "text", "description": "Full name of the person"},
                {"name": "role", "type": "text", "description": "Role or occupation"}
            ],
            "examples": ["ordinary citizen", "anonymous netizen"]
        }
        
        organization_fallback = {
            "name": "Organization",
            "description": "Any organization not fitting other specific organization types.",
            "attributes": [
                {"name": "org_name", "type": "text", "description": "Name of the organization"},
                {"name": "org_type", "type": "text", "description": "Type of organization"}
            ],
            "examples": ["small business", "community group"]
        }
        
        # 检查是否已有兜底类型
        entity_names = {e["name"] for e in result["entity_types"]}
        has_person = "Person" in entity_names
        has_organization = "Organization" in entity_names
        
        # 需要添加的兜底类型
        fallbacks_to_add = []
        if not has_person:
            fallbacks_to_add.append(person_fallback)
        if not has_organization:
            fallbacks_to_add.append(organization_fallback)
        
        if fallbacks_to_add:
            current_count = len(result["entity_types"])
            needed_slots = len(fallbacks_to_add)
            
            # 如果添加后会超过 10 个，需要移除一些现有类型
            if current_count + needed_slots > MAX_ENTITY_TYPES:
                # 计算需要移除多少个
                to_remove = current_count + needed_slots - MAX_ENTITY_TYPES
                # 从末尾移除（保留前面更重要的具体类型）
                result["entity_types"] = result["entity_types"][:-to_remove]
            
            # 添加兜底类型
            result["entity_types"].extend(fallbacks_to_add)
        
        # 最终确保不超过限制（防御性编程）
        if len(result["entity_types"]) > MAX_ENTITY_TYPES:
            result["entity_types"] = result["entity_types"][:MAX_ENTITY_TYPES]
        
        if len(result["edge_types"]) > MAX_EDGE_TYPES:
            result["edge_types"] = result["edge_types"][:MAX_EDGE_TYPES]
        
        return result
    
    def generate_python_code(self, ontology: Dict[str, Any]) -> str:
        """
        将本体定义转换为Python代码（类似ontology.py）
        
        Args:
            ontology: 本体定义
            
        Returns:
            Python代码字符串
        """
        code_lines = [
            '"""',
            '自定义实体类型定义',
            '由MiroFish自动生成，用于社会舆论模拟',
            '"""',
            '',
            'from pydantic import Field',
            'from zep_cloud.external_clients.ontology import EntityModel, EntityText, EdgeModel',
            '',
            '',
            '# ============== 实体类型定义 ==============',
            '',
        ]
        
        # 生成实体类型
        for entity in ontology.get("entity_types", []):
            name = entity["name"]
            desc = entity.get("description", f"A {name} entity.")
            
            code_lines.append(f'class {name}(EntityModel):')
            code_lines.append(f'    """{desc}"""')
            
            attrs = entity.get("attributes", [])
            if attrs:
                for attr in attrs:
                    attr_name = attr["name"]
                    attr_desc = attr.get("description", attr_name)
                    code_lines.append(f'    {attr_name}: EntityText = Field(')
                    code_lines.append(f'        description="{attr_desc}",')
                    code_lines.append(f'        default=None')
                    code_lines.append(f'    )')
            else:
                code_lines.append('    pass')
            
            code_lines.append('')
            code_lines.append('')
        
        code_lines.append('# ============== 关系类型定义 ==============')
        code_lines.append('')
        
        # 生成关系类型
        for edge in ontology.get("edge_types", []):
            name = edge["name"]
            # 转换为PascalCase类名
            class_name = ''.join(word.capitalize() for word in name.split('_'))
            desc = edge.get("description", f"A {name} relationship.")
            
            code_lines.append(f'class {class_name}(EdgeModel):')
            code_lines.append(f'    """{desc}"""')
            
            attrs = edge.get("attributes", [])
            if attrs:
                for attr in attrs:
                    attr_name = attr["name"]
                    attr_desc = attr.get("description", attr_name)
                    code_lines.append(f'    {attr_name}: EntityText = Field(')
                    code_lines.append(f'        description="{attr_desc}",')
                    code_lines.append(f'        default=None')
                    code_lines.append(f'    )')
            else:
                code_lines.append('    pass')
            
            code_lines.append('')
            code_lines.append('')
        
        # 生成类型字典
        code_lines.append('# ============== 类型配置 ==============')
        code_lines.append('')
        code_lines.append('ENTITY_TYPES = {')
        for entity in ontology.get("entity_types", []):
            name = entity["name"]
            code_lines.append(f'    "{name}": {name},')
        code_lines.append('}')
        code_lines.append('')
        code_lines.append('EDGE_TYPES = {')
        for edge in ontology.get("edge_types", []):
            name = edge["name"]
            class_name = ''.join(word.capitalize() for word in name.split('_'))
            code_lines.append(f'    "{name}": {class_name},')
        code_lines.append('}')
        code_lines.append('')
        
        # 生成边的source_targets映射
        code_lines.append('EDGE_SOURCE_TARGETS = {')
        for edge in ontology.get("edge_types", []):
            name = edge["name"]
            source_targets = edge.get("source_targets", [])
            if source_targets:
                st_list = ', '.join([
                    f'{{"source": "{st.get("source", "Entity")}", "target": "{st.get("target", "Entity")}"}}'
                    for st in source_targets
                ])
                code_lines.append(f'    "{name}": [{st_list}],')
        code_lines.append('}')
        
        return '\n'.join(code_lines)

