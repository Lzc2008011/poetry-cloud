"""L4 C3 elite-preserving anonymous pairwise tournament (standard library only).

All candidates that pass the real hard checks stay in the pool. Initial drafts
(role begins with D, or no parent) are never eliminated. Revisions enter only as
additional candidates. A revision can win only when it beats every initial
draft head-to-head in the anonymous ballots; otherwise the best initial draft
wins. This implements the round-4 finding that revision without elite
preservation turns a good initial draft into a mediocre one.
"""
from __future__ import annotations

import hashlib
import json
from itertools import combinations
from pathlib import Path
import random

from common import expand_cue, prosody, resolve_form
from lineage import Lineage

BLIND_SCHEMA = 'wenxin-tournament-blind/v1'
KEY_SCHEMA = 'wenxin-tournament-key/v1'
RESULT_SCHEMA = 'wenxin-tournament-result/v1'
FREE_FORM_MARKERS = ('古风', '古風', '歌行', '乐府', '樂府')
JUDGING_NOTE = ('匿名两两比较。请只依据诗作文本与题面要求判断；'
                'Alpha/Beta 的角色、作者身份与修改关系已剥离。'
                '每场可选 Alpha、Beta 或 Tie；无法判断时请明确Tie。')


def _load_json(value, label):
    if isinstance(value, Path):
        return json.loads(value.read_text(encoding='utf-8-sig')), value
    if isinstance(value, str) and '\n' not in value and len(value) < 4096:
        path = Path(value)
        if path.is_file():
            return json.loads(path.read_text(encoding='utf-8-sig')), path
    if isinstance(value, (dict, list)):
        return value, None
    raise ValueError(f'{label}须为 JSON 文件路径或已解析对象。')


def _text_list(value, label):
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        raise ValueError(f'{label}须为字符串数组。')
    result = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f'{label}的每一项须为非空字符串。')
        result.append(item.strip())
    return result


def _forbidden_chars(value):
    chars = []
    for item in _text_list(value, 'forbidden_chars'):
        chars.extend(char for char in item if not char.isspace())
    return sorted(set(chars))


def _is_free_form(form):
    return any(marker in form for marker in FREE_FORM_MARKERS)


def _resolve(form):
    form = form.strip()
    if not form:
        raise ValueError('form 不可为空。')
    if _is_free_form(form):
        return form, None, True
    try:
        resolved, book, _ = resolve_form(form)
    except ValueError as exc:
        raise ValueError('未知体式或谱式：' + form) from exc
    return resolved, book, False


def validate_pool(document):
    data, _ = _load_json(document, '候选池')
    if not isinstance(data, dict):
        raise ValueError('候选池 JSON 必须是对象。')
    task_id = data.get('task_id')
    if not isinstance(task_id, str) or not task_id.strip():
        raise ValueError('task_id 须为非空字符串。')
    form = data.get('form')
    if not isinstance(form, str) or not form.strip():
        raise ValueError('form 须为非空字符串。')
    resolved, book, free = _resolve(form)
    rhyme_book = data.get('rhyme_book')
    if rhyme_book is not None and not isinstance(rhyme_book, str):
        raise ValueError('rhyme_book 须为字符串或省略。')
    candidates = data.get('candidates')
    if not isinstance(candidates, list) or not candidates:
        raise ValueError('candidates 须为非空数组。')
    checked, seen = [], set()
    for index, raw in enumerate(candidates, 1):
        if not isinstance(raw, dict):
            raise ValueError(f'第 {index} 个候选须为对象。')
        cid = raw.get('id')
        role = raw.get('role')
        text = raw.get('text')
        if not all(isinstance(value, str) and value.strip() for value in (cid, role, text)):
            raise ValueError(f'第 {index} 个候选须有非空字符串 id、role、text。')
        cid, role, text = cid.strip(), role.strip(), text
        if cid in seen:
            raise ValueError('候选 id 重复：' + cid)
        seen.add(cid)
        parent = raw.get('parent_id')
        if parent is not None and (not isinstance(parent, str) or not parent.strip()):
            raise ValueError('parent_id 须为非空字符串或省略：' + cid)
        note = raw.get('note')
        if note is not None and not isinstance(note, str):
            raise ValueError('note 须为字符串或省略：' + cid)
        checked.append({'id': cid, 'role': role, 'text': text,
                        'parent_id': parent.strip() if isinstance(parent, str) else None,
                        'note': note or ''})
    return {'task_id': task_id.strip(), 'form': resolved, 'requested_form': form.strip(),
            'rhyme_book': rhyme_book or book, 'free_form': free,
            'forbidden_chars': _forbidden_chars(data.get('forbidden_chars')),
            'forbidden_terms': _text_list(data.get('forbidden_terms'), 'forbidden_terms'),
            'candidates': checked}


def _is_initial(candidate):
    role = candidate['role'].strip()
    return not (role[:1].upper() == 'R' or role.startswith('修改')
                or role.startswith('改稿') or candidate.get('parent_id'))


def hard_check(form, text, forbidden_chars, forbidden_terms, free_form=False):
    """Real form/check.py plus forbidden-character/term hard rejection."""
    reasons, hits_chars, hits_terms = [], [], []
    try:
        lines = prosody.split_text(text)
    except ValueError as exc:
        return {'passed': False, 'reasons': ['正文格式无效：' + str(exc)],
                'prosody_status': None, 'line_count': 0,
                'forbidden_chars': [], 'forbidden_terms': []}
    if not lines:
        reasons.append('正文为空。')
    for char in forbidden_chars:
        if any(variant in text for variant in expand_cue(char)):
            hits_chars.append(char)
    for term in forbidden_terms:
        if any(variant in text for variant in expand_cue(term)):
            hits_terms.append(term)
    if hits_chars:
        reasons.append('命中禁用字：' + '、'.join(hits_chars))
    if hits_terms:
        reasons.append('命中禁用词：' + '、'.join(hits_terms))
    report = None
    if free_form or _is_free_form(form):
        status = '未校验（古风/歌行）'
    else:
        report = prosody.check(form, text)
        status = report['status']
        if status == '不合所选谱':
            reasons.append('form/check.py 判为不合所选谱。')
    best = report['candidates'][0] if report else None
    return {'passed': not reasons, 'reasons': reasons, 'prosody_status': status,
            'line_count': len(lines), 'forbidden_chars': hits_chars,
            'forbidden_terms': hits_terms,
            'prosody_error_count': len(best['errors']) if best else None,
            'prosody_review_count': len(best['review']) if best else None}


def _seed(task_id):
    return hashlib.sha256(task_id.encode('utf-8')).hexdigest()


def prepare(pool, *, blind_out=None, key_out=None):
    """Hard-check candidates, keep every passer, and emit anonymous matchups."""
    data = validate_pool(pool)
    passed, rejected = [], []
    for candidate in data['candidates']:
        check = hard_check(data['form'], candidate['text'], data['forbidden_chars'],
                           data['forbidden_terms'], data['free_form'])
        record = {**candidate, 'is_initial': _is_initial(candidate), 'hard_check': check}
        (passed if check['passed'] else rejected).append(record)
    passed.sort(key=lambda item: item['id'])
    seed = _seed(data['task_id'])
    blind_matchups, key_matchups = [], []
    for number, (first, second) in enumerate(combinations(passed, 2), 1):
        matchup_id = f'M{number:03d}'
        rng = random.Random(f'{seed}|{first["id"]}|{second["id"]}')
        alpha, beta = ((first, second) if rng.random() < 0.5 else (second, first))
        blind_matchups.append({'matchup_id': matchup_id,
                               'alpha': {'text': alpha['text']},
                               'beta': {'text': beta['text']}})
        key_matchups.append({'matchup_id': matchup_id,
                             'alpha_id': alpha['id'], 'beta_id': beta['id']})
    blind = {'schema': BLIND_SCHEMA, 'task_id': data['task_id'], 'form': data['form'],
             'rhyme_book': data['rhyme_book'], 'judging_note': JUDGING_NOTE,
             'pool_policy': 'elite_preservation_all_hard_passed_candidates',
             'matchups': blind_matchups}
    key = {'schema': KEY_SCHEMA, 'task_id': data['task_id'], 'form': data['form'],
           'rhyme_book': data['rhyme_book'], 'seed': seed, 'seed_source': 'sha256(task_id)',
           'forbidden_chars': data['forbidden_chars'],
           'forbidden_terms': data['forbidden_terms'],
           'candidates': passed, 'rejected': rejected, 'matchups': key_matchups}
    if blind_out is not None:
        path = Path(blind_out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(blind, ensure_ascii=False, indent=2), encoding='utf-8')
    if key_out is not None:
        path = Path(key_out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(key, ensure_ascii=False, indent=2), encoding='utf-8')
    return {'blind': blind, 'key': key, 'blind_out': str(blind_out) if blind_out else None,
            'key_out': str(key_out) if key_out else None,
            'task_id': data['task_id'], 'form': data['form'],
            'candidates_passed': len(passed), 'candidates_rejected': len(rejected),
            'matchups': len(key_matchups)}


def _winner_label(value):
    if not isinstance(value, str):
        raise ValueError('裁决 winner 须为字符串。')
    label = value.strip().casefold()
    if label in {'alpha', 'a', '甲', '阿尔法', '阿爾法'}:
        return 'Alpha'
    if label in {'beta', 'b', '乙', '贝塔', '貝塔'}:
        return 'Beta'
    if label in {'tie', 'draw', '平', '平局', '和', '='}:
        return 'Tie'
    raise ValueError('未知裁决值：' + value)


def _parse_verdict(document, number):
    data, _ = _load_json(document, '评委裁决')
    if isinstance(data, list):
        reviewer, entries = f'reviewer_{number}', data
    elif isinstance(data, dict):
        reviewer = data.get('reviewer') or data.get('model') or f'reviewer_{number}'
        entries = data.get('matchups')
        if entries is None:
            entries = data.get('verdicts')
        if entries is None:
            entries = data.get('ballots')
        if entries is None:
            raise ValueError('评委裁决须含 matchups 或 verdicts。')
        if isinstance(entries, dict):
            entries = [{'matchup_id': key, 'winner': value} for key, value in entries.items()]
    else:
        raise ValueError('评委裁决须为对象或数组。')
    if not isinstance(entries, list):
        raise ValueError('评委裁决的 matchups 须为数组。')
    verdicts = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError('每条裁决须为对象。')
        matchup_id = entry.get('matchup_id') or entry.get('id') or entry.get('pair_id')
        if not isinstance(matchup_id, str) or not matchup_id.strip():
            raise ValueError('每条裁决须有 matchup_id。')
        matchup_id = matchup_id.strip()
        if matchup_id in verdicts:
            raise ValueError(f'评委 {reviewer} 对 {matchup_id} 重复裁决。')
        winner = entry.get('winner', entry.get('choice', entry.get('verdict')))
        verdicts[matchup_id] = _winner_label(winner)
    if not verdicts:
        raise ValueError(f'评委 {reviewer} 没有有效裁决。')
    return str(reviewer).strip() or f'reviewer_{number}', verdicts


def _rank_key(row):
    return (-row['copeland'], -(row['initial_wins'] - row['initial_losses']),
            -row['wins'], -row['initial_wins'], row['id'])


def _agreement(ballots):
    reviewers = list(ballots)
    details = []
    for first, second in combinations(reviewers, 2):
        common = set(ballots[first]) & set(ballots[second])
        if not common:
            details.append({'reviewers': [first, second], 'common_matchups': 0, 'agreement': None})
            continue
        same = sum(ballots[first][key] == ballots[second][key] for key in common)
        details.append({'reviewers': [first, second], 'common_matchups': len(common),
                        'agreement': round(same / len(common), 6)})
    values = [item['agreement'] for item in details if item['agreement'] is not None]
    return (round(sum(values) / len(values), 6) if values else None), details


def finalize(key, verdicts, *, lineage=None):
    """Aggregate one or more anonymous ballots with elite preservation."""
    key_data, _ = _load_json(key, '解密映射表')
    if not isinstance(key_data, dict) or key_data.get('schema') != KEY_SCHEMA:
        raise ValueError('不是 tournament prepare 生成的解密映射表。')
    candidates = {candidate['id']: candidate for candidate in key_data.get('candidates', [])}
    if not candidates:
        raise ValueError('解密映射表没有候选。')
    matchups = {matchup['matchup_id']: matchup for matchup in key_data.get('matchups', [])}
    if not matchups:
        raise ValueError('解密映射表没有匿名对决；至少需要两个通过硬校验的候选。')
    if isinstance(verdicts, (str, Path, dict)):
        verdicts = [verdicts]
    if not isinstance(verdicts, (list, tuple)) or not verdicts:
        raise ValueError('至少需要一份评委裁决。')
    ballots, reviewer_names = {}, []
    for number, document in enumerate(verdicts, 1):
        reviewer, ballot = _parse_verdict(document, number)
        unique, suffix = reviewer, 2
        while unique in ballots:
            unique = f'{reviewer}#{suffix}'
            suffix += 1
        ballots[unique] = ballot
        reviewer_names.append(unique)
    for reviewer, ballot in ballots.items():
        unknown = set(ballot) - set(matchups)
        if unknown:
            raise ValueError(f'评委 {reviewer} 含未知对决：' + '、'.join(sorted(unknown)))
    decoded = []
    for matchup_id, matchup in matchups.items():
        alpha_id, beta_id = matchup['alpha_id'], matchup['beta_id']
        if alpha_id not in candidates or beta_id not in candidates:
            raise ValueError(f'{matchup_id} 的候选不在映射表中。')
        votes = {reviewer: ballot.get(matchup_id) for reviewer, ballot in ballots.items()
                 if matchup_id in ballot}
        counts = {'Alpha': 0, 'Beta': 0, 'Tie': 0}
        for label in votes.values():
            counts[label] += 1
        top = max(counts.values())
        leaders = [label for label, count in counts.items() if count == top]
        if top == 0:
            result = 'no_verdict'
        elif len(leaders) > 1:
            result = 'tie'
        else:
            result = leaders[0]
        decoded.append({'matchup_id': matchup_id, 'alpha_id': alpha_id, 'beta_id': beta_id,
                        'votes': votes, 'result': result})
    standings = {cid: {'id': cid, 'role': candidate['role'],
                       'is_initial': bool(candidate.get('is_initial')),
                       'wins': 0, 'losses': 0, 'ties': 0, 'matches': 0,
                       'initial_wins': 0, 'initial_losses': 0, 'initial_ties': 0}
                 for cid, candidate in candidates.items()}
    head_to_head = {}
    for row in decoded:
        if row['result'] == 'no_verdict':
            continue
        alpha, beta = standings[row['alpha_id']], standings[row['beta_id']]
        alpha['matches'] += 1
        beta['matches'] += 1
        record = head_to_head.setdefault((row['alpha_id'], row['beta_id']),
                                         {'wins': 0, 'losses': 0, 'ties': 0})
        reverse = head_to_head.setdefault((row['beta_id'], row['alpha_id']),
                                          {'wins': 0, 'losses': 0, 'ties': 0})
        if row['result'] == 'tie':
            alpha['ties'] += 1
            beta['ties'] += 1
            record['ties'] += 1
            reverse['ties'] += 1
        elif row['result'] == 'Alpha':
            alpha['wins'] += 1
            beta['losses'] += 1
            record['wins'] += 1
            reverse['losses'] += 1
        else:
            beta['wins'] += 1
            alpha['losses'] += 1
            reverse['wins'] += 1
            record['losses'] += 1
    initials = [cid for cid, candidate in candidates.items() if candidate.get('is_initial')]
    revisions = [cid for cid in candidates if cid not in initials]
    for cid, row in standings.items():
        row['copeland'] = row['wins'] - row['losses']
        row['win_rate'] = round((row['wins'] + 0.5 * row['ties']) / row['matches'], 6) \
            if row['matches'] else 0.0
        for initial in initials:
            if initial == cid:
                continue
            record = head_to_head.get((cid, initial), {'wins': 0, 'losses': 0, 'ties': 0})
            row['initial_wins'] += record['wins']
            row['initial_losses'] += record['losses']
            row['initial_ties'] += record['ties']
        row['beat_all_initials'] = bool(
            initials and cid not in initials and all(
                head_to_head.get((cid, initial), {}).get('wins', 0)
                > head_to_head.get((cid, initial), {}).get('losses', 0)
                for initial in initials if initial != cid))
    qualified = [cid for cid in revisions if standings[cid]['beat_all_initials']]
    if initials:
        eligible = initials + qualified
    else:
        eligible = list(candidates)
    winner_id = min(eligible, key=lambda cid: _rank_key(standings[cid]))
    winner = candidates[winner_id]
    revision_beat_initial = (None if not initials
                             else bool(winner_id in revisions and standings[winner_id]['beat_all_initials']))
    blocked = [cid for cid in revisions
               if cid not in qualified and
               _rank_key(standings[cid]) < _rank_key(standings[winner_id])]
    standings_list = sorted(standings.values(), key=_rank_key)
    agreement, agreement_details = _agreement(ballots)
    result = {'schema': RESULT_SCHEMA, 'task_id': key_data['task_id'], 'form': key_data['form'],
              'winner_id': winner_id, 'winner_role': winner['role'], 'winner_text': winner['text'],
              'winner_is_initial': bool(winner.get('is_initial')),
              'revision_beat_initial': revision_beat_initial,
              'standings': standings_list,
              'matchups': decoded,
              'reviewers': reviewer_names,
              'inter_reviewer_agreement': agreement,
              'agreement_details': agreement_details,
              'elite_guard': {
                  'policy': '所有通过硬校验的初稿永久保留；修改稿须在直接对决中击败全部初稿方可胜出。',
                  'initial_ids': sorted(initials),
                  'qualified_revision_ids': sorted(qualified),
                  'blocked_revisions': sorted(blocked),
                  'elite_fallback_used': bool(blocked) or (bool(revisions) and winner_id in initials),
              }}
    if lineage is not None:
        log = Lineage(lineage)
        ordered, pending, added = [], list(candidates.values()), set()
        while pending:
            progress = False
            for candidate in list(pending):
                parent = candidate.get('parent_id')
                if parent in candidates and parent not in added:
                    continue
                ordered.append(candidate)
                added.add(candidate['id'])
                pending.remove(candidate)
                progress = True
            if not progress:
                ordered.extend(pending)
                break
        for candidate in ordered:
            parent = candidate.get('parent_id')
            node_id = f'{key_data["task_id"]}:{candidate["id"]}'
            row = standings[candidate['id']]
            log.add(session_id=key_data['task_id'], draft_id=node_id,
                    parent_id=f'{key_data["task_id"]}:{parent}' if parent in candidates else None,
                    operation='draft' if candidate.get('is_initial') else 'revise',
                    text=candidate['text'],
                    provenance={'source_type': 'AI_GENERATED'},
                    literary_intent=(candidate['role'] +
                                     ('；' + candidate.get('note') if candidate.get('note') else '')),
                    cost_and_gain=json.dumps({'copeland': row['copeland'], 'wins': row['wins'],
                                              'losses': row['losses'], 'ties': row['ties']},
                                             ensure_ascii=False),
                    aesthetic_axis=['tournament'],
                    evaluation={'copeland': row['copeland'], 'wins': row['wins'],
                                'losses': row['losses'], 'ties': row['ties']})
        winner_row = standings[winner_id]
        log.add(session_id=key_data['task_id'], draft_id=f'{key_data["task_id"]}:winner',
                parent_id=f'{key_data["task_id"]}:{winner_id}', operation='select',
                text=winner['text'], provenance={'source_type': 'AI_GENERATED'},
                literary_intent=(f'C3 锦标赛胜者：{winner["role"]}；'
                                 f'revision_beat_initial={revision_beat_initial}'),
                cost_and_gain=json.dumps({'winner_id': winner_id, 'winner_role': winner['role'],
                                          'revision_beat_initial': revision_beat_initial,
                                          'inter_reviewer_agreement': agreement},
                                         ensure_ascii=False),
                aesthetic_axis=['tournament'],
                evaluation={'copeland': winner_row['copeland'], 'wins': winner_row['wins'],
                            'losses': winner_row['losses'], 'ties': winner_row['ties']})
        result['lineage'] = str(Path(lineage).resolve())
    return result
