"""Append-only JSONL draft lineage with source validation and Pareto branch selection."""
import json
import math
from pathlib import Path

from common import Corpus, HERE
from cento_search import pareto_front


class Lineage:
    OPERATIONS = {'draft', 'cento', 'lianzi_char', 'revise', 'branch', 'select', 'import', 'prosody_check'}

    def __init__(self, path):
        self.path = Path(path).resolve()
        if not self.path.is_relative_to(HERE):
            raise ValueError('谱系日志只可写入 poetry-cloud/。')
        self.nodes = []
        if self.path.exists():
            for number, line in enumerate(self.path.read_text(encoding='utf-8').splitlines(), 1):
                try:
                    row = json.loads(line)
                    if not isinstance(row, dict) or not row.get('draft_id'):
                        raise ValueError('无效节点')
                    if any(n['draft_id'] == row['draft_id'] for n in self.nodes):
                        raise ValueError('重复 draft_id')
                    self.nodes.append(row)
                except (ValueError, TypeError) as exc:
                    raise ValueError(f'谱系第 {number} 行损坏：{exc}') from exc

    def add(self, *, session_id, draft_id, text, provenance, parent_id=None,
            conception_id=None, operation='draft', literary_intent='', cost_and_gain='',
            aesthetic_axis=(), prosody_report=None, budget_cost=None, evaluation=None):
        if not all(isinstance(x, str) and x.strip() for x in (session_id, draft_id, text)):
            raise ValueError('session_id、draft_id、text 不可为空。')
        if any(n['draft_id'] == draft_id for n in self.nodes):
            raise ValueError('draft_id 已存在。')
        parent = next((n for n in self.nodes if n['draft_id'] == parent_id), None)
        if parent_id and (not parent or parent['session_id'] != session_id):
            raise ValueError('父节点不存在或不属于同一 session。')
        if operation not in self.OPERATIONS:
            raise ValueError('未知 operation。')
        if not isinstance(provenance, dict) or provenance.get('source_type') not in {
                'HUMAN_ORIGINAL', 'AI_GENERATED', 'VERBATIM_CORPUS_LINE', 'CENTO'}:
            raise ValueError('须明确 provenance.source_type。')
        if provenance['source_type'] in {'VERBATIM_CORPUS_LINE', 'CENTO'}:
            records = provenance.get('lines', [])
            if not records:
                raise ValueError('原句声明须附逐句真实出处。')
            with Corpus() as corpus:
                verified = [corpus.verify(r)['line'] for r in records]
            from common import prosody
            if prosody.split_text(text) != verified:
                raise ValueError('正文与原句证据不同。')
        budget_cost = {'model_calls': 0, 'estimated_tokens': 0} if budget_cost is None else budget_cost
        if not isinstance(budget_cost, dict) or any(isinstance(v, bool) or not isinstance(v, (int, float))
                or not math.isfinite(v) or v < 0 for v in budget_cost.values()):
            raise ValueError('预算必须为非负有限数。')
        evaluation = evaluation or {}
        if not isinstance(evaluation, dict) or any(isinstance(v, bool) or not isinstance(v, (int, float))
                or not math.isfinite(v) for v in evaluation.values()):
            raise ValueError('评价维度须为有限数。')
        node = dict(session_id=session_id, draft_id=draft_id, parent_id=parent_id,
                    conception_id=conception_id or (parent['conception_id'] if parent else draft_id),
                    generation=parent['generation']+1 if parent else 0, operation=operation,
                    literary_intent=literary_intent, cost_and_gain=cost_and_gain,
                    aesthetic_axis=[aesthetic_axis] if isinstance(aesthetic_axis, str) else list(aesthetic_axis),
                    text=text, provenance=provenance, prosody_report=prosody_report,
                    budget_cost=budget_cost, evaluation=evaluation)
        encoded = json.dumps(node, ensure_ascii=False, allow_nan=False)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open('a', encoding='utf-8') as stream:
            stream.write(encoded+'\n')
        self.nodes.append(json.loads(encoded))
        return json.loads(encoded)

    def best(self, axis=None):
        nodes = [n for n in self.nodes if not axis or axis in n['aesthetic_axis']]
        dimensions = sorted({k for n in nodes for k in n.get('evaluation', {})})
        return pareto_front(nodes, key=lambda n: tuple(n.get('evaluation', {}).get(k, 0) for k in dimensions))

    def export(self, format='json'):
        if format == 'json':
            return json.loads(json.dumps({'nodes': self.nodes}, ensure_ascii=False))
        if format not in ('markdown', 'md'):
            raise ValueError('导出格式仅支持 json / markdown。')
        return '\n\n'.join(f"### {n['draft_id']} · 第{n['generation']}代\n\n"
                          f"父稿：{n['parent_id'] or '无'}；构思：{n['conception_id']}；操作：{n['operation']}\n\n"
                          f"{n['text']}\n\n意图：{n['literary_intent']}\n\n得失：{n['cost_and_gain']}\n\n"
                          f"记录：{json.dumps(n, ensure_ascii=False)}" for n in self.nodes)
