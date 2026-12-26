#!/usr/bin/env python3
"""Optional local Chromium visual smoke test for ALTRON V27.

Uses a TEMPORARY private SQLite database and locally generated admin credentials.
Does not touch the user's ALTRON profile, data, or external accounts. Requires
Playwright + a locally runnable Chromium. Screenshots contain dummy data only.

Run from repository root:
    pip install -r requirements-qa.txt
    python -m playwright install chromium
    python tools/browser_qa_v27.py --output ./qa_outputs
"""
from __future__ import annotations
import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def run(output: Path) -> dict:
    try:
        import httpx
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError('Install Playwright (requirements-qa.txt) before browser QA') from exc
    root = Path(__file__).resolve().parents[1]
    output = output.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    # Only generated, nonsensitive accounts are tested; never read real ALTRON_DATA_DIR.
    test_email = 'v27-qa@example.invalid'
    password = secrets.token_urlsafe(28)
    setup_token = secrets.token_urlsafe(48)
    port = _free_port()
    url = f'http://127.0.0.1:{port}'
    report = {'version': 'V27', 'visual_test_executed': False, 'external_actions_executed': False,
              'production_verified': False, 'checks': {}, 'issues': []}
    with tempfile.TemporaryDirectory(prefix='altron-v27-qa-') as data:
        env = os.environ.copy()
        env.update(ALTRON_DATA_DIR=data, ALTRON_SETUP_TOKEN=setup_token,
                   ALTRON_SECURE_COOKIES='0', ALTRON_WORKER_ENABLED='0')
        # Scrub provider credentials; local UI smoke tests never need them.
        for key in list(env):
            if key.startswith('ALTRON_') and any(p in key for p in ('TOKEN', 'API_KEY','ACCESS_KEY', 'SECRET')):
                if key != 'ALTRON_SETUP_TOKEN': env.pop(key, None)
        process = subprocess.Popen([
            sys.executable, '-m', 'uvicorn', 'altron_web.app:app', '--host', '127.0.0.1',
            '--port', str(port), '--no-access-log',
        ], cwd=root, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(80):
                if process.poll() is not None:
                    raise RuntimeError('Local QA server stopped unexpectedly')
                try:
                    if httpx.get(url+'/healthz', timeout=1).status_code == 200:
                        break
                except (httpx.HTTPError, OSError):
                    pass
                time.sleep(.15)
            else:
                raise RuntimeError('Local QA server did not become ready')
            with sync_playwright() as p:
                # If the sandbox blocks Chromium startup, this raises an error;
                # report must not claim visual tests passed.
                browser = p.chromium.launch(headless=True, timeout=12000)
                try:
                    for width,height,label in ((1366,900,'desktop'),(390,844,'mobile')):
                        page = browser.new_page(viewport={'width':width,'height':height}, device_scale_factor=1)
                        errors=[]
                        page.on('pageerror', lambda error:errors.append(type(error).__name__))
                        page.goto(url, wait_until='domcontentloaded', timeout=15000)
                        page.wait_for_selector('#auth-form', timeout=10000)
                        page.locator('[name=email]').fill(test_email)
                        page.locator('[name=password]').fill(password)
                        # First page initializes owner using setup token; second logs in.
                        if page.locator('#setup-token-wrap').is_visible():
                            page.locator('[name=setup_token]').fill(setup_token)
                        page.locator('#auth-submit').click()
                        page.wait_for_selector('#workspace:not([hidden])',timeout=10000)
                        page.screenshot(path=str(output/f'{label}.png'), full_page=True)
                        report['checks'][label+'_workspace'] = True
                        # UI must not create horizontal overflow at expected viewport.
                        scroll_width=page.evaluate('document.documentElement.scrollWidth')
                        report['checks'][label+'_no_horizontal_overflow'] = scroll_width <= width+1
                        if width < 700:
                            page.locator('#nav-open').click()
                            report['checks']['mobile_menu_opens'] = (page.locator('#nav-open').get_attribute('aria-expanded')=='true')
                        page.locator('button[data-view="security"]').click()
                        report['checks'][label+'_security_panel'] = page.locator('#security').is_visible()
                        report['checks'][label+'_javascript_no_errors'] = not errors
                        if errors:report['issues'].append(f'{label} JavaScript page errors ({len(errors)})')
                        page.close()
                finally:
                    browser.close()
            report['visual_test_executed']=True
            report['passed']=all(report['checks'].values()) and not report['issues']
            return report
        finally:
            process.terminate()
            try:process.wait(timeout=6)
            except subprocess.TimeoutExpired:process.kill();process.wait()


def main():
    parser=argparse.ArgumentParser(description='Isolated desktop/mobile ALTRON visual QA')
    parser.add_argument('--output',type=Path,default=Path('./qa_outputs'))
    args=parser.parse_args()
    try:
        result=run(args.output)
    except Exception as exc:
        result={'version':'V27','visual_test_executed':False, 'passed':False,
                'external_actions_executed':False, 'issues':[str(exc)]}
    print(json.dumps(result, indent=2))
    return 0 if result.get('passed') else 1

if __name__=='__main__':raise SystemExit(main())
