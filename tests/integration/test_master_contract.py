"""Zero-trust regression gates added by the model-agnostic optimization."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess

import pytest

from bridge.config import BridgeConfig
from bridge.executor import build_review_prompt
from bridge.models import State, TaskSpec, TransitionError
from bridge.orchestrator import parse, AccountLimits, TokenPricing
from bridge.quota import evaluate_limits, run_cost
from bridge.review import EvidenceError, diff, snapshot, scope_violations
from bridge.service import Bridge
from tests.conftest import git, spec, run

CHECK = spec()["verification_commands"][0]
GATES = '''version: 1
accounts: {default: {provider: openai}}
agents: {codex: {adapter: codex-cli, account: default}}
roles: {executor: codex}
workflow: {stages: [execute, test]}
'''
LEAN = GATES.replace('roles: {executor: codex}', 'roles: {executor: codex, reviewer: codex}').replace(
    'stages: [execute, test]', 'stages: [execute, test, review], review_policy: risk_based')


def make(repo, fake_codex, text=GATES, **cfg):
    return Bridge(repo, BridgeConfig(lock_dir=str(fake_codex / 'lock'), retry_backoff_s=0, **cfg), parse(text))


def test_empty_and_zero_test_outputs_never_auto_close(repo, fake_codex, monkeypatch):
    b = make(repo, fake_codex)
    with pytest.raises(ValueError, match='verification command'):
        run(b.create_task(spec(verification_commands=[])))
    monkeypatch.setenv('FAKE_CODEX_WRITE', 'src/app.py=x = 1\n')
    t = run(b.create_task(spec(verification_commands=['python3 -c "print(\'0 tests ran\')"'])))['task_id']
    assert run(b.execute_task(t, wait=True))['state'] == State.REWORK
    assert not b.store.attempts(t)[-1]['verification']['passed']


def test_verification_cannot_change_tested_input(make_bridge, repo, monkeypatch):
    monkeypatch.setenv('FAKE_CODEX_WRITE', 'src/app.py=x = 2\n')
    check = ('python3 -c "from pathlib import Path; p=Path(\'src/app.py\'); '
             'assert p.read_text().strip()==\'x = 2\'; p.write_text(\'x = 3\\n\')"')
    b = make_bridge()
    t = run(b.create_task(spec(verification_commands=[check])))['task_id']
    assert run(b.execute_task(t, wait=True))['state'] == State.REWORK
    ver = b.store.attempts(t)[-1]['verification']
    assert 'src/app.py' in ver['changed_by_verification'] and not ver['passed']


def test_mode_and_stage_drift_refuse_approval(make_bridge, repo, monkeypatch):
    monkeypatch.setenv('FAKE_CODEX_WRITE', 'src/app.py=x = 2\n')
    b = make_bridge()
    t = run(b.create_task(spec()))['task_id']
    assert run(b.execute_task(t, wait=True))['state'] == State.REVIEW
    app = repo / 'src/app.py'; app.chmod(0o755)
    with pytest.raises(TransitionError, match='worktree changed'):
        run(b.review_task(t, 'approve', 'mode changed'))
    app.chmod(0o644); git(repo, 'add', 'src/app.py')
    with pytest.raises(TransitionError, match='worktree changed'):
        run(b.review_task(t, 'approve', 'index changed'))


def test_protected_blob_not_persisted_to_git(repo):
    secret = repo / 'private.key'; secret.write_text('synthetic fixture, not a real private key')
    oid = subprocess.check_output(['git', '-C', str(repo), 'hash-object', str(secret)], text=True).strip()
    snapshot(repo, BridgeConfig().protected_paths)
    assert subprocess.run(['git', '-C', str(repo), 'cat-file', '-e', oid], capture_output=True).returncode != 0


def test_hidden_index_rejected_and_ignored_exclusion(repo):
    git(repo, 'update-index', '--assume-unchanged', 'src/app.py')
    with pytest.raises(EvidenceError, match='index flags'):
        snapshot(repo, [])
    git(repo, 'update-index', '--no-assume-unchanged', 'src/app.py')
    (repo / '.gitignore').write_text('.env\nsrc/cache.dat\n')
    git(repo, 'add', '.gitignore'); git(repo, 'commit', '-qm', 'ignore')
    path = repo / 'src/cache.dat'; path.write_text('aaaa'); original = path.stat()
    before = snapshot(repo, [], ['src/cache.dat']); path.write_text('bbbb'); os.utime(path, ns=(original.st_atime_ns, original.st_mtime_ns))
    d = diff(repo, before, [])
    assert d['ignored_files'] == ['src/cache.dat']
    assert scope_violations([], {'allowed_paths':['src/**'], 'excluded_paths':['src/cache.dat']}, BridgeConfig(), False, d['ignored_files']) == ['excluded path changed: src/cache.dat']


def test_review_keeps_criteria_and_omits_author_conclusion():
    task = TaskSpec(**spec(context='a'*19000, acceptance_criteria=['MANDATORY_CRITERION'])).model_dump()
    prompt = build_review_prompt('T0001', task, {'verification': {'checks':[{'command':'CHECK_SENTINEL','passed':True}]}, 'final': {'summary':'WRITER_VERDICT'}})
    assert 'MANDATORY_CRITERION' in prompt and 'CHECK_SENTINEL' in prompt
    assert 'WRITER_VERDICT' not in prompt


def test_review_only_requires_human(make_bridge, monkeypatch):
    monkeypatch.setenv('FAKE_CODEX_WRITE', 'src/app.py=x = 2\n')
    b = make_bridge(); t = run(b.create_task(spec(verification_commands=[])))['task_id']
    assert run(b.execute_task(t, wait=True))['state'] == State.REVIEW
    assert b.store.attempts(t)[-1]['verification']['status'] == 'REVIEW_ONLY'
    assert not b.store.attempts(t)[-1]['verification']['passed']
    assert run(b.review_task(t, 'approve', 'manual review'))['state'] == State.APPROVED
    assert b.human_approve(t)['state'] == State.DONE


def test_risk_routing_uses_one_cli_only_with_owner_approved_checkpoint(repo, fake_codex, monkeypatch):
    monkeypatch.setenv('FAKE_CODEX_WRITE', 'src/app.py=x = 2\n')
    b = make(repo, fake_codex, LEAN, trusted_verification=[CHECK])
    t = run(b.create_task(spec()))['task_id']; assert run(b.execute_task(t, wait=True))['state'] == State.DONE
    assert len((fake_codex/'log.jsonl').read_text().splitlines()) == 1
    assert b.store.attempts(t)[-1]['review']['reviewer'] == 'bridge'
    # A financial intent is escalated even when the caller declares low risk.
    t = run(b.create_task(spec(objective='Change payment policy', risk_level='low')))['task_id']
    assert b.store.get(t)['spec']['risk_level'] == 'high'
    assert run(b.execute_task(t, wait=True))['state'] == State.APPROVED


def test_business_sources_and_criterion_mapping(repo, fake_codex):
    path=repo/'decision.md'; path.write_text('Approve owner scope, no cross-tenant access\n'); digest=hashlib.sha256(path.read_bytes()).hexdigest()
    b=make(repo,fake_codex,LEAN,business_sources={'decision.md':{'sha256':digest,'authority':'product-owner'}})
    contract={'flow':'users','actors':['owner'],'invariants':['tenant isolation'],'transitions':['read own record'],'effects':[],
              'decisions':[{'source':'decision.md','content_sha256':digest,'authority':'product-owner','status':'approved','capture_scope':'approved story revision'}],
              'open_questions':[],'coverage':[{'criterion':1,'commands':[0]}]}
    with pytest.raises(ValueError, match='business contract'):
        run(b.create_task(spec(kind='feature')))
    t=run(b.create_task(spec(kind='feature',business=contract)))['task_id']
    path.write_text('superseded\n')
    with pytest.raises(ValueError, match='content changed'):
        run(b.execute_task(t,wait=True))
    assert b.store.get(t)['state']==State.READY
    contract['coverage']=[{'criterion':1,'commands':[99]}]
    with pytest.raises(ValueError, match='acceptance criterion'):
        run(b.create_task(spec(kind='feature',business=contract)))


def test_usage_unknown_not_zero():
    price = TokenPricing(input_per_mtok=1, output_per_mtok=1)
    assert run_cost(None, {'input_tokens':'unknown','output_tokens':0}, price) == (None, 'unavailable')
    assert run_cost(float('inf'), None, None)==(None,'unavailable')
    assert evaluate_limits(AccountLimits(five_hour_pct=90),None,None,0)['status']=='unknown'
    assert evaluate_limits(AccountLimits(five_hour_pct=90,unknown_quota_policy='block'),None,None,0)['status']=='limited'
