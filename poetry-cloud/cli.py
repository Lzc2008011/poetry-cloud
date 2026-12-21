"""Unified offline poetry-cloud command line."""
import argparse
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
from cento_search import search
from lianzi import explore
from lineage import Lineage
import tournament as tournament_engine
import cloud_evolve
import cloud_miner


def _load_json_file(path):
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(data, (dict, list)):
        raise ValueError('JSON 文件须为对象或数组：' + str(path))
    return data


def _run_cloud(action, args):
    """执行 v1.0 诗云端到端子命令。"""
    if action == 'mine':
        seed = _load_json_file(args['seed'])
        if not isinstance(seed, dict):
            raise ValueError('种子文件必须是 JSON 对象。')
        brief = cloud_miner.mine_cloud(seed, lines_per_slot=args['lines_per_slot'])
        if args['out']:
            args['out'].write_text(json.dumps(brief, ensure_ascii=False, indent=2) + '\n',
                                   encoding='utf-8')
            return {'out': str(args['out']), 'total_lines':
                    brief['corpus_line_cloud']['total_lines'],
                    'slots': len(brief['corpus_line_cloud']['slots'])}
        return brief
    if action == 'assemble':
        pool = _load_json_file(args['pool'])
        result = cloud_evolve.assemble_pool(
            pool, top_k=args['top_k'], beam_width=args['beam_width'],
            max_lint_high=args['max_lint_high'])
        if args['out']:
            args['out'].write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n',
                                   encoding='utf-8')
            return {'out': str(args['out']), 'feasible': result['feasible'],
                    'trajectories': [item['id'] for item in result['trajectories']],
                    'hard_passed_count': result['hard_passed_count'],
                    'theoretical_combinations': result['theoretical_combinations']}
        return result
    if action == 'burst-prepare':
        document = _load_json_file(args['input'])
        if not isinstance(document, dict):
            raise ValueError('burst 输入必须是 JSON 对象。')
        if 'state' in document:
            state = document['state']
            targets = document.get('target_slots')
            candidates = document.get('replacement_candidates')
            task_id = document.get('task_id')
        else:
            state = document
            targets = document.get('target_slots')
            candidates = document.get('replacement_candidates')
            # 状态的 task_id 属于拼装阶段；每轮引爆由内容派生独立 id，避免谱系撞车。
            task_id = None
        if targets is None or candidates is None:
            raise ValueError('burst 输入须含 target_slots 与 replacement_candidates。')
        return cloud_evolve.prepare_local_burst(
            state, targets, candidates, blind_out=args['blind_out'],
            key_out=args['key_out'], task_id=task_id)
    if action == 'burst-finalize':
        result = cloud_evolve.finalize_local_burst(
            args['key'], args['verdict'], lineage_path=args['lineage'])
        if args['output']:
            args['output'].write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n',
                                      encoding='utf-8')
            return {'output': str(args['output']), 'winner_id': result['winner_id'],
                    'winner_role': result['winner_role'], 'promoted': result['promoted'],
                    'revision_beat_initial': result['revision_beat_initial'],
                    'elite_guard': result['elite_guard'],
                    'evolution': result['evolution']}
        return {'task_id': result['task_id'], 'winner_id': result['winner_id'],
                'winner_role': result['winner_role'], 'winner_text': result['winner_text'],
                'promoted': result['promoted'],
                'revision_beat_initial': result['revision_beat_initial'],
                'elite_guard': result['elite_guard'],
                'evolution': result['evolution'], 'lineage': result['lineage']}
    if action == 'swap':
        target = args['drawer_index'] if args['drawer_index'] is not None else args['text']
        result = cloud_evolve.swap_slot(
            args['state'], args['slot'], target, provenance=args['provenance'])
        if args['out']:
            args['out'].write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n',
                                   encoding='utf-8')
            return {'out': str(args['out']), 'selected': result['selected'],
                    'swap': result['swap'], 'feedback': result['feedback']}
        draft = result['drafts'][result['selected']]
        return {'selected': result['selected'], 'swap': result['swap'],
                'text': draft['text'].split('\n'),
                'feedback': result['feedback']}
    if action == 'render':
        state = _load_json_file(args['state']) if isinstance(args['state'], Path) else args['state']
        evolution = None
        if args['evolution']:
            evolution = _load_json_file(args['evolution'])
            if isinstance(evolution, dict):
                evolution = evolution.get('evolution')
        card = cloud_evolve.render_cloud_card(state, evolution)
        if args['out']:
            args['out'].write_text(card, encoding='utf-8')
            return {'out': str(args['out']), 'chars': len(card)}
        return card
    raise ValueError('未知 cloud 子命令：' + action)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='command', required=True)
    cento = subs.add_parser('cento', help='约束集句束搜索')
    cento.add_argument('--form', required=True)
    for name in ('variant', 'rhyme', 'cues', 'dynasty', 'genre'):
        cento.add_argument('--'+name)
    cento.add_argument('--lock', dest='locks', action='append', default=[])
    cento.add_argument('--exclude-author', action='append', default=[])
    cento.add_argument('--exclude-title', action='append', default=[],
                       help='排除某个诗题的全部其余原句，可重复或逗号分隔；繁简兼容')
    cento.add_argument('--beam-width', type=int, default=24)
    cento.add_argument('--top-k', type=int, default=3)
    cento.add_argument('--max-char-repeat', type=int, default=1,
                       help='非叠句位同一汉字最多出现的句数（默认 1）')
    cento.add_argument('--allow-season-conflict', dest='season_conflict', action='store_false',
                       help='关闭默认的时空/季节跨句冲突过滤')
    cento.add_argument('--coherence-filter', dest='coherence_filter',
                       action=argparse.BooleanOptionalAction, default=True,
                       help='默认开启主题域/末句语义连贯过滤；--no-coherence-filter 关闭')
    lianzi = subs.add_parser('lianzi', help='真实搭配炼字探索')
    lianzi.add_argument('--draft', required=True)
    lianzi.add_argument('--position', type=int, required=True)
    lianzi.add_argument('--tone', choices=['平', '仄', '中'])
    lianzi.add_argument('--rhyme')
    lianzi.add_argument('--book', default='平水韵')
    lianzi.add_argument('--dynasty', default='唐,宋')
    lianzi.add_argument('--genre')
    lianzi.add_argument('--top-k', type=int, default=9)
    lianzi.add_argument('--mining-hint', action=argparse.BooleanOptionalAction, default=True,
                        help='只读查询 round4 挖掘库的共现统计提示（默认开启）')
    lineage = subs.add_parser('lineage', help='JSONL 修改谱系')
    lineage.add_argument('--file', type=Path, required=True)
    lineage.add_argument('--add', type=Path, help='追加一个 JSON 节点文件')
    lineage.add_argument('--format', choices=['json', 'markdown'], default='json')
    lineage.add_argument('--best', metavar='审美轴')
    tour = subs.add_parser('tournament', help='L4 C3 精英保留匿名两两锦标赛')
    actions = tour.add_subparsers(dest='action', required=True)
    prepare = actions.add_parser('prepare', help='硬校验候选并生成匿名对决包')
    prepare.add_argument('--input', type=Path, required=True, help='候选池 JSON')
    prepare.add_argument('--blind-out', type=Path, required=True, help='匿名对决包输出')
    prepare.add_argument('--key-out', type=Path, required=True, help='解密映射表输出')
    finalize = actions.add_parser('finalize', help='汇总评委裁决并选出精英保留胜者')
    finalize.add_argument('--key', type=Path, required=True)
    finalize.add_argument('--verdict', type=Path, action='append', required=True,
                          help='匿名评委裁决 JSON，可重复以支持跨模型双评委')
    finalize.add_argument('--output', type=Path, help='结果输出文件；省略则打印')
    finalize.add_argument('--lineage', type=Path, help='追加演化谱系 JSONL（限 poetry-cloud/）')
    cloud = subs.add_parser('cloud', help='v1.0 诗云端到端：mine/assemble/burst/swap/render')
    cloud_actions = cloud.add_subparsers(dest='cloud_action', required=True)
    cloud_mine = cloud_actions.add_parser('mine', help='L1 三源离线素材云召回')
    cloud_mine.add_argument('--seed', type=Path, required=True, help='种子 JSON')
    cloud_mine.add_argument('--out', type=Path, help='brief 输出 JSON；省略则打印')
    cloud_mine.add_argument('--lines-per-slot', type=int, default=20)
    cloud_assemble = cloud_actions.add_parser('assemble', help='L2 确定性拼装完整初稿')
    cloud_assemble.add_argument('--pool', type=Path, required=True, help='定稿池 JSON')
    cloud_assemble.add_argument('--out', type=Path, help='结果输出 JSON；省略则打印')
    cloud_assemble.add_argument('--top-k', type=int, default=3)
    cloud_assemble.add_argument('--beam-width', type=int, default=64)
    cloud_assemble.add_argument('--max-lint-high', type=int, default=0)
    burst_prepare = cloud_actions.add_parser('burst-prepare', help='L3 局部引爆：硬筛并生成匿名对决包')
    burst_prepare.add_argument('--input', type=Path, required=True,
                               help='burst 请求 JSON：state + target_slots + replacement_candidates')
    burst_prepare.add_argument('--blind-out', type=Path, required=True)
    burst_prepare.add_argument('--key-out', type=Path, required=True)
    burst_finalize = cloud_actions.add_parser('burst-finalize', help='L3 精英保留收束')
    burst_finalize.add_argument('--key', type=Path, required=True)
    burst_finalize.add_argument('--verdict', type=Path, action='append', required=True,
                                help='匿名评委裁决 JSON，可重复')
    burst_finalize.add_argument('--output', type=Path, help='完整结果（含状态）输出')
    burst_finalize.add_argument('--lineage', type=Path,
                                help='追加演化谱系 JSONL（限 poetry-cloud/）')
    swap = cloud_actions.add_parser('swap', help='L4 真人换句并实时体检')
    swap.add_argument('--state', type=Path, required=True)
    swap.add_argument('--slot', type=int, required=True)
    swap_source = swap.add_mutually_exclusive_group(required=True)
    swap_source.add_argument('--drawer-index', type=int, help='抽屉第 N 条（从 1 起）')
    swap_source.add_argument('--text', help='用户自己新想的一句')
    swap.add_argument('--provenance', default='USER_SEED',
                      choices=cloud_evolve.ALLOWED_PROVENANCE)
    swap.add_argument('--out', type=Path, help='新状态输出 JSON；省略则打印摘要')
    render = cloud_actions.add_parser('render', help='L4 渲染 Markdown 诗云共创卡片')
    render.add_argument('--state', type=Path, required=True)
    render.add_argument('--evolution', type=Path, help='演化记录 JSON（可选用外部文件）')
    render.add_argument('--out', type=Path, help='Markdown 输出；省略则打印')
    args = vars(parser.parse_args(argv))
    command = args.pop('command')
    try:
        if command == 'cento':
            args['exclude_author'] = [a for value in args['exclude_author'] for a in value.split(',')]
            result = search(**args)
        elif command == 'lianzi':
            result = explore(**args)
        elif command == 'tournament':
            action = args.pop('action')
            if action == 'prepare':
                full = tournament_engine.prepare(
                    args['input'], blind_out=args['blind_out'], key_out=args['key_out'])
                result = {key: value for key, value in full.items() if key not in ('blind', 'key')}
            else:
                result = tournament_engine.finalize(
                    args['key'], args['verdict'], lineage=args['lineage'])
                if args['output']:
                    args['output'].write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                              encoding='utf-8')
                    result = {'output': str(args['output']), 'winner_id': result['winner_id'],
                              'winner_role': result['winner_role'],
                              'revision_beat_initial': result['revision_beat_initial'],
                              'inter_reviewer_agreement': result['inter_reviewer_agreement']}
        elif command == 'cloud':
            result = _run_cloud(args.pop('cloud_action'), args)
        else:
            log = Lineage(args['file'])
            if args['add']:
                log.add(**json.loads(args['add'].read_text(encoding='utf-8-sig')))
            result = log.best(args['best']) if args['best'] else log.export(args['format'])
        if hasattr(sys.stdout, 'reconfigure'):
            sys.stdout.reconfigure(encoding='utf-8')
        print(result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    sys.exit(main())
