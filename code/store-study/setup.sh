#!/bin/sh
# One-time setup in Cloud Shell: unpack the harness and install the browser.
mkdir -p ~/study && tar xzf ~/harness.tgz -C ~/study && cd ~/study
pip install -q --user playwright cryptography 2>&1 | tail -1
python3 -m playwright install chromium 2>&1 | tail -1
python3 -m playwright install-deps chromium >/dev/null 2>&1 || sudo python3 -m playwright install-deps chromium 2>&1 | tail -1
python3 -c "from playwright.sync_api import sync_playwright; p=sync_playwright().start(); b=p.chromium.launch(); print('chromium ok', b.version); b.close(); p.stop()"
python3 sample_stores.py --dry
