'''离线测试：004 审批与治理（工具声明 / 审批策略 / 幂等 / 台账 / Web / CLI）。'''

from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agentlab import config, governance
from agentlab.artifacts import APPROVAL_ID_PATTERN, IDEMPOTENCY_KEY_PATTERN, ArtifactStore
from agentlab.governance import (
    ApprovalGovernor,
    args_digest,
    build_approval_request,
    derive_idempotency_key,
    invoke_approver,
    requires_approval,
    summarize_params,
    tool_declarations,
    validate_tool_scope,
)
from agentlab.loop import run
from agentlab.tools.builtin import (
    MAX_BASH_OUTPUT,
    MAX_BASH_TIMEOUT,
    MAX_LIST_ENTRIES,
    MAX_READ_CHARS,
)
from app import _cli_approver
from webapp import make_server


class ScriptedModel:
    def __init__(self, decisions):
        self.decisions = list(decisions)

    def decide(self, messages, tools):
        if self.decisions:
            return self.decisions.pop(0)
        return {'type': 'final', 'answer': 'done'}


def tool(name, arguments, call_id='c1'):
    args = dict(arguments)
    args.setdefault('reason', '治理测试调用')
    return {'type': 'tool', 'tool_calls': [{'id': call_id, 'name': name, 'arguments': args}]}


def events_of(state, kind):
    return [e for e in state.events if e.get('type') == kind]


class BlockingClaimStore(ArtifactStore):
    def __init__(self, db_path):
        super().__init__(db_path)
        self.claimed_event = threading.Event()
        self.release_event = threading.Event()
        self._blocked_once = False
        self._claim_lock = threading.Lock()

    def claim_idempotency(self, key, **kwargs):
        result = super().claim_idempotency(key, **kwargs)
        block = False
        if result.get('outcome') == 'claimed':
            with self._claim_lock:
                if not self._blocked_once:
                    self._blocked_once = True
                    block = True
        if block:
            self.claimed_event.set()
            self.release_event.wait(timeout=5)
        return result


class GovernanceEnvTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.artifact_tmp = tempfile.TemporaryDirectory()
        self.env_keys = (
            'WORKSPACE_DIR',
            'ARTIFACT_DIR',
            'OPENAI_API_KEY',
            'MAX_STEPS',
            'KEEP_RECENT_TOOL_RESULTS',
            'OLD_TOOL_RESULT_MAX_CHARS',
            'TOOL_RESULT_BUDGET_CHARS',
            'MODEL_CONTEXT_TOKENS',
            'CONTEXT_TRIGGER_RATIO',
            'RESERVED_OUTPUT_TOKENS',
            'L2B_KEEP_RECENT_TURNS',
            'SUMMARY_TIMEOUT_SECONDS',
            'APPROVAL_MODE',
            'APPROVAL_TIMEOUT_SECONDS',
        )
        self.old_env = {key: os.environ.get(key) for key in self.env_keys}
        os.environ['WORKSPACE_DIR'] = self.tmp.name
        os.environ['ARTIFACT_DIR'] = str(Path(self.artifact_tmp.name, 'artifacts'))
        os.environ['OPENAI_API_KEY'] = 'test-key'
        os.environ['MAX_STEPS'] = '20'
        os.environ['KEEP_RECENT_TOOL_RESULTS'] = '3'
        os.environ['OLD_TOOL_RESULT_MAX_CHARS'] = '360'
        os.environ['TOOL_RESULT_BUDGET_CHARS'] = '12000'
        for key in (
            'MODEL_CONTEXT_TOKENS',
            'CONTEXT_TRIGGER_RATIO',
            'RESERVED_OUTPUT_TOKENS',
            'L2B_KEEP_RECENT_TURNS',
            'SUMMARY_TIMEOUT_SECONDS',
            'APPROVAL_MODE',
            'APPROVAL_TIMEOUT_SECONDS',
        ):
            os.environ.pop(key, None)

    def tearDown(self):
        for key, old in self.old_env.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old
        self.artifact_tmp.cleanup()
        self.tmp.cleanup()

    def store(self):
        return ArtifactStore(config.artifact_db_path())


class GovernanceDeclarationTests(GovernanceEnvTestCase):
    def test_tool_policies_cover_registered_tools_and_are_copied(self):
        declarations = tool_declarations()
        self.assertEqual(
            set(declarations),
            {'read_file', 'write_file', 'list_dir', 'bash', 'read_tool_result'},
        )
        required = {
            'access', 'scope', 'approval', 'timeout_seconds',
            'max_output_chars', 'max_output_entries', 'max_retries',
        }
        for name, spec in declarations.items():
            self.assertTrue(required.issubset(spec), name)
            self.assertEqual(spec['max_retries'], 0, name)
        self.assertEqual(declarations['read_file']['access'], 'read')
        self.assertEqual(declarations['read_file']['max_output_chars'], MAX_READ_CHARS)
        self.assertEqual(declarations['list_dir']['max_output_entries'], MAX_LIST_ENTRIES)
        self.assertEqual(declarations['bash']['access'], 'exec')
        self.assertEqual(declarations['bash']['scope'], 'workspace_cwd')
        self.assertEqual(declarations['bash']['timeout_seconds'], MAX_BASH_TIMEOUT)
        self.assertEqual(declarations['bash']['max_output_chars'], MAX_BASH_OUTPUT)
        declarations['read_file']['access'] = 'mutated'
        self.assertEqual(tool_declarations()['read_file']['access'], 'read')

    def test_requires_approval_only_for_mutating_tools(self):
        self.assertFalse(requires_approval('read_file'))
        self.assertFalse(requires_approval('list_dir'))
        self.assertFalse(requires_approval('read_tool_result'))
        self.assertTrue(requires_approval('write_file'))
        self.assertTrue(requires_approval('bash'))
        self.assertFalse(requires_approval('unknown'))

    def test_approval_config_defaults_invalid_values_and_env(self):
        self.assertEqual(config.approval_mode(), 'ask')
        self.assertEqual(config.approval_timeout_seconds(), 300)
        os.environ['APPROVAL_MODE'] = 'unexpected'
        self.assertEqual(config.approval_mode(), 'ask')
        os.environ['APPROVAL_MODE'] = 'AUTO'
        self.assertEqual(config.approval_mode(), 'auto')
        os.environ['APPROVAL_TIMEOUT_SECONDS'] = '0'
        self.assertEqual(config.approval_timeout_seconds(), 1)
        os.environ['APPROVAL_TIMEOUT_SECONDS'] = '99999'
        self.assertEqual(config.approval_timeout_seconds(), 3600)
        os.environ['APPROVAL_TIMEOUT_SECONDS'] = 'bad'
        self.assertEqual(config.approval_timeout_seconds(), 300)
        os.environ['APPROVAL_TIMEOUT_SECONDS'] = '77'
        cfg = config.load_config()
        self.assertEqual(cfg.approval_mode, 'auto')
        self.assertEqual(cfg.approval_timeout_seconds, 77)
        policy = config.approval_policy()
        self.assertEqual(policy['mode'], 'auto')
        self.assertEqual(policy['default_decision'], 'deny')
        self.assertEqual(policy['session_grant_scope'], 'run')

    def test_scope_validation_rejects_outside_workspace(self):
        self.assertIsNone(validate_tool_scope('write_file', {'path': 'ok.txt'}))
        self.assertIsNone(validate_tool_scope('read_file', {'path': 'sub/a.txt'}))
        self.assertIsNone(validate_tool_scope('list_dir', {}))
        self.assertIsNone(validate_tool_scope('bash', {'command': 'echo hi'}))
        escaped = validate_tool_scope('write_file', {'path': '../escape.txt'})
        self.assertEqual(escaped['error'], 'FORBIDDEN')
        self.assertFalse(escaped['retryable'])
        absolute = str(Path(self.tmp.name).resolve().parent / 'outside.txt')
        self.assertEqual(validate_tool_scope('read_file', {'path': absolute})['error'], 'FORBIDDEN')
        self.assertIsNone(validate_tool_scope('write_file', {'path': 123}))

    def test_idempotency_key_is_deterministic_and_digest_ignores_metadata(self):
        key1 = derive_idempotency_key('run_a', 'bash', 'call_1', {'command': 'echo hi'})
        key2 = derive_idempotency_key('run_a', 'bash', 'call_1', {'command': 'echo hi', 'reason': 'x'})
        key3 = derive_idempotency_key('run_b', 'bash', 'call_1', {'command': 'echo hi'})
        key4 = derive_idempotency_key('run_a', 'write_file', 'call_1', {'command': 'echo hi'})
        self.assertRegex(key1, IDEMPOTENCY_KEY_PATTERN)
        self.assertEqual(key1, key2)
        self.assertNotEqual(key1, key3)
        self.assertNotEqual(key1, key4)
        explicit1 = derive_idempotency_key('run_a', 'bash', 'call_1', {'idempotency_key': 'job_1', 'command': 'a'})
        explicit2 = derive_idempotency_key('run_b', 'bash', 'call_9', {'idempotency_key': 'job_1', 'command': 'b'})
        self.assertEqual(explicit1, explicit2)
        self.assertRegex(explicit1, IDEMPOTENCY_KEY_PATTERN)
        digest1 = args_digest('write_file', {'path': 'a.txt', 'content': 'x', 'reason': 'one', 'idempotency_key': 'job_1'})
        digest2 = args_digest('write_file', {'path': 'a.txt', 'content': 'x', 'reason': 'two'})
        digest3 = args_digest('write_file', {'path': 'a.txt', 'content': 'y'})
        self.assertEqual(digest1, digest2)
        self.assertNotEqual(digest2, digest3)

    def test_summarize_params_and_approval_request(self):
        write_summary = summarize_params('write_file', {'path': 'a.txt', 'content': 'hello', 'reason': 'r'})
        self.assertEqual(write_summary, {'path': 'a.txt', 'content_chars': 5})
        long_command = 'x' * 500
        bash_summary = summarize_params('bash', {'command': long_command})
        self.assertEqual(len(bash_summary['command']), 400)
        self.assertEqual(bash_summary['timeout_sec'], 10)
        request = build_approval_request(
            'appr_0123456789ab',
            step=2,
            call_id='c2',
            tool='write_file',
            args={'path': 'a.txt', 'content': 'hello', 'reason': 'r'},
            reason='写文件',
            timeout_seconds=45,
        )
        self.assertEqual(request['approval_id'], 'appr_0123456789ab')
        self.assertEqual(request['tool'], 'write_file')
        self.assertEqual(request['timeout_seconds'], 45)
        self.assertEqual(request['params_summary']['content_chars'], 5)
        self.assertEqual(len(request['args_digest']), 16)

    def test_invoke_approver_decisions_exceptions_and_timeout(self):
        request = {'approval_id': 'appr_0123456789ab'}
        self.assertEqual(invoke_approver(lambda req: 'allow_once', request, 1)[:2], ('allow_once', 'user'))
        self.assertEqual(invoke_approver(lambda req: 'timeout', request, 1)[:2], ('timeout', 'timeout'))
        self.assertEqual(invoke_approver(lambda req: 'yes', request, 1)[:2], ('deny', 'invalid_decision'))

        def broken(req):
            raise RuntimeError('boom')

        self.assertEqual(invoke_approver(broken, request, 1)[:2], ('deny', 'approver_error'))

        def slow(req):
            time.sleep(0.3)
            return 'allow_once'

        decision, source, latency_ms = invoke_approver(slow, request, 0.05)
        self.assertEqual((decision, source), ('timeout', 'timeout'))
        self.assertGreaterEqual(latency_ms, 30)

        cancelled = []

        def slow_with_cancel(req):
            time.sleep(0.3)
            return 'allow_once'

        slow_with_cancel.cancel = lambda approval_id: cancelled.append(approval_id)
        self.assertEqual(invoke_approver(slow_with_cancel, request, 0.05)[:2], ('timeout', 'timeout'))
        self.assertEqual(cancelled, ['appr_0123456789ab'])

    def test_governor_modes_fail_closed_and_session_grant(self):
        request = {'approval_id': 'appr_0123456789ab', 'tool': 'write_file'}
        auto = ApprovalGovernor(mode='auto', timeout_seconds=5).authorize(request)
        self.assertTrue(auto['allowed'])
        self.assertEqual(auto['source'], 'policy_auto')
        denied = ApprovalGovernor(mode='deny', timeout_seconds=5).authorize(request)
        self.assertFalse(denied['allowed'])
        self.assertEqual(denied['error_code'], 'APPROVAL_DENIED')
        no_channel = ApprovalGovernor(mode='ask', approver=None, timeout_seconds=5).authorize(request)
        self.assertFalse(no_channel['allowed'])
        self.assertEqual(no_channel['error_code'], 'APPROVAL_REQUIRED')
        self.assertEqual(no_channel['source'], 'no_approver')
        decisions = iter(['allow_once', 'allow_session', 'deny'])
        calls = []

        def approver(req):
            calls.append(req)
            return next(decisions)

        governor = ApprovalGovernor(mode='ask', approver=approver, timeout_seconds=5)
        first = governor.authorize(request)
        self.assertTrue(first['allowed'])
        self.assertEqual(first['decision'], 'allow_once')
        self.assertEqual(first['source'], 'user')
        second = governor.authorize(request)
        self.assertTrue(second['allowed'])
        self.assertEqual(second['decision'], 'allow_session')
        third = governor.authorize(request)
        self.assertTrue(third['allowed'])
        self.assertEqual(third['decision'], 'allow_session')
        self.assertEqual(third['source'], 'session_grant')
        self.assertEqual(len(calls), 2)
        other_tool = governor.authorize({'tool': 'bash'})
        self.assertFalse(other_tool['allowed'])
        self.assertEqual(other_tool['error_code'], 'APPROVAL_DENIED')

    def test_artifact_store_approval_and_idempotency_tables(self):
        store = self.store()
        approval_id = store.new_approval_id()
        result_id = store.new_result_id()
        self.assertRegex(approval_id, APPROVAL_ID_PATTERN)
        self.assertIsNone(store.get_approval(approval_id))
        store.save_approval(
            approval_id,
            step=1,
            call_id='c1',
            tool='write_file',
            args={'path': 'a.txt', 'content': 'x'},
            decision='allow_once',
            decision_source='user',
            status='allowed',
            latency_ms=12,
            result_id=result_id,
            created_at='2026-12-23T00:00:00+00:00',
            decided_at='2026-12-23T00:00:01+00:00',
        )
        saved = store.get_approval(approval_id)
        self.assertEqual(saved['tool'], 'write_file')
        self.assertEqual(saved['decision'], 'allow_once')
        self.assertEqual(saved['status'], 'allowed')
        self.assertEqual(saved['args']['content'], 'x')
        self.assertEqual(saved['result_id'], result_id)
        self.assertEqual(saved['created_at'], '2026-12-23T00:00:00+00:00')
        self.assertEqual(saved['decided_at'], '2026-12-23T00:00:01+00:00')
        by_result = store.get_approval_by_result_id(result_id)
        self.assertEqual(by_result['approval_id'], approval_id)
        self.assertIsNone(store.get_approval_by_result_id('res_000000000000'))
        self.assertIsNone(store.get_approval('appr_bad'))
        with self.assertRaises(ValueError):
            store.save_approval('bad', step=1, call_id='c1', tool='write_file', args={}, decision='allow_once', decision_source='user', status='allowed')
        with self.assertRaises(ValueError):
            store.save_approval(store.new_approval_id(), step=1, call_id='c1', tool='write_file', args={}, decision='allow_once', decision_source='user', status='allowed', result_id='bad')
        key = derive_idempotency_key('run_a', 'write_file', 'c1', {'idempotency_key': 'job_1'})
        self.assertRegex(key, IDEMPOTENCY_KEY_PATTERN)
        self.assertIsNone(store.get_idempotency(key))
        digest = args_digest('write_file', {'path': 'a.txt', 'content': 'x'})
        claimed = store.claim_idempotency(
            key,
            run_id='run_a',
            step=1,
            call_id='c1',
            tool='write_file',
            args_digest=digest,
            lease_seconds=60,
        )
        self.assertEqual(claimed['outcome'], 'claimed')
        self.assertEqual(store.get_idempotency(key)['state'], 'pending')
        self.assertEqual(store.claim_idempotency(
            key, run_id='run_b', step=2, call_id='c2', tool='write_file', args_digest=digest,
        )['outcome'], 'in_progress')
        self.assertEqual(store.claim_idempotency(
            key, run_id='run_b', step=2, call_id='c2', tool='write_file', args_digest='other',
        )['outcome'], 'conflict')
        self.assertTrue(store.complete_idempotency(
            key,
            claimed['owner_token'],
            status='ok',
            result_id='res_0123456789ab',
            result={'path': 'a.txt', 'bytes_written': 1},
        ))
        row = store.get_idempotency(key)
        self.assertEqual(row['tool'], 'write_file')
        self.assertEqual(row['result']['path'], 'a.txt')
        self.assertEqual(row['state'], 'completed')
        self.assertIsNone(row['owner_token'])
        self.assertEqual(row['replay_count'], 0)
        replay = store.claim_idempotency(
            key, run_id='run_c', step=3, call_id='c3', tool='write_file', args_digest=digest,
        )
        self.assertEqual(replay['outcome'], 'replay')
        self.assertEqual(replay['row']['replay_count'], 1)
        self.assertEqual(store.get_idempotency(key)['replay_count'], 1)
        self.assertEqual(store.record_idempotency_replay(key), 2)
        self.assertEqual(store.record_idempotency_replay(key), 3)
        self.assertIsNone(store.get_idempotency('idem_bad'))
        with self.assertRaises(ValueError):
            store.claim_idempotency('bad', run_id='r', step=1, call_id='c', tool='write_file', args_digest='d')
        with self.assertRaises(ValueError):
            store.complete_idempotency(key, '', status='ok', result_id=result_id, result={})

    def test_idempotency_lease_release_unknown_and_old_schema_migration(self):
        db_path = Path(self.artifact_tmp.name, 'legacy.db')
        legacy = sqlite3.connect(str(db_path))
        legacy.execute('''
            CREATE TABLE approvals (
              approval_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, decided_at TEXT,
              step INTEGER, call_id TEXT, tool TEXT, args_json TEXT NOT NULL,
              decision TEXT, decision_source TEXT, status TEXT, latency_ms INTEGER
            )
        ''')
        legacy.execute('''
            CREATE TABLE idempotency (
              key TEXT PRIMARY KEY, created_at TEXT NOT NULL, run_id TEXT, step INTEGER,
              call_id TEXT, tool TEXT, args_digest TEXT NOT NULL, status TEXT,
              result_id TEXT, result_json TEXT NOT NULL, replay_count INTEGER NOT NULL DEFAULT 0
            )
        ''')
        legacy.execute(
            'INSERT INTO approvals VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            ('appr_000000000001', '2026-12-22T00:00:00+00:00', '2026-12-22T00:00:01+00:00',
             1, 'c1', 'write_file', '{}', 'deny', 'user', 'denied', 1000),
        )
        old_key = 'idem_' + '1' * 24
        legacy.execute(
            'INSERT INTO idempotency VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (old_key, '2026-12-22T00:00:00+00:00', 'run_old', 1, 'c1', 'write_file', 'digest-old',
             'ok', 'res_000000000001', '{"path":"old.txt"}', 0),
        )
        legacy.commit()
        legacy.close()

        store = ArtifactStore(db_path)
        migrated_approval = store.get_approval('appr_000000000001')
        self.assertIsNone(migrated_approval['result_id'])
        migrated_idem = store.get_idempotency(old_key)
        self.assertEqual(migrated_idem['state'], 'completed')
        self.assertEqual(migrated_idem['result']['path'], 'old.txt')

        key = derive_idempotency_key('run_t', 'write_file', 'c1', {'idempotency_key': 'lease'})
        digest = args_digest('write_file', {'path': 'lease.txt', 'content': 'x'})
        lease_claim = store.claim_idempotency(
            key, run_id='run_t', step=1, call_id='c1', tool='write_file', args_digest=digest,
            lease_seconds=0.05,
        )
        self.assertEqual(lease_claim['outcome'], 'claimed')
        time.sleep(0.08)
        expired = store.claim_idempotency(
            key, run_id='run_t2', step=1, call_id='c2', tool='write_file', args_digest=digest,
        )
        self.assertEqual(expired['outcome'], 'unknown')
        self.assertEqual(expired['reason'], 'lease_expired')
        self.assertEqual(store.get_idempotency(key)['state'], 'unknown')

        key_release = derive_idempotency_key('run_t', 'write_file', 'c1', {'idempotency_key': 'release'})
        claim2 = store.claim_idempotency(
            key_release, run_id='run_t', step=1, call_id='c1', tool='write_file', args_digest=digest,
        )
        self.assertTrue(store.release_idempotency(key_release, claim2['owner_token']))
        self.assertIsNone(store.get_idempotency(key_release))

        claim3 = store.claim_idempotency(
            key_release, run_id='run_t', step=1, call_id='c1', tool='write_file', args_digest=digest,
        )
        self.assertTrue(store.mark_idempotency_unknown(key_release, claim3['owner_token'], reason='manual'))
        self.assertEqual(store.get_idempotency(key_release)['state'], 'unknown')
        self.assertEqual(store.get_idempotency(key_release)['state_detail'], 'manual')


class LoopGovernanceTests(GovernanceEnvTestCase):
    def _run(self, decisions, store=None, **kwargs):
        return run(
            '治理任务',
            ScriptedModel(decisions),
            artifact_store=store or self.store(),
            **kwargs,
        )

    def test_default_ask_without_approver_fails_closed(self):
        state = self._run([
            tool('write_file', {'path': 'a.txt', 'content': 'x'}, 'c1'),
            tool('bash', {'command': 'echo hi> b.txt'}, 'c2'),
            {'type': 'final', 'answer': '完成'},
        ])
        self.assertEqual(state.status, 'done')
        ctx = events_of(state, 'context')[0]['context']
        self.assertEqual(ctx['approval_policy']['mode'], 'ask')
        self.assertEqual(ctx['approval_policy']['default_decision'], 'deny')
        self.assertEqual(set(ctx['tool_policies']), {'read_file', 'write_file', 'list_dir', 'bash', 'read_tool_result'})
        self.assertRegex(ctx['run_id'], r'^run_[0-9a-f]{12}$')
        approvals = events_of(state, 'approval')
        self.assertEqual(len(approvals), 2)
        for event in approvals:
            self.assertEqual(event['status'], 'denied')
            self.assertFalse(event['allowed'])
            self.assertEqual(event['decision_source'], 'no_approver')
            self.assertEqual(event['error_code'], 'APPROVAL_REQUIRED')
            self.assertRegex(event['approval_id'], APPROVAL_ID_PATTERN)
            self.assertTrue(event['params_summary'])
        tools = events_of(state, 'tool')
        self.assertEqual(len(tools), 2)
        for index, event in enumerate(tools):
            self.assertEqual(event['status'], 'rejected')
            self.assertEqual(event['result']['error'], 'APPROVAL_REQUIRED')
            self.assertFalse(event['result']['retryable'])
            self.assertEqual(event['approval']['approval_id'], approvals[index]['approval_id'])
        self.assertFalse(Path(self.tmp.name, 'a.txt').exists())
        self.assertFalse(Path(self.tmp.name, 'b.txt').exists())

    def test_allow_once_then_session_grant_reuses_permission(self):
        seen = []

        def approver(request):
            seen.append(request)
            return 'allow_once' if len(seen) == 1 else 'allow_session'

        store = self.store()
        state = self._run([
            tool('write_file', {'path': 'a.txt', 'content': 'A'}, 'c1'),
            tool('write_file', {'path': 'b.txt', 'content': 'B'}, 'c2'),
            tool('write_file', {'path': 'c.txt', 'content': 'C'}, 'c3'),
            {'type': 'final', 'answer': '写好了'},
        ], store=store, approver=approver, run_id='run_governor_test')
        self.assertEqual(state.status, 'done')
        self.assertEqual(len(seen), 2)
        approvals = events_of(state, 'approval')
        self.assertEqual(len(approvals), 3)
        self.assertEqual([e['decision'] for e in approvals], ['allow_once', 'allow_session', 'allow_session'])
        self.assertEqual([e['decision_source'] for e in approvals], ['user', 'user', 'session_grant'])
        self.assertTrue(all(e['allowed'] for e in approvals))
        for event in approvals:
            row = store.get_approval(event['approval_id'])
            self.assertEqual(row['status'], 'allowed')
            self.assertEqual(row['decision_source'], event['decision_source'])
        self.assertEqual(Path(self.tmp.name, 'a.txt').read_text(encoding='utf-8'), 'A')
        self.assertEqual(Path(self.tmp.name, 'b.txt').read_text(encoding='utf-8'), 'B')
        self.assertEqual(Path(self.tmp.name, 'c.txt').read_text(encoding='utf-8'), 'C')
        tools = events_of(state, 'tool')
        self.assertEqual([e['approval']['decision_source'] for e in tools], ['user', 'user', 'session_grant'])

    def test_denied_tool_has_no_side_effect_and_loop_continues(self):
        store = self.store()
        state = self._run([
            tool('write_file', {'path': 'denied.txt', 'content': 'nope'}, 'c1'),
            tool('list_dir', {'path': '.'}, 'c2'),
            {'type': 'final', 'answer': '继续完成'},
        ], store=store, approver=lambda request: 'deny')
        self.assertEqual(state.status, 'done')
        self.assertFalse(Path(self.tmp.name, 'denied.txt').exists())
        tools = events_of(state, 'tool')
        self.assertEqual(len(tools), 2)
        self.assertEqual(tools[0]['status'], 'rejected')
        self.assertEqual(tools[0]['result']['error'], 'APPROVAL_DENIED')
        self.assertEqual(tools[1]['status'], 'ok')
        approvals = events_of(state, 'approval')
        self.assertEqual(len(approvals), 1)
        self.assertEqual(approvals[0]['status'], 'denied')
        self.assertEqual(approvals[0]['error_code'], 'APPROVAL_DENIED')
        self.assertEqual(store.get_approval(approvals[0]['approval_id'])['decision'], 'deny')

    def test_auto_and_deny_approval_modes(self):
        auto_state = self._run([
            tool('bash', {'command': 'echo auto>auto.txt'}, 'c1'),
            {'type': 'final', 'answer': '自动完成'},
        ], approval_mode='auto')
        self.assertEqual(auto_state.status, 'done')
        auto_approval = events_of(auto_state, 'approval')[0]
        self.assertTrue(auto_approval['allowed'])
        self.assertEqual(auto_approval['decision_source'], 'policy_auto')
        auto_file = Path(self.tmp.name, 'auto.txt')
        self.assertTrue(auto_file.exists())
        self.assertEqual(auto_file.read_text(encoding='utf-8').strip(), 'auto')

        deny_state = self._run([
            tool('write_file', {'path': 'deny.txt', 'content': 'x'}, 'c1'),
            {'type': 'final', 'answer': '被拒绝'},
        ], approval_mode='deny')
        self.assertEqual(deny_state.status, 'done')
        self.assertFalse(Path(self.tmp.name, 'deny.txt').exists())
        deny_approval = events_of(deny_state, 'approval')[0]
        self.assertFalse(deny_approval['allowed'])
        self.assertEqual(deny_approval['decision_source'], 'policy_deny')
        self.assertEqual(events_of(deny_state, 'tool')[0]['result']['error'], 'APPROVAL_DENIED')

    def test_scope_is_checked_before_approval(self):
        seen = []

        def approver(request):
            seen.append(request)
            return 'allow_once'

        escaped_name = 'scope_escape_' + str(os.getpid()) + '_' + str(time.time_ns()) + '.txt'
        escaped_path = Path(self.tmp.name).resolve().parent / escaped_name
        state = self._run([
            tool('write_file', {'path': '../' + escaped_name, 'content': 'escape'}, 'c1'),
            tool('write_file', {'path': 'ok.txt', 'content': 'ok'}, 'c2'),
            {'type': 'final', 'answer': '完成'},
        ], approver=approver)
        self.assertFalse(escaped_path.exists())
        self.assertTrue(Path(self.tmp.name, 'ok.txt').exists())
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0]['params_summary']['path'], 'ok.txt')
        tools = events_of(state, 'tool')
        self.assertEqual(tools[0]['status'], 'error')
        self.assertEqual(tools[0]['result']['error'], 'FORBIDDEN')
        self.assertNotIn('approval', tools[0])
        self.assertEqual(len(events_of(state, 'approval')), 1)

    def test_idempotency_replays_bash_and_write_without_duplicate_side_effects(self):
        store = self.store()
        state = self._run([
            tool('bash', {'command': 'echo x>>counter.txt', 'idempotency_key': 'job-bash-1'}, 'c1'),
            tool('bash', {'command': 'echo x>>counter.txt', 'idempotency_key': 'job-bash-1'}, 'c2'),
            tool('write_file', {'path': 'out.txt', 'content': 'hello', 'idempotency_key': 'job-write-1'}, 'c3'),
            tool('write_file', {'path': 'out.txt', 'content': 'hello', 'idempotency_key': 'job-write-1'}, 'c4'),
            {'type': 'final', 'answer': '完成'},
        ], store=store, approval_mode='auto', run_id='run_replay_test')
        self.assertEqual(state.status, 'done')
        self.assertEqual(Path(self.tmp.name, 'counter.txt').read_text(encoding='utf-8').strip(), 'x')
        self.assertEqual(Path(self.tmp.name, 'out.txt').read_text(encoding='utf-8'), 'hello')
        tools = events_of(state, 'tool')
        self.assertEqual(len(tools), 4)
        self.assertFalse(tools[0]['result'].get('replayed', False))
        self.assertTrue(tools[1]['result']['replayed'])
        self.assertEqual(tools[1]['result']['original_result_id'], tools[0]['result_id'])
        self.assertTrue(tools[1]['idempotency']['replayed'])
        self.assertEqual(tools[1]['idempotency']['replay_count'], 1)
        self.assertTrue(tools[3]['result']['replayed'])
        self.assertEqual(tools[3]['result']['original_result_id'], tools[2]['result_id'])
        self.assertEqual(len(events_of(state, 'approval')), 2)
        bash_key = derive_idempotency_key('run_replay_test', 'bash', 'c1', {'idempotency_key': 'job-bash-1'})
        write_key = derive_idempotency_key('run_replay_test', 'write_file', 'c3', {'idempotency_key': 'job-write-1'})
        self.assertEqual(store.get_idempotency(bash_key)['replay_count'], 1)
        self.assertEqual(store.get_idempotency(write_key)['replay_count'], 1)

    def test_idempotency_conflict_rejects_changed_arguments(self):
        store = self.store()
        state = self._run([
            tool('write_file', {'path': 'conflict.txt', 'content': 'one', 'idempotency_key': 'job-conflict'}, 'c1'),
            tool('write_file', {'path': 'conflict.txt', 'content': 'two', 'idempotency_key': 'job-conflict'}, 'c2'),
            {'type': 'final', 'answer': '完成'},
        ], store=store, approval_mode='auto', run_id='run_conflict_test')
        self.assertEqual(state.status, 'done')
        self.assertEqual(Path(self.tmp.name, 'conflict.txt').read_text(encoding='utf-8'), 'one')
        tools = events_of(state, 'tool')
        self.assertEqual(len(tools), 2)
        self.assertEqual(tools[1]['status'], 'error')
        self.assertEqual(tools[1]['result']['error'], 'IDEMPOTENCY_CONFLICT')
        self.assertFalse(tools[1]['result']['retryable'])
        self.assertTrue(tools[1]['idempotency']['conflict'])
        self.assertEqual(len(events_of(state, 'approval')), 1)

    def test_loop_approval_timeout_rejects_and_writes_nothing(self):
        started = time.perf_counter()
        state = self._run([
            tool('write_file', {'path': 'timeout.txt', 'content': 'x'}, 'c1'),
            {'type': 'final', 'answer': '超时完成'},
        ], approver=lambda request: (time.sleep(1.2), 'allow_once')[1], approval_timeout_seconds=1)
        elapsed = time.perf_counter() - started
        self.assertLess(elapsed, 1.8)
        self.assertEqual(state.status, 'done')
        self.assertFalse(Path(self.tmp.name, 'timeout.txt').exists())
        approval = events_of(state, 'approval')[0]
        self.assertEqual(approval['decision_source'], 'timeout')
        self.assertEqual(approval['error_code'], 'APPROVAL_TIMEOUT')
        tool_event = events_of(state, 'tool')[0]
        self.assertEqual(tool_event['result']['error'], 'APPROVAL_TIMEOUT')
        self.assertEqual(tool_event['status'], 'rejected')

    def test_trace_contains_approval_event_and_tool_link(self):
        trace_path = Path(self.tmp.name, 'trace.jsonl')
        store = self.store()
        state = self._run([
            tool('write_file', {'path': 'traced.txt', 'content': 'trace'}, 'c1'),
            {'type': 'final', 'answer': '完成'},
        ], store=store, approver=lambda request: 'allow_once', trace_path=trace_path)
        self.assertEqual(state.status, 'done')
        events = [json.loads(line) for line in trace_path.read_text(encoding='utf-8').splitlines() if line.strip()]
        by_type = {}
        for event in events:
            by_type.setdefault(event['type'], []).append(event)
        self.assertEqual(by_type['context'][0]['context']['approval_policy']['mode'], 'ask')
        self.assertEqual(len(by_type['approval']), 1)
        approval = by_type['approval'][0]
        tool_event = by_type['tool'][0]
        self.assertRegex(approval['approval_id'], APPROVAL_ID_PATTERN)
        self.assertEqual(approval['status'], 'allowed')
        self.assertEqual(approval['tool'], 'write_file')
        self.assertEqual(approval['params_summary']['path'], 'traced.txt')
        self.assertEqual(approval['params_summary']['content_chars'], 5)
        self.assertEqual(tool_event['approval']['approval_id'], approval['approval_id'])
        self.assertEqual(store.get_approval(approval['approval_id'])['status'], 'allowed')

    def test_concurrent_same_key_executes_only_once(self):
        store = BlockingClaimStore(config.artifact_db_path())
        results = {}

        def worker():
            results['first'] = self._run([
                tool('bash', {'command': 'echo x>>race.txt', 'idempotency_key': 'race-1'}, 'c1'),
                {'type': 'final', 'answer': '完成'},
            ], store=store, approval_mode='auto', run_id='run_race_a')

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        self.assertTrue(store.claimed_event.wait(3), '首个幂等占位未建立')

        second = self._run([
            tool('bash', {'command': 'echo x>>race.txt', 'idempotency_key': 'race-1'}, 'c1'),
            {'type': 'final', 'answer': '完成'},
        ], store=ArtifactStore(config.artifact_db_path()), approval_mode='auto', run_id='run_race_b')
        second_tool = events_of(second, 'tool')[0]
        self.assertEqual(second_tool['status'], 'error')
        self.assertEqual(second_tool['result']['error'], 'IDEMPOTENCY_IN_PROGRESS')
        self.assertTrue(second_tool['result']['retryable'])
        self.assertFalse(Path(self.tmp.name, 'race.txt').exists())

        store.release_event.set()
        thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        first = results['first']
        self.assertEqual(events_of(first, 'tool')[0]['status'], 'ok')
        self.assertEqual(Path(self.tmp.name, 'race.txt').read_text(encoding='utf-8').strip(), 'x')
        key = derive_idempotency_key('run_race_a', 'bash', 'c1', {'idempotency_key': 'race-1'})
        self.assertEqual(store.get_idempotency(key)['state'], 'completed')

        third = self._run([
            tool('bash', {'command': 'echo x>>race.txt', 'idempotency_key': 'race-1'}, 'c1'),
            {'type': 'final', 'answer': '完成'},
        ], store=ArtifactStore(config.artifact_db_path()), approval_mode='auto', run_id='run_race_c')
        third_tool = events_of(third, 'tool')[0]
        self.assertTrue(third_tool['result']['replayed'])
        self.assertEqual(third_tool['result']['original_result_id'], events_of(first, 'tool')[0]['result_id'])
        self.assertEqual(Path(self.tmp.name, 'race.txt').read_text(encoding='utf-8').strip(), 'x')

    def test_approval_persist_failure_is_fail_closed_and_releasable(self):
        store = self.store()
        tool_decision = tool('write_file', {'path': 'persist.txt', 'content': 'x', 'idempotency_key': 'persist-1'}, 'c1')
        with mock.patch.object(store, 'save_approval', side_effect=sqlite3.OperationalError('disk full')):
            state = self._run([tool_decision, {'type': 'final', 'answer': '完成'}], store=store, approval_mode='auto', run_id='run_persist_a')
        self.assertFalse(Path(self.tmp.name, 'persist.txt').exists())
        tool_event = events_of(state, 'tool')[0]
        self.assertEqual(tool_event['status'], 'error')
        self.assertEqual(tool_event['result']['error'], 'APPROVAL_PERSIST_FAILED')
        self.assertTrue(tool_event['result']['retryable'])
        approval_event = events_of(state, 'approval')[0]
        self.assertEqual(approval_event['error_code'], 'APPROVAL_PERSIST_FAILED')
        self.assertFalse(approval_event['allowed'])
        key = derive_idempotency_key('run_persist_a', 'write_file', 'c1', {'idempotency_key': 'persist-1'})
        self.assertIsNone(store.get_idempotency(key))

        retry = self._run([tool_decision, {'type': 'final', 'answer': '完成'}], store=store, approval_mode='auto', run_id='run_persist_b')
        self.assertEqual(events_of(retry, 'tool')[0]['status'], 'ok')
        self.assertEqual(Path(self.tmp.name, 'persist.txt').read_text(encoding='utf-8'), 'x')

    def test_claim_store_error_blocks_before_approval_or_execution(self):
        store = self.store()
        with mock.patch.object(store, 'claim_idempotency', side_effect=sqlite3.OperationalError('database is locked')):
            state = self._run([
                tool('write_file', {'path': 'locked.txt', 'content': 'x'}, 'c1'),
                {'type': 'final', 'answer': '完成'},
            ], store=store, approval_mode='auto')
        self.assertFalse(Path(self.tmp.name, 'locked.txt').exists())
        self.assertEqual(events_of(state, 'approval'), [])
        tool_event = events_of(state, 'tool')[0]
        self.assertEqual(tool_event['status'], 'error')
        self.assertEqual(tool_event['result']['error'], 'IDEMPOTENCY_STORE_ERROR')
        self.assertTrue(tool_event['result']['retryable'])

    def test_post_execution_persist_failure_marks_unknown_and_blocks_retry(self):
        store = self.store()
        command_args = {'command': 'echo x>>post.txt', 'idempotency_key': 'post-1'}
        with mock.patch.object(store, 'complete_idempotency', side_effect=sqlite3.OperationalError('disk full')):
            first = self._run([
                tool('bash', command_args, 'c1'),
                {'type': 'final', 'answer': '完成'},
            ], store=store, approval_mode='auto', run_id='run_post_a')
        self.assertEqual(Path(self.tmp.name, 'post.txt').read_text(encoding='utf-8').strip(), 'x')
        first_tool = events_of(first, 'tool')[0]
        self.assertEqual(first_tool['status'], 'error')
        self.assertEqual(first_tool['result']['error'], 'IDEMPOTENCY_UNCERTAIN')
        self.assertFalse(first_tool['result']['retryable'])
        self.assertTrue(first_tool['result']['executed'])
        self.assertEqual(first_tool['result']['original_result_id'], first_tool['result_id'])
        self.assertTrue(first_tool['idempotency']['uncertain'])
        self.assertTrue(first_tool['idempotency']['unknown_persisted'])
        key = derive_idempotency_key('run_post_a', 'bash', 'c1', command_args)
        row = store.get_idempotency(key)
        self.assertEqual(row['state'], 'unknown')
        self.assertEqual(row['state_detail'], 'result_persist_failed')

        second = self._run([
            tool('bash', command_args, 'c1'),
            {'type': 'final', 'answer': '完成'},
        ], store=store, approval_mode='auto', run_id='run_post_b')
        second_tool = events_of(second, 'tool')[0]
        self.assertEqual(second_tool['status'], 'error')
        self.assertEqual(second_tool['result']['error'], 'IDEMPOTENCY_UNCERTAIN')
        self.assertFalse(second_tool['result']['retryable'])
        self.assertEqual(Path(self.tmp.name, 'post.txt').read_text(encoding='utf-8').strip(), 'x')
        self.assertEqual(events_of(second, 'approval'), [])

    def test_denied_same_key_can_be_reapproved(self):
        seen = []

        def approver(request):
            seen.append(request['approval_id'])
            return 'deny' if len(seen) == 1 else 'allow_once'

        store = self.store()
        state = self._run([
            tool('write_file', {'path': 'reask.txt', 'content': 'ok', 'idempotency_key': 'reask-1'}, 'c1'),
            tool('write_file', {'path': 'reask.txt', 'content': 'ok', 'idempotency_key': 'reask-1'}, 'c2'),
            {'type': 'final', 'answer': '完成'},
        ], store=store, approver=approver, run_id='run_reask')
        self.assertEqual(len(seen), 2)
        tools = events_of(state, 'tool')
        self.assertEqual(tools[0]['status'], 'rejected')
        self.assertEqual(tools[0]['result']['error'], 'APPROVAL_DENIED')
        self.assertEqual(tools[1]['status'], 'ok')
        self.assertEqual(Path(self.tmp.name, 'reask.txt').read_text(encoding='utf-8'), 'ok')
        key = derive_idempotency_key('run_reask', 'write_file', 'c1', {'idempotency_key': 'reask-1'})
        self.assertEqual(store.get_idempotency(key)['state'], 'completed')
        approvals = [store.get_approval(approval_id) for approval_id in seen]
        self.assertEqual([row['status'] for row in approvals], ['denied', 'allowed'])
        self.assertEqual(approvals[1]['result_id'], tools[1]['result_id'])

    def test_approval_ledger_links_result_and_uses_real_timestamps(self):
        def slow_approver(request):
            time.sleep(0.02)
            return 'allow_once'

        store = self.store()
        state = self._run([
            tool('write_file', {'path': 'time.txt', 'content': 'x'}, 'c1'),
            {'type': 'final', 'answer': '完成'},
        ], store=store, approver=slow_approver, run_id='run_time')
        approval = events_of(state, 'approval')[0]
        tool_event = events_of(state, 'tool')[0]
        row = store.get_approval(approval['approval_id'])
        self.assertEqual(row['result_id'], tool_event['result_id'])
        self.assertEqual(store.get_approval_by_result_id(tool_event['result_id'])['approval_id'], approval['approval_id'])
        self.assertLess(row['created_at'], row['decided_at'])


class WebApprovalTests(GovernanceEnvTestCase):
    def setUp(self):
        super().setUp()
        self.plans = []
        self.server = make_server('127.0.0.1', 0, model_factory=self._factory, write_trace=False)
        self.base = 'http://127.0.0.1:' + str(self.server.server_address[1])
        self.server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.server_thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.server_thread.join(timeout=3)
        super().tearDown()

    def _factory(self, cfg):
        return ScriptedModel(self.plans.pop(0))

    def _request(self, path, payload=None):
        data = None if payload is None else json.dumps(payload).encode('utf-8')
        headers = {'Content-Type': 'application/json'} if data is not None else {}
        req = urllib.request.Request(self.base + path, data=data, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=15) as res:
                return res.status, res.headers.get('Content-Type', ''), res.read().decode('utf-8')
        except urllib.error.HTTPError as exc:
            return exc.code, exc.headers.get('Content-Type', ''), exc.read().decode('utf-8')

    def _start_chat(self, payload):
        result = {}

        def worker():
            try:
                result['response'] = self._request('/api/chat', payload)
            except BaseException as exc:
                result['error'] = exc

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        return thread, result

    def _wait_pending(self, expected=1, timeout=5):
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            try:
                status, _, body = self._request('/api/approvals')
                data = json.loads(body)
                last = data
                if status == 200 and len(data.get('pending', [])) >= expected:
                    return data['pending']
            except Exception as exc:
                last = str(exc)
            time.sleep(0.03)
        self.fail('等待待审批请求超时：' + repr(last))

    def _finish_chat(self, thread, result):
        thread.join(timeout=10)
        self.assertFalse(thread.is_alive(), '聊天请求未结束')
        self.assertNotIn('error', result)
        return result['response']

    def test_config_exposes_approval_policy(self):
        status, content_type, body = self._request('/api/config')
        self.assertEqual(status, 200)
        self.assertIn('application/json', content_type)
        data = json.loads(body)
        self.assertEqual(data['approval_mode'], 'ask')
        self.assertEqual(data['approval_modes'], ['ask', 'auto', 'deny'])
        self.assertEqual(data['approval_timeout_seconds'], 300)

    def test_web_allow_session_end_to_end_and_duplicate_decision(self):
        self.plans.append([
            tool('write_file', {'path': 'web_a.txt', 'content': 'A'}, 'c1'),
            tool('write_file', {'path': 'web_b.txt', 'content': 'B'}, 'c2'),
            {'type': 'final', 'answer': '网页写入完成'},
        ])
        thread, result = self._start_chat({'message': '网页写两个文件', 'history': []})
        pending = self._wait_pending(1)
        self.assertEqual(len(pending), 1)
        request = pending[0]
        self.assertEqual(request['tool'], 'write_file')
        self.assertEqual(request['params_summary']['path'], 'web_a.txt')
        self.assertEqual(request['params_summary']['content_chars'], 1)
        self.assertRegex(request['approval_id'], APPROVAL_ID_PATTERN)
        status, _, body = self._request('/api/approvals/' + request['approval_id'], {'decision': 'allow_session'})
        self.assertEqual(status, 200)
        decision = json.loads(body)
        self.assertTrue(decision['ok'])
        self.assertEqual(decision['decision'], 'allow_session')
        status, _, body = self._finish_chat(thread, result)
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data['status'], 'done')
        self.assertEqual(data['answer'], '网页写入完成')
        self.assertEqual(data['approval_mode'], 'ask')
        approvals = [e for e in data['events'] if e.get('type') == 'approval']
        self.assertEqual(len(approvals), 2)
        self.assertEqual([e['decision_source'] for e in approvals], ['user', 'session_grant'])
        self.assertTrue(all(e['allowed'] for e in approvals))
        self.assertEqual(Path(self.tmp.name, 'web_a.txt').read_text(encoding='utf-8'), 'A')
        self.assertEqual(Path(self.tmp.name, 'web_b.txt').read_text(encoding='utf-8'), 'B')
        status, _, body = self._request('/api/approvals/' + request['approval_id'], {'decision': 'deny'})
        self.assertEqual(status, 200)
        duplicate = json.loads(body)
        self.assertTrue(duplicate['idempotent_replay'])
        self.assertEqual(duplicate['decision'], 'allow_session')
        status, _, body = self._request('/api/approvals')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['pending'], [])

    def test_web_deny_rejects_bash_without_side_effect(self):
        self.plans.append([
            tool('bash', {'command': 'echo denied>web_denied.txt'}, 'c1'),
            {'type': 'final', 'answer': '网页拒绝完成'},
        ])
        thread, result = self._start_chat({'message': '网页执行命令', 'history': []})
        pending = self._wait_pending(1)
        approval_id = pending[0]['approval_id']
        self.assertEqual(pending[0]['tool'], 'bash')
        status, _, body = self._request('/api/approvals/' + approval_id, {'decision': 'maybe'})
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)['error'], 'INVALID_DECISION')
        status, _, body = self._request('/api/approvals/' + approval_id, {'decision': 'deny'})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['decision'], 'deny')
        status, _, body = self._finish_chat(thread, result)
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data['status'], 'done')
        self.assertFalse(Path(self.tmp.name, 'web_denied.txt').exists())
        approval = [e for e in data['events'] if e.get('type') == 'approval'][0]
        self.assertFalse(approval['allowed'])
        self.assertEqual(approval['decision_source'], 'user')
        self.assertEqual(approval['error_code'], 'APPROVAL_DENIED')
        tool_event = [e for e in data['events'] if e.get('type') == 'tool'][0]
        self.assertEqual(tool_event['status'], 'rejected')
        self.assertEqual(tool_event['result']['error'], 'APPROVAL_DENIED')

    def test_web_timeout_returns_approval_timeout_and_clears_pending(self):
        os.environ['APPROVAL_TIMEOUT_SECONDS'] = '1'
        self.plans.append([
            tool('write_file', {'path': 'web_timeout.txt', 'content': 'x'}, 'c1'),
            {'type': 'final', 'answer': '超时后继续'},
        ])
        thread, result = self._start_chat({'message': '网页审批超时', 'history': []})
        pending = self._wait_pending(1)
        approval_id = pending[0]['approval_id']
        started = time.perf_counter()
        status, _, body = self._finish_chat(thread, result)
        elapsed = time.perf_counter() - started
        self.assertLess(elapsed, 4)
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data['status'], 'done')
        self.assertFalse(Path(self.tmp.name, 'web_timeout.txt').exists())
        approval = [e for e in data['events'] if e.get('type') == 'approval'][0]
        self.assertEqual(approval['decision_source'], 'timeout')
        self.assertEqual(approval['error_code'], 'APPROVAL_TIMEOUT')
        tool_event = [e for e in data['events'] if e.get('type') == 'tool'][0]
        self.assertEqual(tool_event['status'], 'rejected')
        self.assertEqual(tool_event['result']['error'], 'APPROVAL_TIMEOUT')
        status, _, body = self._request('/api/approvals')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['pending'], [])
        status, _, body = self._request('/api/approvals/' + approval_id, {'decision': 'allow_once'})
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(body)['error'], 'NOT_FOUND')

    def test_approval_api_errors_and_empty_pending(self):
        status, _, body = self._request('/api/approvals')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {'pending': []})
        status, _, body = self._request('/api/approvals/appr_bad', {'decision': 'allow_once'})
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)['error'], 'INVALID_APPROVAL_ID')
        status, _, body = self._request('/api/approvals/appr_000000000000', {'decision': 'allow_once'})
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(body)['error'], 'NOT_FOUND')


class CliApproverTests(unittest.TestCase):
    def _approve(self, answer):
        request = {
            'tool': 'write_file',
            'params_summary': {'path': 'cli.txt', 'content_chars': 5},
            'reason': 'CLI 测试',
        }
        with mock.patch('builtins.input', return_value=answer) as mocked_input, \
                mock.patch('builtins.print') as mocked_print:
            decision = _cli_approver(request)
        return decision, mocked_input.call_args_list, mocked_print.call_args_list

    def test_cli_yes_always_and_default_deny(self):
        for answer, expected in (
            ('y', 'allow_once'),
            ('Y', 'allow_once'),
            ('yes', 'allow_once'),
            ('a', 'allow_session'),
            ('always', 'allow_session'),
            ('n', 'deny'),
            ('', 'deny'),
            ('other', 'deny'),
        ):
            with self.subTest(answer=answer):
                decision, input_calls, print_calls = self._approve(answer)
                self.assertEqual(decision, expected)
                self.assertEqual(len(input_calls), 1)
                printed = '\n'.join(str(call.args[0]) for call in print_calls if call.args)
                self.assertIn('[审批]', printed)
                self.assertIn('write_file', printed)
                self.assertIn('cli.txt', printed)

    def test_cli_eof_and_keyboard_interrupt_deny(self):
        request = {'tool': 'bash', 'params_summary': {'command': 'echo hi', 'timeout_sec': 10}}
        for exc in (EOFError, KeyboardInterrupt):
            with self.subTest(exc=exc.__name__):
                with mock.patch('builtins.input', side_effect=exc), mock.patch('builtins.print'):
                    self.assertEqual(_cli_approver(request), 'deny')


if __name__ == '__main__':
    unittest.main()
