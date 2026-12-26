"""V27: read-only local application QA readiness. No network access or secrets.

This is a PRE-DEPLOYMENT DIAGNOSTIC, not a security certification, not proof
of successful external integrations, and not proof of visual browser testing.
"""
from __future__ import annotations

import importlib.util
import re
import shutil
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

from . import integration_readiness


class _Markup(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.elements: list[tuple[str, dict[str, str | None]]] = []
        self.labeled_ids: set[str] = set()
        self._label_depth = 0

    def handle_starttag(self, tag, attrs):
        props = dict(attrs)
        self.elements.append((tag, props))
        if tag == 'label':
            self._label_depth += 1
        elif self._label_depth and tag in ('input', 'select', 'textarea') and props.get('id'):
            self.labeled_ids.add(props['id'])

    def handle_endtag(self, tag):
        if tag == 'label' and self._label_depth:
            self._label_depth -= 1


def inspect_ui(static_dir: Path | str | None = None) -> dict:
    """Perform a conservative static frontend QA audit without executing JS."""
    base = Path(static_dir) if static_dir is not None else Path(__file__).parent / 'static'
    issues = []
    try:
        html = (base / 'index.html').read_text(encoding='utf-8')
        css = (base / 'ui.css').read_text(encoding='utf-8')
        js = (base / 'ui.js').read_text(encoding='utf-8')
    except (OSError, UnicodeError):
        return {'status':'failed', 'checks_passed':0, 'checks_total':0,
                'issues':['Missing or unreadable frontend asset'], 'browser_visual_tested': False}

    p = _Markup()
    try:
        p.feed(html)
        p.close()
    except ValueError:
        issues.append('Invalid HTML parsing')

    elements = p.elements
    ids = [attrs['id'] for _, attrs in elements if attrs.get('id')]
    duplicates = [value for value, count in Counter(ids).items() if count > 1]
    nav = [attrs.get('data-view') for tag, attrs in elements
           if tag == 'button' and 'nav-btn' in (attrs.get('class') or '').split()]
    views = [attrs.get('id') for _, attrs in elements
             if 'view' in (attrs.get('class') or '').split()]
    input_labels = {attrs.get('for') for tag, attrs in elements if tag == 'label'}

    checks = {
        'unique_ids': not duplicates,
        'module_navigation_matches_views': (bool(nav) and len(nav) == len(set(nav)) and sorted(nav) == sorted(views)),
        'private_auth_form_present': 'auth-form' in ids and 'workspace' in ids,
        'mobile_navigation_controls': all(x in ids for x in ('nav-open','nav-close','nav-backdrop','app-sidebar')),
        'keyboard_accessibility': ('skip-link' in html and 'focus-visible' in css and 'prefers-reduced-motion' in css),
        'responsive_styles': ('@media(max-width:760px)' in css and 'max-width:100%' in css),
        'local_assets_only': not re.search(r'<(?:script|link)\b[^>]*(?:src|href)\s*=\s*["\']https?://',html,re.I),
        'no_inline_script_handlers': not any(re.match(r'on[a-z]+$', key or '',re.I)
                                             for _, attrs in elements for key in attrs),
        'no_eval_code': not re.search(r'\beval\s*\(',js),
        'csrf_control': 'X-CSRF-Token' in js,
        'same_origin_fetch': "credentials:'same-origin'" in js,
        'security_report_present': 'security-health-status' in ids,
        'id_bound_labels': all((not attrs.get('id')) or attrs.get('id') in input_labels or attrs.get('id') in p.labeled_ids or bool(attrs.get('aria-label'))
                               for tag,attrs in elements if tag in ('input','select','textarea') and attrs.get('id')),
    }
    for key, ok in checks.items():
        if not ok:
            issues.append(key.replace('_', ' '))
    return {'status':'passed' if all(checks.values()) else 'needs_review',
            'checks_passed':sum(checks.values()), 'checks_total':len(checks),
            'module_count':len(views), 'issues':issues,
            'browser_visual_tested':False,
            'note':'Static checks do not verify actual browser rendering, mobile usability, or assistive technology.'}


def inspect_runtime(env=None, static_dir=None) -> dict:
    """Expose non-secret dependency and connection readiness information only."""
    ui = inspect_ui(static_dir)
    dependencies = {
        'ffmpeg_available': bool(shutil.which('ffmpeg')),
        'ffprobe_available': bool(shutil.which('ffprobe')),
        'pillow_available': importlib.util.find_spec('PIL') is not None,
        'faster_whisper_available': importlib.util.find_spec('faster_whisper') is not None,
        'argos_translate_available': importlib.util.find_spec('argostranslate') is not None,
        'playwright_available': importlib.util.find_spec('playwright') is not None,
    }
    providers = integration_readiness.inspect(env)
    return {
        'version': 'V27', 'mode': 'READ_ONLY', 'external_actions_performed': False,
        'production_ready': False, 'live_integrations_verified': 0,
        'ui': ui, 'runtime_capabilities': dependencies,
        'provider_summary': {
            'configured_unverified': sum(v['status'] == 'configured_unverified' for v in providers['providers'].values()),
            'not_configured': sum(v['status'] == 'not_configured' for v in providers['providers'].values()),
            'manual_only': sum(v['status'] == 'manual_only' for v in providers['providers'].values()),
            'not_implemented': sum(v['status'] == 'not_implemented' for v in providers['providers'].values()),
        },
        'next_actions':[
            'Run browser_qa_v27.py in an environment with a working Chromium installation.',
            'Use authorized platform accounts for external API integration testing.',
            'Perform isolated original-repository staging before any upstream merge.',
            'Verify container deployment, backups, TLS and production security separately.',
        ],
    }


def main(argv=None):
    import argparse
    import json
    argparse.ArgumentParser(description='ALTRON read-only V27 local QA diagnostics').parse_args(argv)
    print(json.dumps(inspect_runtime(),indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
