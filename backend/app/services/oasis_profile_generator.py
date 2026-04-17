"""
OASIS Agent Profile生成器
将Zep图谱中的实体转换为OASIS模拟平台所需的Agent Profile格式

优化改进：
1. 调用Zep检索功能二次丰富节点信息
2. 优化提示词生成非常详细的人设
3. 区分个人实体和抽象群体实体
"""

import json
import random
import time
from typing import Dict, Any, List, Optional
from dataclasses import dataclass, field
from datetime import datetime

from openai import OpenAI
from zep_cloud.client import Zep

from ..config import Config
from ..utils.logger import get_logger
from ..utils.locale import get_language_instruction, get_locale, set_locale, t
from .zep_entity_reader import EntityNode, ZepEntityReader

logger = get_logger('mirofish.oasis_profile')


@dataclass
class OasisAgentProfile:
    """OASIS Agent Profile数据结构"""
    # 通用字段
    user_id: int
    user_name: str
    name: str
    bio: str
    persona: str
    
    # 可选字段 - Reddit风格
    karma: int = 1000
    
    # 可选字段 - Twitter风格
    friend_count: int = 100
    follower_count: int = 150
    statuses_count: int = 500
    
    # 额外人设信息
    age: Optional[int] = None
    gender: Optional[str] = None
    mbti: Optional[str] = None
    country: Optional[str] = None
    profession: Optional[str] = None
    interested_topics: List[str] = field(default_factory=list)
    
    # 来源实体信息
    source_entity_uuid: Optional[str] = None
    source_entity_type: Optional[str] = None
    
    created_at: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d"))
    
    def to_reddit_format(self) -> Dict[str, Any]:
        """转换为Reddit平台格式"""
        profile = {
            "user_id": self.user_id,
            "username": self.user_name,  # OASIS 库要求字段名为 username（无下划线）
            "name": self.name,
            "bio": self.bio,
            "persona": self.persona,
            "karma": self.karma,
            "created_at": self.created_at,
        }
        
        # 添加额外人设信息（如果有）
        if self.age:
            profile["age"] = self.age
        if self.gender:
            profile["gender"] = self.gender
        if self.mbti:
            profile["mbti"] = self.mbti
        if self.country:
            profile["country"] = self.country
        if self.profession:
            profile["profession"] = self.profession
        if self.interested_topics:
            profile["interested_topics"] = self.interested_topics
        
        return profile
    
    def to_twitter_format(self) -> Dict[str, Any]:
        """转换为Twitter平台格式"""
        profile = {
            "user_id": self.user_id,
            "username": self.user_name,  # OASIS 库要求字段名为 username（无下划线）
            "name": self.name,
            "bio": self.bio,
            "persona": self.persona,
            "friend_count": self.friend_count,
            "follower_count": self.follower_count,
            "statuses_count": self.statuses_count,
            "created_at": self.created_at,
        }
        
        # 添加额外人设信息
        if self.age:
            profile["age"] = self.age
        if self.gender:
            profile["gender"] = self.gender
        if self.mbti:
            profile["mbti"] = self.mbti
        if self.country:
            profile["country"] = self.country
        if self.profession:
            profile["profession"] = self.profession
        if self.interested_topics:
            profile["interested_topics"] = self.interested_topics
        
        return profile
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为完整字典格式"""
        return {
            "user_id": self.user_id,
            "user_name": self.user_name,
            "name": self.name,
            "bio": self.bio,
            "persona": self.persona,
            "karma": self.karma,
            "friend_count": self.friend_count,
            "follower_count": self.follower_count,
            "statuses_count": self.statuses_count,
            "age": self.age,
            "gender": self.gender,
            "mbti": self.mbti,
            "country": self.country,
            "profession": self.profession,
            "interested_topics": self.interested_topics,
            "source_entity_uuid": self.source_entity_uuid,
            "source_entity_type": self.source_entity_type,
            "created_at": self.created_at,
        }


class OasisProfileGenerator:
    """
    OASIS Profile生成器
    
    将Zep图谱中的实体转换为OASIS模拟所需的Agent Profile
    
    优化特性：
    1. 调用Zep图谱检索功能获取更丰富的上下文
    2. 生成非常详细的人设（包括基本信息、职业经历、性格特征、社交媒体行为等）
    3. 区分个人实体和抽象群体实体
    """
    
    # MBTI类型列表
    MBTI_TYPES = [
        "INTJ", "INTP", "ENTJ", "ENTP",
        "INFJ", "INFP", "ENFJ", "ENFP",
        "ISTJ", "ISFJ", "ESTJ", "ESFJ",
        "ISTP", "ISFP", "ESTP", "ESFP"
    ]

    # Key countries in global commodity markets (weighted by commodity significance)
    COUNTRIES = [
        "US", "China", "Saudi Arabia", "Russia", "Brazil",
        "India", "Australia", "UK", "UAE", "Japan",
        "Germany", "Canada", "Nigeria", "Indonesia", "Chile",
        "Argentina", "South Korea", "Norway", "South Africa", "Singapore"
    ]

    # TIER 1: Named individuals — high-impact people whose single statement can move markets
    # These get the richest, most detailed persona generation
    INDIVIDUAL_ENTITY_TYPES = [
        "person", "official", "executive", "analyst", "journalist",
        "trader", "expert", "publicfigure", "minister", "governor",
        "head_of_state", "ceo", "activist", "economist"
    ]

    # TIER 2 & 3: Institutional / group entities — act as organizational voices
    GROUP_ENTITY_TYPES = [
        "producer", "consumer", "exporter", "importer",
        "trader", "exchange", "mediaoutlet", "analyst",
        "governmentagency", "regulator", "organization",
        "company", "ngo", "institution", "intergovernmental",
        "tradinghouse", "hedgefund", "bank", "researchfirm"
    ]

    # Influence tiers for commodity market agents — determines follower counts,
    # posting frequency, and how much weight their posts carry in simulation
    INFLUENCE_TIERS = {
        # Tier 1: Market movers — individual statements can shift prices 1%+
        "tier1_keywords": [
            "president", "premier", "prime minister", "fed chair", "chairman",
            "secretary general", "energy minister", "finance minister",
            "treasury secretary", "ceo", "chief executive",
            "opec", "federal reserve", "ecb", "pboc", "boj",
        ],
        # Tier 2: Institutional voices — consistent influence on market narrative
        "tier2_keywords": [
            "agency", "commission", "exchange", "cme", "ice", "lme",
            "reuters", "bloomberg", "platts", "argus", "iea", "fao",
            "goldman", "jpmorgan", "morgan stanley", "macquarie",
            "aramco", "exxon", "bhp", "rio tinto", "glencore",
            "vitol", "trafigura", "cargill", "adm",
        ],
        # Tier 3: Market participants — important collectively
        "tier3_keywords": [
            "trader", "analyst", "broker", "consultant", "researcher",
            "association", "council", "federation", "institute",
        ],
    }
    
    def __init__(
        self, 
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model_name: Optional[str] = None,
        zep_api_key: Optional[str] = None,
        graph_id: Optional[str] = None
    ):
        self.api_key = api_key or Config.LLM_API_KEY
        self.base_url = base_url or Config.LLM_BASE_URL
        self.model_name = model_name or Config.LLM_MODEL_NAME
        
        if not self.api_key:
            raise ValueError("LLM_API_KEY 未配置")
        
        self.client = OpenAI(
            api_key=self.api_key,
            base_url=self.base_url
        )
        
        # Zep客户端用于检索丰富上下文
        self.zep_api_key = zep_api_key or Config.ZEP_API_KEY
        self.zep_client = None
        self.graph_id = graph_id
        
        if self.zep_api_key:
            try:
                self.zep_client = Zep(api_key=self.zep_api_key)
            except Exception as e:
                logger.warning(f"Zep客户端初始化失败: {e}")
    
    def generate_profile_from_entity(
        self, 
        entity: EntityNode, 
        user_id: int,
        use_llm: bool = True
    ) -> OasisAgentProfile:
        """
        从Zep实体生成OASIS Agent Profile
        
        Args:
            entity: Zep实体节点
            user_id: 用户ID（用于OASIS）
            use_llm: 是否使用LLM生成详细人设
            
        Returns:
            OasisAgentProfile
        """
        entity_type = entity.get_entity_type() or "Entity"
        
        # 基础信息
        name = entity.name
        user_name = self._generate_username(name)
        
        # 构建上下文信息
        context = self._build_entity_context(entity)
        
        if use_llm:
            # 使用LLM生成详细人设
            profile_data = self._generate_profile_with_llm(
                entity_name=name,
                entity_type=entity_type,
                entity_summary=entity.summary,
                entity_attributes=entity.attributes,
                context=context
            )
        else:
            # 使用规则生成基础人设
            profile_data = self._generate_profile_rule_based(
                entity_name=name,
                entity_type=entity_type,
                entity_summary=entity.summary,
                entity_attributes=entity.attributes
            )
        
        return OasisAgentProfile(
            user_id=user_id,
            user_name=user_name,
            name=name,
            bio=profile_data.get("bio", f"{entity_type}: {name}"),
            persona=profile_data.get("persona", entity.summary or f"A {entity_type} named {name}."),
            karma=profile_data.get("karma", random.randint(500, 5000)),
            friend_count=profile_data.get("friend_count", random.randint(50, 500)),
            follower_count=profile_data.get("follower_count", random.randint(100, 1000)),
            statuses_count=profile_data.get("statuses_count", random.randint(100, 2000)),
            age=profile_data.get("age"),
            gender=profile_data.get("gender"),
            mbti=profile_data.get("mbti"),
            country=profile_data.get("country"),
            profession=profile_data.get("profession"),
            interested_topics=profile_data.get("interested_topics", []),
            source_entity_uuid=entity.uuid,
            source_entity_type=entity_type,
        )
    
    def _generate_username(self, name: str) -> str:
        """生成用户名"""
        # 移除特殊字符，转换为小写
        username = name.lower().replace(" ", "_")
        username = ''.join(c for c in username if c.isalnum() or c == '_')
        
        # 添加随机后缀避免重复
        suffix = random.randint(100, 999)
        return f"{username}_{suffix}"
    
    def _search_zep_for_entity(self, entity: EntityNode) -> Dict[str, Any]:
        """
        使用Zep图谱混合搜索功能获取实体相关的丰富信息
        
        Zep没有内置混合搜索接口，需要分别搜索edges和nodes然后合并结果。
        使用并行请求同时搜索，提高效率。
        
        Args:
            entity: 实体节点对象
            
        Returns:
            包含facts, node_summaries, context的字典
        """
        import concurrent.futures
        
        if not self.zep_client:
            return {"facts": [], "node_summaries": [], "context": ""}
        
        entity_name = entity.name
        
        results = {
            "facts": [],
            "node_summaries": [],
            "context": ""
        }
        
        # 必须有graph_id才能进行搜索
        if not self.graph_id:
            logger.debug(f"跳过Zep检索：未设置graph_id")
            return results
        
        comprehensive_query = t('progress.zepSearchQuery', name=entity_name)
        
        def search_edges():
            """搜索边（事实/关系）- 带重试机制"""
            max_retries = 3
            last_exception = None
            delay = 2.0
            
            for attempt in range(max_retries):
                try:
                    return self.zep_client.graph.search(
                        query=comprehensive_query,
                        graph_id=self.graph_id,
                        limit=30,
                        scope="edges",
                        reranker="rrf"
                    )
                except Exception as e:
                    last_exception = e
                    if attempt < max_retries - 1:
                        logger.debug(f"Zep边搜索第 {attempt + 1} 次失败: {str(e)[:80]}, 重试中...")
                        time.sleep(delay)
                        delay *= 2
                    else:
                        logger.debug(f"Zep边搜索在 {max_retries} 次尝试后仍失败: {e}")
            return None
        
        def search_nodes():
            """搜索节点（实体摘要）- 带重试机制"""
            max_retries = 3
            last_exception = None
            delay = 2.0
            
            for attempt in range(max_retries):
                try:
                    return self.zep_client.graph.search(
                        query=comprehensive_query,
                        graph_id=self.graph_id,
                        limit=20,
                        scope="nodes",
                        reranker="rrf"
                    )
                except Exception as e:
                    last_exception = e
                    if attempt < max_retries - 1:
                        logger.debug(f"Zep节点搜索第 {attempt + 1} 次失败: {str(e)[:80]}, 重试中...")
                        time.sleep(delay)
                        delay *= 2
                    else:
                        logger.debug(f"Zep节点搜索在 {max_retries} 次尝试后仍失败: {e}")
            return None
        
        try:
            # 并行执行edges和nodes搜索
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
                edge_future = executor.submit(search_edges)
                node_future = executor.submit(search_nodes)
                
                # 获取结果
                edge_result = edge_future.result(timeout=30)
                node_result = node_future.result(timeout=30)
            
            # 处理边搜索结果
            all_facts = set()
            if edge_result and hasattr(edge_result, 'edges') and edge_result.edges:
                for edge in edge_result.edges:
                    if hasattr(edge, 'fact') and edge.fact:
                        all_facts.add(edge.fact)
            results["facts"] = list(all_facts)
            
            # 处理节点搜索结果
            all_summaries = set()
            if node_result and hasattr(node_result, 'nodes') and node_result.nodes:
                for node in node_result.nodes:
                    if hasattr(node, 'summary') and node.summary:
                        all_summaries.add(node.summary)
                    if hasattr(node, 'name') and node.name and node.name != entity_name:
                        all_summaries.add(f"相关实体: {node.name}")
            results["node_summaries"] = list(all_summaries)
            
            # 构建综合上下文
            context_parts = []
            if results["facts"]:
                context_parts.append("事实信息:\n" + "\n".join(f"- {f}" for f in results["facts"][:20]))
            if results["node_summaries"]:
                context_parts.append("相关实体:\n" + "\n".join(f"- {s}" for s in results["node_summaries"][:10]))
            results["context"] = "\n\n".join(context_parts)
            
            logger.info(f"Zep混合检索完成: {entity_name}, 获取 {len(results['facts'])} 条事实, {len(results['node_summaries'])} 个相关节点")
            
        except concurrent.futures.TimeoutError:
            logger.warning(f"Zep检索超时 ({entity_name})")
        except Exception as e:
            logger.warning(f"Zep检索失败 ({entity_name}): {e}")
        
        return results
    
    def _build_entity_context(self, entity: EntityNode) -> str:
        """
        构建实体的完整上下文信息
        
        包括：
        1. 实体本身的边信息（事实）
        2. 关联节点的详细信息
        3. Zep混合检索到的丰富信息
        """
        context_parts = []
        
        # 1. 添加实体属性信息
        if entity.attributes:
            attrs = []
            for key, value in entity.attributes.items():
                if value and str(value).strip():
                    attrs.append(f"- {key}: {value}")
            if attrs:
                context_parts.append("### 实体属性\n" + "\n".join(attrs))
        
        # 2. 添加相关边信息（事实/关系）
        existing_facts = set()
        if entity.related_edges:
            relationships = []
            for edge in entity.related_edges:  # 不限制数量
                fact = edge.get("fact", "")
                edge_name = edge.get("edge_name", "")
                direction = edge.get("direction", "")
                
                if fact:
                    relationships.append(f"- {fact}")
                    existing_facts.add(fact)
                elif edge_name:
                    if direction == "outgoing":
                        relationships.append(f"- {entity.name} --[{edge_name}]--> (相关实体)")
                    else:
                        relationships.append(f"- (相关实体) --[{edge_name}]--> {entity.name}")
            
            if relationships:
                context_parts.append("### 相关事实和关系\n" + "\n".join(relationships))
        
        # 3. 添加关联节点的详细信息
        if entity.related_nodes:
            related_info = []
            for node in entity.related_nodes:  # 不限制数量
                node_name = node.get("name", "")
                node_labels = node.get("labels", [])
                node_summary = node.get("summary", "")
                
                # 过滤掉默认标签
                custom_labels = [l for l in node_labels if l not in ["Entity", "Node"]]
                label_str = f" ({', '.join(custom_labels)})" if custom_labels else ""
                
                if node_summary:
                    related_info.append(f"- **{node_name}**{label_str}: {node_summary}")
                else:
                    related_info.append(f"- **{node_name}**{label_str}")
            
            if related_info:
                context_parts.append("### 关联实体信息\n" + "\n".join(related_info))
        
        # 4. 使用Zep混合检索获取更丰富的信息
        zep_results = self._search_zep_for_entity(entity)
        
        if zep_results.get("facts"):
            # 去重：排除已存在的事实
            new_facts = [f for f in zep_results["facts"] if f not in existing_facts]
            if new_facts:
                context_parts.append("### Zep检索到的事实信息\n" + "\n".join(f"- {f}" for f in new_facts[:15]))
        
        if zep_results.get("node_summaries"):
            context_parts.append("### Zep检索到的相关节点\n" + "\n".join(f"- {s}" for s in zep_results["node_summaries"][:10]))
        
        return "\n\n".join(context_parts)
    
    def _is_individual_entity(self, entity_type: str) -> bool:
        """判断是否是个人类型实体"""
        return entity_type.lower() in self.INDIVIDUAL_ENTITY_TYPES
    
    def _is_group_entity(self, entity_type: str) -> bool:
        """判断是否是群体/机构类型实体"""
        return entity_type.lower() in self.GROUP_ENTITY_TYPES
    
    def _generate_profile_with_llm(
        self,
        entity_name: str,
        entity_type: str,
        entity_summary: str,
        entity_attributes: Dict[str, Any],
        context: str
    ) -> Dict[str, Any]:
        """
        使用LLM生成非常详细的人设
        
        根据实体类型区分：
        - 个人实体：生成具体的人物设定
        - 群体/机构实体：生成代表性账号设定
        """
        
        is_individual = self._is_individual_entity(entity_type)
        
        if is_individual:
            prompt = self._build_individual_persona_prompt(
                entity_name, entity_type, entity_summary, entity_attributes, context
            )
        else:
            prompt = self._build_group_persona_prompt(
                entity_name, entity_type, entity_summary, entity_attributes, context
            )

        # 尝试多次生成，直到成功或达到最大重试次数
        max_attempts = 3
        last_error = None
        
        for attempt in range(max_attempts):
            try:
                response = self.client.chat.completions.create(
                    model=self.model_name,
                    messages=[
                        {"role": "system", "content": self._get_system_prompt(is_individual)},
                        {"role": "user", "content": prompt}
                    ],
                    response_format={"type": "json_object"},
                    temperature=0.7 - (attempt * 0.1)  # 每次重试降低温度
                    # 不设置max_tokens，让LLM自由发挥
                )
                
                content = response.choices[0].message.content
                
                # 检查是否被截断（finish_reason不是'stop'）
                finish_reason = response.choices[0].finish_reason
                if finish_reason == 'length':
                    logger.warning(f"LLM输出被截断 (attempt {attempt+1}), 尝试修复...")
                    content = self._fix_truncated_json(content)
                
                # 尝试解析JSON
                try:
                    result = json.loads(content)
                    
                    # 验证必需字段
                    if "bio" not in result or not result["bio"]:
                        result["bio"] = entity_summary[:200] if entity_summary else f"{entity_type}: {entity_name}"
                    if "persona" not in result or not result["persona"]:
                        result["persona"] = entity_summary or f"{entity_name}是一个{entity_type}。"
                    
                    return result
                    
                except json.JSONDecodeError as je:
                    logger.warning(f"JSON解析失败 (attempt {attempt+1}): {str(je)[:80]}")
                    
                    # 尝试修复JSON
                    result = self._try_fix_json(content, entity_name, entity_type, entity_summary)
                    if result.get("_fixed"):
                        del result["_fixed"]
                        return result
                    
                    last_error = je
                    
            except Exception as e:
                logger.warning(f"LLM调用失败 (attempt {attempt+1}): {str(e)[:80]}")
                last_error = e
                import time
                time.sleep(1 * (attempt + 1))  # 指数退避
        
        logger.warning(f"LLM生成人设失败（{max_attempts}次尝试）: {last_error}, 使用规则生成")
        return self._generate_profile_rule_based(
            entity_name, entity_type, entity_summary, entity_attributes
        )
    
    def _fix_truncated_json(self, content: str) -> str:
        """修复被截断的JSON（输出被max_tokens限制截断）"""
        import re
        
        # 如果JSON被截断，尝试闭合它
        content = content.strip()
        
        # 计算未闭合的括号
        open_braces = content.count('{') - content.count('}')
        open_brackets = content.count('[') - content.count(']')
        
        # 检查是否有未闭合的字符串
        # 简单检查：如果最后一个引号后没有逗号或闭合括号，可能是字符串被截断
        if content and content[-1] not in '",}]':
            # 尝试闭合字符串
            content += '"'
        
        # 闭合括号
        content += ']' * open_brackets
        content += '}' * open_braces
        
        return content
    
    def _try_fix_json(self, content: str, entity_name: str, entity_type: str, entity_summary: str = "") -> Dict[str, Any]:
        """尝试修复损坏的JSON"""
        import re
        
        # 1. 首先尝试修复被截断的情况
        content = self._fix_truncated_json(content)
        
        # 2. 尝试提取JSON部分
        json_match = re.search(r'\{[\s\S]*\}', content)
        if json_match:
            json_str = json_match.group()
            
            # 3. 处理字符串中的换行符问题
            # 找到所有字符串值并替换其中的换行符
            def fix_string_newlines(match):
                s = match.group(0)
                # 替换字符串内的实际换行符为空格
                s = s.replace('\n', ' ').replace('\r', ' ')
                # 替换多余空格
                s = re.sub(r'\s+', ' ', s)
                return s
            
            # 匹配JSON字符串值
            json_str = re.sub(r'"[^"\\]*(?:\\.[^"\\]*)*"', fix_string_newlines, json_str)
            
            # 4. 尝试解析
            try:
                result = json.loads(json_str)
                result["_fixed"] = True
                return result
            except json.JSONDecodeError as e:
                # 5. 如果还是失败，尝试更激进的修复
                try:
                    # 移除所有控制字符
                    json_str = re.sub(r'[\x00-\x1f\x7f-\x9f]', ' ', json_str)
                    # 替换所有连续空白
                    json_str = re.sub(r'\s+', ' ', json_str)
                    result = json.loads(json_str)
                    result["_fixed"] = True
                    return result
                except:
                    pass
        
        # 6. 尝试从内容中提取部分信息
        bio_match = re.search(r'"bio"\s*:\s*"([^"]*)"', content)
        persona_match = re.search(r'"persona"\s*:\s*"([^"]*)', content)  # 可能被截断
        
        bio = bio_match.group(1) if bio_match else (entity_summary[:200] if entity_summary else f"{entity_type}: {entity_name}")
        persona = persona_match.group(1) if persona_match else (entity_summary or f"{entity_name}是一个{entity_type}。")
        
        # 如果提取到了有意义的内容，标记为已修复
        if bio_match or persona_match:
            logger.info(f"从损坏的JSON中提取了部分信息")
            return {
                "bio": bio,
                "persona": persona,
                "_fixed": True
            }
        
        # 7. 完全失败，返回基础结构
        logger.warning(f"JSON修复失败，返回基础结构")
        return {
            "bio": entity_summary[:200] if entity_summary else f"{entity_type}: {entity_name}",
            "persona": entity_summary or f"{entity_name}是一个{entity_type}。"
        }
    
    def _get_influence_tier(self, entity_name: str, entity_type: str) -> int:
        """Determine influence tier (1=highest, 3=lowest) for a commodity market entity."""
        combined = f"{entity_name} {entity_type}".lower()
        for kw in self.INFLUENCE_TIERS["tier1_keywords"]:
            if kw in combined:
                return 1
        for kw in self.INFLUENCE_TIERS["tier2_keywords"]:
            if kw in combined:
                return 2
        return 3

    def _get_system_prompt(self, is_individual: bool) -> str:
        """获取系统提示词"""
        base_prompt = (
            "You are an expert at creating realistic social media personas for commodity market "
            "participants. Generate detailed, authentic profiles for use in market sentiment simulation. "
            "Maximize fidelity to real-world behavior and known facts. "
            "You MUST return valid JSON. All string values must not contain unescaped newlines."
        )
        return f"{base_prompt}\n\n{get_language_instruction()}"
    
    def _build_individual_persona_prompt(
        self,
        entity_name: str,
        entity_type: str,
        entity_summary: str,
        entity_attributes: Dict[str, Any],
        context: str
    ) -> str:
        """构建个人实体的详细人设提示词"""
        
        attrs_str = json.dumps(entity_attributes, ensure_ascii=False) if entity_attributes else "无"
        context_str = context[:3000] if context else "无额外上下文"
        
        influence_tier = self._get_influence_tier(entity_name, entity_type)
        tier_guidance = ""
        if influence_tier == 1:
            tier_guidance = (
                "INFLUENCE TIER 1 (MARKET MOVER): This is an extremely high-impact individual. "
                "A single statement from this person can move commodity prices by 1%+. "
                "Generate an extremely detailed, faithful-to-reality persona. Include their known "
                "policy positions, communication style, and historical market-moving statements. "
                "Their follower_count should be 500000+, friend_count 1000+, statuses_count 5000+."
            )
        elif influence_tier == 2:
            tier_guidance = (
                "INFLUENCE TIER 2 (INSTITUTIONAL VOICE): This person represents a major institution. "
                "Their views carry significant weight in commodity markets. Generate a detailed persona "
                "reflecting their institutional role and communication patterns. "
                "Their follower_count should be 50000-500000, friend_count 500-2000."
            )
        else:
            tier_guidance = (
                "INFLUENCE TIER 3 (MARKET PARTICIPANT): This person participates in commodity markets "
                "but has moderate individual impact. Generate a realistic persona reflecting their role. "
                "Their follower_count should be 1000-50000, friend_count 100-500."
            )

        return f"""Generate a detailed social media persona for a commodity market participant, maximizing fidelity to real-world facts.

Entity Name: {entity_name}
Entity Type: {entity_type}
Entity Summary: {entity_summary}
Entity Attributes: {attrs_str}

{tier_guidance}

Context Information:
{context_str}

Generate JSON with these fields:

1. bio: Social media bio, ~200 characters. For real public figures, reflect their actual known role and style.
2. persona: Detailed persona description (2000 words, plain text), must include:
   - Basic info (age, profession, education, location/country)
   - Background (career history, role in commodity markets, key relationships)
   - Market perspective (bullish/bearish tendencies, preferred commodities, trading philosophy)
   - Personality traits (MBTI type, core personality, how they express views under market stress)
   - Social media behavior (posting frequency, content type, interaction style, language patterns)
   - Stance on key issues (trade policy, OPEC decisions, climate/ESG, market regulation)
   - Unique characteristics (catchphrases, known for specific predictions, contrarian/consensus)
   - Personal memory (their relationship to current events, known past actions and reactions)
3. age: Age as integer
4. gender: Must be English: "male" or "female"
5. mbti: MBTI type (e.g., ENTJ, ISTJ)
6. country: Country of primary residence/operation
7. profession: Professional title/role
8. interested_topics: Array of topics (e.g., ["crude oil", "OPEC policy", "energy transition", "geopolitics"])
9. follower_count: Integer reflecting influence tier
10. friend_count: Integer reflecting network size
11. statuses_count: Integer reflecting posting history

IMPORTANT:
- All field values must be strings or numbers, no newlines in values
- persona must be one continuous text description
- {get_language_instruction()} (gender field must be English male/female)
- Content must be consistent with entity information and known real-world facts
- age must be a valid integer, gender must be "male" or "female"
- For REAL public figures (heads of state, known CEOs, etc.), use their ACTUAL known information
"""

    def _build_group_persona_prompt(
        self,
        entity_name: str,
        entity_type: str,
        entity_summary: str,
        entity_attributes: Dict[str, Any],
        context: str
    ) -> str:
        """构建群体/机构实体的详细人设提示词"""
        
        attrs_str = json.dumps(entity_attributes, ensure_ascii=False) if entity_attributes else "无"
        context_str = context[:3000] if context else "无额外上下文"
        
        influence_tier = self._get_influence_tier(entity_name, entity_type)
        tier_guidance = ""
        if influence_tier <= 2:
            tier_guidance = (
                "HIGH-IMPACT INSTITUTION: This organization's official statements move commodity markets. "
                "Their follower_count should be 100000+, statuses_count 10000+. "
                "Generate a persona that reflects their known institutional voice and historical positions."
            )
        else:
            tier_guidance = (
                "MARKET PARTICIPANT INSTITUTION: This organization participates in commodity markets. "
                "Their follower_count should be 5000-100000."
            )

        return f"""Generate a detailed social media account profile for a commodity market institution/organization, maximizing fidelity to real-world facts.

Entity Name: {entity_name}
Entity Type: {entity_type}
Entity Summary: {entity_summary}
Entity Attributes: {attrs_str}

{tier_guidance}

Context Information:
{context_str}

Generate JSON with these fields:

1. bio: Official account bio, ~200 characters, professional and authoritative
2. persona: Detailed account description (2000 words, plain text), must include:
   - Institution basics (official name, type, founding context, primary function in commodity markets)
   - Account positioning (account type, target audience, core communication function)
   - Communication style (language patterns, common phrases, topics they avoid)
   - Content characteristics (content types, posting frequency, active hours aligned to their timezone)
   - Market stance (official position on key commodity issues, how they handle controversy/market volatility)
   - Commodity focus (which commodities they primarily deal with, supply chain position)
   - Geographic scope (where they operate, which markets they influence)
   - Institutional memory (their relationship to current events, known past actions and public statements)
3. age: Fixed at 30 (virtual age for institutional accounts)
4. gender: Fixed as "other" (institutional accounts use "other")
5. mbti: MBTI type describing account style (e.g., ISTJ for conservative/methodical, ENTJ for assertive)
6. country: Country of headquarters/primary operations
7. profession: Institutional function description
8. interested_topics: Array of focus areas (e.g., ["crude oil markets", "energy policy", "supply chain logistics"])
9. follower_count: Integer reflecting institutional influence
10. friend_count: Integer reflecting network
11. statuses_count: Integer reflecting posting history

IMPORTANT:
- All field values must be strings or numbers, no null values
- persona must be one continuous text, no newlines
- {get_language_instruction()} (gender field must be English "other")
- age must be integer 30, gender must be string "other"
- Institutional accounts must communicate in character with their real-world identity
- For REAL organizations (OPEC, CME, Reuters, etc.), use their ACTUAL known positions and communication style"""
    
    def _generate_profile_rule_based(
        self,
        entity_name: str,
        entity_type: str,
        entity_summary: str,
        entity_attributes: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Rule-based fallback profile generation for commodity market entities."""

        entity_type_lower = entity_type.lower()
        influence_tier = self._get_influence_tier(entity_name, entity_type)

        # Tier 1: High-impact individuals (heads of state, OPEC officials, top CEOs)
        if influence_tier == 1:
            return {
                "bio": entity_summary[:200] if entity_summary else f"{entity_name} — senior figure in global commodity markets.",
                "persona": entity_summary or f"{entity_name} is a high-impact {entity_type.lower()} whose public statements can move commodity prices significantly. They communicate with authority and their posts are closely watched by traders worldwide.",
                "age": random.randint(50, 70),
                "gender": random.choice(["male", "female"]),
                "mbti": random.choice(["ENTJ", "INTJ", "ESTJ"]),
                "country": random.choice(self.COUNTRIES[:10]),
                "profession": entity_attributes.get("title", entity_attributes.get("role", "Senior Official")),
                "interested_topics": ["commodity markets", "energy policy", "trade policy", "geopolitics", "economic outlook"],
                "follower_count": random.randint(500000, 5000000),
                "friend_count": random.randint(1000, 5000),
                "statuses_count": random.randint(5000, 20000),
            }

        # Commodity producers (oil companies, miners, agricultural giants)
        if entity_type_lower in ["producer", "exporter"]:
            return {
                "bio": f"Official account of {entity_name}. Commodity production and market updates.",
                "persona": f"{entity_name} is a major commodity {entity_type.lower()} that posts about production updates, supply conditions, and market outlook. Their announcements on output levels and capacity directly affect commodity pricing.",
                "age": 30,
                "gender": "other",
                "mbti": "ISTJ",
                "country": random.choice(["Saudi Arabia", "US", "Russia", "Australia", "Brazil", "Chile", "Nigeria"]),
                "profession": f"Commodity {entity_type}",
                "interested_topics": ["production output", "supply chain", "commodity prices", "energy markets", "trade logistics"],
                "follower_count": random.randint(50000, 500000),
                "friend_count": random.randint(500, 2000),
                "statuses_count": random.randint(5000, 15000),
            }

        # Commodity consumers/importers
        if entity_type_lower in ["consumer", "importer"]:
            return {
                "bio": f"{entity_name} — major commodity buyer and market participant.",
                "persona": f"{entity_name} is a significant commodity {entity_type.lower()} focused on securing supply at competitive prices. They post about demand conditions, inventory levels, and procurement strategy.",
                "age": 30,
                "gender": "other",
                "mbti": "ISTJ",
                "country": random.choice(["China", "India", "Japan", "South Korea", "Germany", "US"]),
                "profession": f"Commodity {entity_type}",
                "interested_topics": ["demand forecasts", "import volumes", "commodity prices", "supply security", "inventory management"],
                "follower_count": random.randint(10000, 200000),
                "friend_count": random.randint(200, 1000),
                "statuses_count": random.randint(2000, 10000),
            }

        # Traders, trading houses, hedge funds
        if entity_type_lower in ["trader", "tradinghouse", "hedgefund"]:
            return {
                "bio": f"{entity_name} — commodity trading and market intelligence.",
                "persona": f"{entity_name} is a commodity trading entity that actively posts market commentary, trade flow analysis, and price views. They react quickly to breaking news and are part of the fast-money layer of commodity markets.",
                "age": random.randint(35, 55),
                "gender": random.choice(["male", "female"]),
                "mbti": random.choice(["ENTJ", "ENTP", "ESTP", "INTJ"]),
                "country": random.choice(["Singapore", "UK", "Switzerland", "US"]),
                "profession": "Commodity Trader",
                "interested_topics": ["oil markets", "metals trading", "agricultural commodities", "macro outlook", "trade flows"],
                "follower_count": random.randint(5000, 100000),
                "friend_count": random.randint(500, 3000),
                "statuses_count": random.randint(3000, 15000),
            }

        # Exchanges
        if entity_type_lower == "exchange":
            return {
                "bio": f"{entity_name} — commodity exchange. Market data and announcements.",
                "persona": f"{entity_name} is a major commodity exchange that posts about trading volumes, new contract listings, market rules, and settlement prices. Their tone is neutral and data-driven.",
                "age": 30,
                "gender": "other",
                "mbti": "ISTJ",
                "country": random.choice(["US", "UK", "China", "Singapore", "India"]),
                "profession": "Commodity Exchange",
                "interested_topics": ["market data", "trading volumes", "contract specifications", "market regulation", "price discovery"],
                "follower_count": random.randint(100000, 500000),
                "friend_count": random.randint(500, 2000),
                "statuses_count": random.randint(10000, 50000),
            }

        # Analysts and research firms
        if entity_type_lower in ["analyst", "researchfirm"]:
            return {
                "bio": f"{entity_name} — commodity market research and analysis.",
                "persona": f"{entity_name} is a commodity market analyst/research entity that publishes forecasts, supply-demand models, and market commentary. Their research notes can shift market consensus and move prices.",
                "age": random.randint(30, 55),
                "gender": random.choice(["male", "female"]),
                "mbti": random.choice(["INTJ", "INTP", "ENTJ"]),
                "country": random.choice(["US", "UK", "Singapore", "Norway"]),
                "profession": "Commodity Analyst",
                "interested_topics": ["supply-demand balance", "price forecasts", "commodity fundamentals", "macro analysis", "energy transition"],
                "follower_count": random.randint(10000, 200000),
                "friend_count": random.randint(500, 3000),
                "statuses_count": random.randint(5000, 20000),
            }

        # Media outlets and price reporting agencies
        if entity_type_lower in ["mediaoutlet", "pricereporter"]:
            return {
                "bio": f"{entity_name} — commodity market news and price assessments.",
                "persona": f"{entity_name} is a commodity-focused media/data entity that publishes breaking news, price assessments, and market analysis. They maintain editorial neutrality and their price benchmarks are used in physical commodity contracts worldwide.",
                "age": 30,
                "gender": "other",
                "mbti": "ISTJ",
                "country": random.choice(["US", "UK", "Singapore"]),
                "profession": "Commodity Media/Data",
                "interested_topics": ["commodity prices", "market news", "trade flows", "energy markets", "metals markets", "agricultural markets"],
                "follower_count": random.randint(100000, 1000000),
                "friend_count": random.randint(1000, 5000),
                "statuses_count": random.randint(50000, 200000),
            }

        # Government agencies and regulators
        if entity_type_lower in ["governmentagency", "regulator"]:
            return {
                "bio": f"Official account of {entity_name}. Regulatory updates and market oversight.",
                "persona": f"{entity_name} is a government/regulatory entity overseeing commodity markets. They post about regulatory actions, market surveillance, position limits, and enforcement. Their tone is formal and authoritative.",
                "age": 30,
                "gender": "other",
                "mbti": "ISTJ",
                "country": random.choice(["US", "UK", "China", "India", "EU"]),
                "profession": "Market Regulator",
                "interested_topics": ["market regulation", "position limits", "market surveillance", "enforcement actions", "policy"],
                "follower_count": random.randint(50000, 300000),
                "friend_count": random.randint(200, 1000),
                "statuses_count": random.randint(5000, 20000),
            }

        # Intergovernmental bodies (OPEC, IEA, FAO, etc.)
        if entity_type_lower in ["intergovernmental", "organization"] and influence_tier <= 2:
            return {
                "bio": f"{entity_name} — international body focused on commodity market stability and cooperation.",
                "persona": f"{entity_name} is an intergovernmental organization whose reports, forecasts, and policy decisions are major market-moving events. They post about production quotas, demand forecasts, strategic reserves, and multilateral cooperation.",
                "age": 30,
                "gender": "other",
                "mbti": "ISTJ",
                "country": "International",
                "profession": "Intergovernmental Body",
                "interested_topics": ["global commodity markets", "production policy", "demand forecasts", "market stability", "international cooperation"],
                "follower_count": random.randint(200000, 2000000),
                "friend_count": random.randint(500, 2000),
                "statuses_count": random.randint(10000, 50000),
            }

        # Default fallback for any unmatched commodity market entity
        return {
            "bio": entity_summary[:150] if entity_summary else f"{entity_type}: {entity_name}",
            "persona": entity_summary or f"{entity_name} is a {entity_type.lower()} participating in global commodity markets.",
            "age": random.randint(30, 55),
            "gender": random.choice(["male", "female"]),
            "mbti": random.choice(self.MBTI_TYPES),
            "country": random.choice(self.COUNTRIES),
            "profession": entity_type,
            "interested_topics": ["commodity markets", "trade", "economic outlook"],
            "follower_count": random.randint(1000, 50000),
            "friend_count": random.randint(100, 500),
            "statuses_count": random.randint(500, 5000),
        }
    
    def set_graph_id(self, graph_id: str):
        """设置图谱ID用于Zep检索"""
        self.graph_id = graph_id
    
    def generate_profiles_from_entities(
        self,
        entities: List[EntityNode],
        use_llm: bool = True,
        progress_callback: Optional[callable] = None,
        graph_id: Optional[str] = None,
        parallel_count: int = 5,
        realtime_output_path: Optional[str] = None,
        output_platform: str = "reddit"
    ) -> List[OasisAgentProfile]:
        """
        批量从实体生成Agent Profile（支持并行生成）
        
        Args:
            entities: 实体列表
            use_llm: 是否使用LLM生成详细人设
            progress_callback: 进度回调函数 (current, total, message)
            graph_id: 图谱ID，用于Zep检索获取更丰富上下文
            parallel_count: 并行生成数量，默认5
            realtime_output_path: 实时写入的文件路径（如果提供，每生成一个就写入一次）
            output_platform: 输出平台格式 ("reddit" 或 "twitter")
            
        Returns:
            Agent Profile列表
        """
        import concurrent.futures
        from threading import Lock
        
        # 设置graph_id用于Zep检索
        if graph_id:
            self.graph_id = graph_id
        
        total = len(entities)
        profiles = [None] * total  # 预分配列表保持顺序
        completed_count = [0]  # 使用列表以便在闭包中修改
        lock = Lock()
        
        # 实时写入文件的辅助函数
        def save_profiles_realtime():
            """实时保存已生成的 profiles 到文件"""
            if not realtime_output_path:
                return
            
            with lock:
                # 过滤出已生成的 profiles
                existing_profiles = [p for p in profiles if p is not None]
                if not existing_profiles:
                    return
                
                try:
                    if output_platform == "reddit":
                        # Reddit JSON 格式
                        profiles_data = [p.to_reddit_format() for p in existing_profiles]
                        with open(realtime_output_path, 'w', encoding='utf-8') as f:
                            json.dump(profiles_data, f, ensure_ascii=False, indent=2)
                    else:
                        # Twitter CSV 格式
                        import csv
                        profiles_data = [p.to_twitter_format() for p in existing_profiles]
                        if profiles_data:
                            fieldnames = list(profiles_data[0].keys())
                            with open(realtime_output_path, 'w', encoding='utf-8', newline='') as f:
                                writer = csv.DictWriter(f, fieldnames=fieldnames)
                                writer.writeheader()
                                writer.writerows(profiles_data)
                except Exception as e:
                    logger.warning(f"实时保存 profiles 失败: {e}")
        
        # Capture locale before spawning thread pool workers
        current_locale = get_locale()

        def generate_single_profile(idx: int, entity: EntityNode) -> tuple:
            """生成单个profile的工作函数"""
            set_locale(current_locale)
            entity_type = entity.get_entity_type() or "Entity"
            
            try:
                profile = self.generate_profile_from_entity(
                    entity=entity,
                    user_id=idx,
                    use_llm=use_llm
                )
                
                # 实时输出生成的人设到控制台和日志
                self._print_generated_profile(entity.name, entity_type, profile)
                
                return idx, profile, None
                
            except Exception as e:
                logger.error(f"生成实体 {entity.name} 的人设失败: {str(e)}")
                # 创建一个基础profile
                fallback_profile = OasisAgentProfile(
                    user_id=idx,
                    user_name=self._generate_username(entity.name),
                    name=entity.name,
                    bio=f"{entity_type}: {entity.name}",
                    persona=entity.summary or f"A participant in social discussions.",
                    source_entity_uuid=entity.uuid,
                    source_entity_type=entity_type,
                )
                return idx, fallback_profile, str(e)
        
        logger.info(f"开始并行生成 {total} 个Agent人设（并行数: {parallel_count}）...")
        print(f"\n{'='*60}")
        print(f"开始生成Agent人设 - 共 {total} 个实体，并行数: {parallel_count}")
        print(f"{'='*60}\n")
        
        # 使用线程池并行执行
        with concurrent.futures.ThreadPoolExecutor(max_workers=parallel_count) as executor:
            # 提交所有任务
            future_to_entity = {
                executor.submit(generate_single_profile, idx, entity): (idx, entity)
                for idx, entity in enumerate(entities)
            }
            
            # 收集结果
            for future in concurrent.futures.as_completed(future_to_entity):
                idx, entity = future_to_entity[future]
                entity_type = entity.get_entity_type() or "Entity"
                
                try:
                    result_idx, profile, error = future.result()
                    profiles[result_idx] = profile
                    
                    with lock:
                        completed_count[0] += 1
                        current = completed_count[0]
                    
                    # 实时写入文件
                    save_profiles_realtime()
                    
                    if progress_callback:
                        progress_callback(
                            current, 
                            total, 
                            f"已完成 {current}/{total}: {entity.name}（{entity_type}）"
                        )
                    
                    if error:
                        logger.warning(f"[{current}/{total}] {entity.name} 使用备用人设: {error}")
                    else:
                        logger.info(f"[{current}/{total}] 成功生成人设: {entity.name} ({entity_type})")
                        
                except Exception as e:
                    logger.error(f"处理实体 {entity.name} 时发生异常: {str(e)}")
                    with lock:
                        completed_count[0] += 1
                    profiles[idx] = OasisAgentProfile(
                        user_id=idx,
                        user_name=self._generate_username(entity.name),
                        name=entity.name,
                        bio=f"{entity_type}: {entity.name}",
                        persona=entity.summary or "A participant in social discussions.",
                        source_entity_uuid=entity.uuid,
                        source_entity_type=entity_type,
                    )
                    # 实时写入文件（即使是备用人设）
                    save_profiles_realtime()
        
        print(f"\n{'='*60}")
        print(f"人设生成完成！共生成 {len([p for p in profiles if p])} 个Agent")
        print(f"{'='*60}\n")
        
        return profiles
    
    def _print_generated_profile(self, entity_name: str, entity_type: str, profile: OasisAgentProfile):
        """实时输出生成的人设到控制台（完整内容，不截断）"""
        separator = "-" * 70
        
        # 构建完整输出内容（不截断）
        topics_str = ', '.join(profile.interested_topics) if profile.interested_topics else '无'
        
        output_lines = [
            f"\n{separator}",
            t('progress.profileGenerated', name=entity_name, type=entity_type),
            f"{separator}",
            f"用户名: {profile.user_name}",
            f"",
            f"【简介】",
            f"{profile.bio}",
            f"",
            f"【详细人设】",
            f"{profile.persona}",
            f"",
            f"【基本属性】",
            f"年龄: {profile.age} | 性别: {profile.gender} | MBTI: {profile.mbti}",
            f"职业: {profile.profession} | 国家: {profile.country}",
            f"兴趣话题: {topics_str}",
            separator
        ]
        
        output = "\n".join(output_lines)
        
        # 只输出到控制台（避免重复，logger不再输出完整内容）
        print(output)
    
    def save_profiles(
        self,
        profiles: List[OasisAgentProfile],
        file_path: str,
        platform: str = "reddit"
    ):
        """
        保存Profile到文件（根据平台选择正确格式）
        
        OASIS平台格式要求：
        - Twitter: CSV格式
        - Reddit: JSON格式
        
        Args:
            profiles: Profile列表
            file_path: 文件路径
            platform: 平台类型 ("reddit" 或 "twitter")
        """
        if platform == "twitter":
            self._save_twitter_csv(profiles, file_path)
        else:
            self._save_reddit_json(profiles, file_path)
    
    def _save_twitter_csv(self, profiles: List[OasisAgentProfile], file_path: str):
        """
        保存Twitter Profile为CSV格式（符合OASIS官方要求）
        
        OASIS Twitter要求的CSV字段：
        - user_id: 用户ID（根据CSV顺序从0开始）
        - name: 用户真实姓名
        - username: 系统中的用户名
        - user_char: 详细人设描述（注入到LLM系统提示中，指导Agent行为）
        - description: 简短的公开简介（显示在用户资料页面）
        
        user_char vs description 区别：
        - user_char: 内部使用，LLM系统提示，决定Agent如何思考和行动
        - description: 外部显示，其他用户可见的简介
        """
        import csv
        
        # 确保文件扩展名是.csv
        if not file_path.endswith('.csv'):
            file_path = file_path.replace('.json', '.csv')
        
        with open(file_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            
            # 写入OASIS要求的表头
            headers = ['user_id', 'name', 'username', 'user_char', 'description']
            writer.writerow(headers)
            
            # 写入数据行
            for idx, profile in enumerate(profiles):
                # user_char: 完整人设（bio + persona），用于LLM系统提示
                user_char = profile.bio
                if profile.persona and profile.persona != profile.bio:
                    user_char = f"{profile.bio} {profile.persona}"
                # 处理换行符（CSV中用空格替代）
                user_char = user_char.replace('\n', ' ').replace('\r', ' ')
                
                # description: 简短简介，用于外部显示
                description = profile.bio.replace('\n', ' ').replace('\r', ' ')
                
                row = [
                    idx,                    # user_id: 从0开始的顺序ID
                    profile.name,           # name: 真实姓名
                    profile.user_name,      # username: 用户名
                    user_char,              # user_char: 完整人设（内部LLM使用）
                    description             # description: 简短简介（外部显示）
                ]
                writer.writerow(row)
        
        logger.info(f"已保存 {len(profiles)} 个Twitter Profile到 {file_path} (OASIS CSV格式)")
    
    def _normalize_gender(self, gender: Optional[str]) -> str:
        """
        标准化gender字段为OASIS要求的英文格式
        
        OASIS要求: male, female, other
        """
        if not gender:
            return "other"
        
        gender_lower = gender.lower().strip()
        
        # 中文映射
        gender_map = {
            "男": "male",
            "女": "female",
            "机构": "other",
            "其他": "other",
            # 英文已有
            "male": "male",
            "female": "female",
            "other": "other",
        }
        
        return gender_map.get(gender_lower, "other")
    
    def _save_reddit_json(self, profiles: List[OasisAgentProfile], file_path: str):
        """
        保存Reddit Profile为JSON格式
        
        使用与 to_reddit_format() 一致的格式，确保 OASIS 能正确读取。
        必须包含 user_id 字段，这是 OASIS agent_graph.get_agent() 匹配的关键！
        
        必需字段：
        - user_id: 用户ID（整数，用于匹配 initial_posts 中的 poster_agent_id）
        - username: 用户名
        - name: 显示名称
        - bio: 简介
        - persona: 详细人设
        - age: 年龄（整数）
        - gender: "male", "female", 或 "other"
        - mbti: MBTI类型
        - country: 国家
        """
        data = []
        for idx, profile in enumerate(profiles):
            # 使用与 to_reddit_format() 一致的格式
            item = {
                "user_id": profile.user_id if profile.user_id is not None else idx,  # 关键：必须包含 user_id
                "username": profile.user_name,
                "name": profile.name,
                "bio": profile.bio[:150] if profile.bio else f"{profile.name}",
                "persona": profile.persona or f"{profile.name} is a participant in social discussions.",
                "karma": profile.karma if profile.karma else 1000,
                "created_at": profile.created_at,
                # OASIS必需字段 - 确保都有默认值
                "age": profile.age if profile.age else 30,
                "gender": self._normalize_gender(profile.gender),
                "mbti": profile.mbti if profile.mbti else "ISTJ",
                "country": profile.country if profile.country else "中国",
            }
            
            # 可选字段
            if profile.profession:
                item["profession"] = profile.profession
            if profile.interested_topics:
                item["interested_topics"] = profile.interested_topics
            
            data.append(item)
        
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        
        logger.info(f"已保存 {len(profiles)} 个Reddit Profile到 {file_path} (JSON格式，包含user_id字段)")
    
    # 保留旧方法名作为别名，保持向后兼容
    def save_profiles_to_json(
        self,
        profiles: List[OasisAgentProfile],
        file_path: str,
        platform: str = "reddit"
    ):
        """[已废弃] 请使用 save_profiles() 方法"""
        logger.warning("save_profiles_to_json已废弃，请使用save_profiles方法")
        self.save_profiles(profiles, file_path, platform)

