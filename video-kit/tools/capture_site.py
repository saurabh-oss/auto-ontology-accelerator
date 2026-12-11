import json
from pathlib import Path
from playwright.sync_api import sync_playwright

W, H = 1920, 1080
OUT = Path('/k/shared/site'); OUT.mkdir(parents=True, exist_ok=True)
made = []

def center(page, selector):
    page.evaluate("""(s) => { const e = document.querySelector(s); const r = e.getBoundingClientRect();
        const y = r.top + window.scrollY - Math.max(90, (window.innerHeight - r.height) / 2); window.scrollTo(0, Math.max(0, y)); }""", selector)
    page.wait_for_timeout(350)

def snap(page, name, note):
    page.screenshot(path=str(OUT / f'{name}.png'))
    made.append({'track': 'shared', 'kind': 'site', 'id': name, 'frames': [f'site/{name}.png'], 'note': note})
    print('site', name)

with sync_playwright() as p:
    browser = p.chromium.launch()
    ctx = browser.new_context(viewport={'width': W, 'height': H}, device_scale_factor=2, reduced_motion='reduce')
    page = ctx.new_page()
    page.goto('file:///w/site/index.html', wait_until='networkidle')
    page.wait_for_timeout(1500)
    snap(page, 'site-00-hero', 'Top of the website: positioning line and the gateway check loop')

    for sid in ['basics', 'problem', 'why', 'adds', 'usecases', 'architecture', 'gateway', 'policy', 'workflows', 'model-gate', 'quickstart', 'status']:
        page.evaluate("(s) => { const e = document.getElementById(s); window.scrollTo(0, e.getBoundingClientRect().top + window.scrollY - 70) }", sid)
        page.wait_for_timeout(400)
        snap(page, f'site-section-{sid}', f'Start of the "{sid}" section')
        page.locator(f'#{sid}').screenshot(path=str(OUT / f'site-section-{sid}-full.png'))
        made.append({'track': 'shared', 'kind': 'site', 'id': f'site-section-{sid}-full', 'frames': [f'site/site-section-{sid}-full.png'], 'note': f'Whole "{sid}" section, tall, for scrolling'})

    # decoder: cryptic columns, then the ontology's names
    center(page, '#decoder'); snap(page, 'site-decoder-1-cryptic', 'A real table with its cryptic column names')
    page.click('#decoder-switch'); page.wait_for_timeout(600); snap(page, 'site-decoder-2-ontology', 'The same table with the names and meanings Auto Ontology generated')
    center(page, '.stories'); snap(page, 'site-same-word', 'One word, several correct numbers (customers: 2,500 / 1,604 / 1,282 / 856)')

    def tabs(container, tab_sel, prefix, note):
        buttons = page.locator(f'{container} {tab_sel}')
        for i in range(buttons.count()):
            label = buttons.nth(i).inner_text().strip().replace('\n', ' ')
            buttons.nth(i).click(); page.wait_for_timeout(500); center(page, container)
            snap(page, f'{prefix}-{i + 1}', f'{note}: "{label}"')

    tabs('#ladder', '.ladder-tabs button', 'site-levels', 'Level of protection')
    tabs('#trap', 'button', 'site-trap', 'Wrong query against the certified one')
    center(page, '.arch'); snap(page, 'site-architecture', 'Architecture diagram')
    sim = page.locator('#gateway button[data-id]')
    for i in range(sim.count()):
        label = sim.nth(i).inner_text().strip().replace('\n', ' ')
        sim.nth(i).click(); page.wait_for_timeout(2600); center(page, '#sim-inspector')
        snap(page, f'site-gateway-{i + 1}', f'Gateway check: "{label}"')
    for preset in ['incident', 'overage', 'drift']:
        page.click(f'[data-preset="{preset}"]'); page.wait_for_timeout(600); center(page, '.policy')
        snap(page, f'site-policy-{preset}', f'Policy simulator preset: {preset}')
    tabs('#contract', 'button[data-i]', 'site-contract', 'Workflow contract part')
    for mode in ['live', 'candidate']:
        page.click(f'[data-mode="{mode}"]'); page.wait_for_timeout(600); center(page, '#earn')
        snap(page, f'site-earn-{mode}', f'Earning autonomy: {mode} policy against the recorded proposals')
    center(page, '.status'); snap(page, 'site-honest-status', 'Verified end to end / open and documented')
    Path('/k/shared/manifest-part2.json').write_text(json.dumps(made, indent=1), encoding='utf-8')
    browser.close()
