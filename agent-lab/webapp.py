'''Web 入口：python agent-lab/webapp.py → 浏览器对话界面。'''

from __future__ import annotations

import argparse
import json
import sys
import traceback
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from agentlab import config
from agentlab.llm.openai_compat import ModelError, OpenAIModel
from agentlab.loop import run

INDEX_HTML = HERE / 'agentlab' / 'web' / 'index.html'
MAX_BODY_BYTES = 1024 * 1024
MAX_HISTORY_ITEMS = 400


def build_model(cfg):
    return OpenAIModel(api_key=cfg.api_key, base_url=cfg.base_url, model=cfg.model)


def _trace_path(cfg):
    cfg.trace_dir.mkdir(parents=True, exist_ok=True)
    return cfg.trace_dir / ('web-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '.jsonl')


class AgentHandler(BaseHTTPRequestHandler):
    server_version = 'AgentLab/0.2'

    def log_message(self, fmt, *args):
        sys.stderr.write('[web] ' + (fmt % args) + '\n')

    def _send(self, status, body, content_type):
        data = body if isinstance(body, bytes) else body.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def _json(self, status, payload):
        self._send(status, json.dumps(payload, ensure_ascii=False), 'application/json; charset=utf-8')

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ('/', '/index.html'):
            try:
                html = INDEX_HTML.read_text(encoding='utf-8')
            except OSError as exc:
                self._json(500, {'error': '页面文件读取失败：' + str(exc)})
                return
            self._send(200, html, 'text/html; charset=utf-8')
            return
        if path == '/api/health':
            self._json(200, {'ok': True})
            return
        if path == '/api/config':
            try:
                cfg = config.load_config()
            except config.ConfigError as exc:
                self._json(200, {
                    'model': None,
                    'max_steps': config.DEFAULT_MAX_STEPS,
                    'min_steps': config.MIN_STEP_BUDGET,
                    'max_steps_limit': config.MAX_STEP_BUDGET,
                    'error': str(exc),
                })
                return
            self._json(200, {
                'model': cfg.model,
                'max_steps': cfg.max_steps,
                'min_steps': config.MIN_STEP_BUDGET,
                'max_steps_limit': config.MAX_STEP_BUDGET,
            })
            return
        self._json(404, {'error': 'NOT_FOUND'})

    def do_POST(self):
        path = urlparse(self.path).path
        if path != '/api/chat':
            self._json(404, {'error': 'NOT_FOUND'})
            return
        try:
            length = int(self.headers.get('Content-Length') or '0')
        except ValueError:
            self._json(400, {'error': 'INVALID_CONTENT_LENGTH'})
            return
        if length <= 0 or length > MAX_BODY_BYTES:
            self._json(413 if length > MAX_BODY_BYTES else 400, {'error': '请求体为空或过大'})
            return
        try:
            payload = json.loads(self.rfile.read(length).decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._json(400, {'error': '请求体不是合法 JSON'})
            return
        if not isinstance(payload, dict):
            self._json(400, {'error': '请求体必须是 JSON 对象'})
            return
        message = payload.get('message')
        if not isinstance(message, str) or not message.strip():
            self._json(400, {'error': 'message 不能为空'})
            return
        history = payload.get('history') or []
        if not isinstance(history, list) or not all(isinstance(item, dict) for item in history):
            self._json(400, {'error': 'history 必须是消息对象数组'})
            return
        if len(history) > MAX_HISTORY_ITEMS:
            history = history[-MAX_HISTORY_ITEMS:]

        requested_max = None
        raw_max = payload.get('max_steps')
        if raw_max is not None:
            if isinstance(raw_max, bool):
                self._json(400, {'error': 'max_steps 必须是 ' + str(config.MIN_STEP_BUDGET) + '-' + str(config.MAX_STEP_BUDGET) + ' 的整数'})
                return
            try:
                requested_max = int(raw_max)
                if isinstance(raw_max, float) and raw_max != requested_max:
                    raise ValueError
            except (TypeError, ValueError):
                self._json(400, {'error': 'max_steps 必须是 ' + str(config.MIN_STEP_BUDGET) + '-' + str(config.MAX_STEP_BUDGET) + ' 的整数'})
                return
            if requested_max < config.MIN_STEP_BUDGET or requested_max > config.MAX_STEP_BUDGET:
                self._json(400, {'error': 'max_steps 必须在 ' + str(config.MIN_STEP_BUDGET) + '-' + str(config.MAX_STEP_BUDGET) + ' 之间'})
                return

        try:
            cfg = config.load_config()
            max_steps = requested_max if requested_max is not None else cfg.max_steps
            model = self.server.model_factory(cfg)
            trace_path = _trace_path(cfg) if self.server.write_trace else None
            state = run(message.strip(), model, max_steps=max_steps, history=history, trace_path=trace_path)
        except config.ConfigError as exc:
            self._json(400, {'error': '配置错误：' + str(exc)})
            return
        except ModelError as exc:
            self._json(502, {'error': '模型调用失败：' + str(exc)})
            return
        except Exception as exc:
            sys.stderr.write('[web] unexpected error: ' + traceback.format_exc() + '\n')
            self._json(500, {'error': '服务内部错误：' + str(exc)})
            return
        self._json(200, {
            'answer': state.answer,
            'status': state.status,
            'steps': state.steps,
            'max_steps': max_steps,
            'progress': state.progress,
            'events': state.events,
            'history': state.messages[1:],
            'summaries': state.summaries,
            'model': cfg.model,
        })


def make_server(host='127.0.0.1', port=8000, model_factory=None, write_trace=True):
    server = ThreadingHTTPServer((host, port), AgentHandler)
    server.model_factory = model_factory or build_model
    server.write_trace = write_trace
    return server


def main(argv=None):
    parser = argparse.ArgumentParser(description='Agent Lab 网页对话服务')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8000)
    args = parser.parse_args(argv)

    try:
        cfg = config.load_config()
    except config.ConfigError as exc:
        print('配置错误：' + str(exc))
        raise SystemExit(1)

    server = make_server(args.host, args.port)
    print('Agent Lab 网页对话已启动：http://' + args.host + ':' + str(server.server_address[1]))
    print('模型：' + cfg.model + '  端点：' + cfg.base_url + '  工作区：' + str(cfg.workspace_dir))
    print('按 Ctrl+C 停止。')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\n已停止。')
    finally:
        server.server_close()


if __name__ == '__main__':
    main()

