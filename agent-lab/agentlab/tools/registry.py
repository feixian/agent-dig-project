'''工具注册表：TOOLS 是给模型看的声明，TOOL_SCHEMAS 是校验白名单，TOOL_FUNCS 是无状态工具实现。'''

from __future__ import annotations

from . import builtin

REASON_PROPERTY = {
    'type': 'string',
    'description': '一句话说明为什么调用该工具（用途 / 想确认什么），用于过程追踪',
}

TOOLS = [
    {
        'type': 'function',
        'function': {
            'name': 'read_file',
            'description': '读取工作区内文本文件。默认最多返回 120 行 / 4096 字符，超出会截断并返回 next_start_line；可用 start_line / end_line 分段读取。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'path': {'type': 'string', 'description': '相对工作区的文件路径，例如 README.md'},
                    'start_line': {'type': 'integer', 'minimum': 1, 'description': '起始行号（从 1 开始，默认 1）'},
                    'end_line': {'type': 'integer', 'minimum': 1, 'description': '结束行号（含，默认自动截断到 120 行 / 4096 字符）'},
                    'reason': REASON_PROPERTY,
                },
                'required': ['path', 'reason'],
                'additionalProperties': False,
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'write_file',
            'description': '把内容写入工作区内的文件（覆盖写；父目录不存在会自动创建）。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'path': {'type': 'string', 'description': '相对工作区的文件路径'},
                    'content': {'type': 'string', 'description': '要写入的完整文本'},
                    'idempotency_key': {'type': 'string', 'pattern': '^[A-Za-z0-9._:-]{1,64}$', 'description': '可选：本次写调用的幂等键；同一键重复提交不会再次执行副作用'},
                    'reason': REASON_PROPERTY,
                },
                'required': ['path', 'content', 'reason'],
                'additionalProperties': False,
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'list_dir',
            'description': '列出工作区内的目录项（目录名以 / 结尾，最多 100 项）。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'path': {'type': 'string', 'description': '相对工作区的目录路径，默认 .'},
                    'reason': REASON_PROPERTY,
                },
                'required': ['reason'],
                'additionalProperties': False,
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'bash',
            'description': '在工作区根目录执行一条 shell 命令（Windows 下为 cmd，其他系统为 sh），返回 returncode 与非空的 stdout / stderr（超长时保留开头与结尾）。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'command': {'type': 'string', 'description': '要执行的命令'},
                    'timeout_sec': {'type': 'integer', 'minimum': 1, 'maximum': 20, 'description': '超时秒数，默认 10，最大 20'},
                    'idempotency_key': {'type': 'string', 'pattern': '^[A-Za-z0-9._:-]{1,64}$', 'description': '可选：本次执行调用的幂等键；同一键重复提交不会再次执行副作用'},
                    'reason': REASON_PROPERTY,
                },
                'required': ['command', 'reason'],
                'additionalProperties': False,
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'read_tool_result',
            'description': '按 result_id 回读被压缩的历史工具结果原文（按字符偏移分页；默认 4096 字符，单次最多 8192）。当工具结果标记 compacted=true 或需要完整细节时使用。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'result_id': {
                        'type': 'string',
                        'pattern': '^res_[0-9a-f]{12}$',
                        'description': '工具结果 ID，格式为 res_ + 12 位小写十六进制',
                    },
                    'start': {'type': 'integer', 'minimum': 0, 'description': '起始字符偏移（从 0 开始，默认 0）'},
                    'end': {'type': 'integer', 'minimum': 1, 'description': '结束字符偏移（不含；默认 start+4096，单次跨度最大 8192）'},
                    'reason': REASON_PROPERTY,
                },
                'required': ['result_id', 'reason'],
                'additionalProperties': False,
            },
        },
    },
]

TOOL_FUNCS = {
    'read_file': builtin.read_file,
    'write_file': builtin.write_file,
    'list_dir': builtin.list_dir,
    'bash': builtin.bash,
}

TOOL_SCHEMAS = {item['function']['name']: item['function']['parameters'] for item in TOOLS}

