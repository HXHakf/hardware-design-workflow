"""Bind a PCB operation to the local Pro desktop window and its online configuration."""
import json
import os
from pathlib import Path
import subprocess


DEFAULT_CONFIG = Path.home() / 'Documents' / 'LCEDA-Pro' / 'config.json'


class Refused(ValueError):
    """An expected identity, observation or write precondition is missing."""


def require(condition, message):
    if not condition:
        raise Refused(message)


def assert_target(context, target):
    require(isinstance(context, dict), "missing live identity")
    for key in ("projectUuid", "documentUuid", "documentType"):
        require(context.get(key) == target[key], f"wrong target {key}: {context.get(key)}")


def assert_tab(context, capture):
    assert_target(context, capture)
    require(isinstance(capture.get("tabId"), str) and bool(capture["tabId"].strip())
            and context.get("tabId") == capture["tabId"], "PCB 标签页回执与目标不符")


def reloaded_tab(context, target):
    assert_target(context, target)
    tab = context.get("tabId")
    require(isinstance(tab, str) and tab.strip(), "重开回执缺少 PCB 标签页")
    return tab


def read_json(data):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, f"duplicate JSON key: {key}")
            result[key] = value
        return result

    def reject_nonfinite(token):
        raise Refused("non-finite JSON: " + token)

    return json.loads(data, object_pairs_hook=unique, parse_constant=reject_nonfinite)


def online_mode(config):
    # The desktop config contains unrelated account/environment settings. Retain only its mode.
    mode = read_json(config.read_bytes()).get('type')
    require(mode == 'ONLINE', '当前客户端配置不是全在线模式，请核对客户端实际配置文件')
    return mode


def check_desktop(desktop, board):
    target = board['capture']
    require(target.get('identityVerified') is True and target.get('documentType') == 'pcb'
            and all(isinstance(target.get(k), str) and target[k].strip() for k in
                    ('windowId', 'projectUuid', 'documentUuid', 'tabId')), '缺少已核实的 PCB 窗口或标签页')
    assert_target(desktop.get('context'), target)
    require(desktop.get('hostKind') == 'electron' and desktop.get('windowId') == target['windowId']
            and desktop['context'].get('tabId') == board['capture'].get('tabId'), '需要本机专业版中活动的目标 PCB')
    require(desktop.get('workMode') == 'ONLINE', '采集缺少本机全在线模式证据')
    return desktop


def desktop_target(board, config=DEFAULT_CONFIG, executable=None):
    result = subprocess.run([executable or os.environ.get('EASYEDA_BIN') or 'easyeda', 'health'],
                            capture_output=True, timeout=30, check=True)
    windows = read_json(result.stdout)['found']['raw']['windows']
    matches = [w for w in windows if w['windowId'] == board['capture']['windowId']]
    require(len(matches) == 1, '目标客户端窗口未连接')
    window = matches[0]
    return check_desktop({'hostKind': window['host']['kind'], 'windowId': window['windowId'],
                          'version': window['easyedaVersion'], 'workMode': online_mode(config),
                          'context': window['context']}, board)
