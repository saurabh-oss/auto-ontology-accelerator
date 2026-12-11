import html, io, json, os, re, sys
from pathlib import Path
from playwright.sync_api import sync_playwright

W, H, SCALE = 1920, 1080, 2
REPO, KIT = Path('/w'), Path('/k')
# Which parts to render: any of employee-experience, semantic-layer, shared (the diagrams). Default: all.
TRACKS = sys.argv[1:] or ['employee-experience', 'semantic-layer', 'shared']
FONT = '"Cascadia Mono","Cascadia Code","DejaVu Sans Mono","Liberation Mono",monospace'
LINE, SIZE = 32, 21
BAR, PAD = 46, 26
BODY = (H - BAR - 2 * PAD) // LINE * LINE       # visible text height, whole lines

CSS = f"""
*{{box-sizing:border-box}} html,body{{margin:0;background:#0c0c0c}}
.bar{{height:{BAR}px;background:#1f1f1f;display:flex;align-items:flex-end;padding-left:12px;font:15px "Segoe UI","DejaVu Sans",sans-serif;color:#d0d0d0}}
.tab{{background:#0c0c0c;padding:9px 18px 10px;border-radius:8px 8px 0 0;display:flex;gap:10px;align-items:center}}
.tab.code{{background:#1e1e1e}} .dot{{width:12px;height:12px;border-radius:3px;background:#2f6fde}}
.badge{{margin-left:auto;margin-right:16px;margin-bottom:8px;background:#b45309;color:#fff;padding:4px 12px;border-radius:999px;font-weight:600}}
.view{{height:{BODY}px;margin:{PAD}px 30px;overflow:hidden}}
.inner{{font:{SIZE}px/{LINE}px {FONT};color:#cccccc;white-space:pre-wrap;overflow-wrap:anywhere;tab-size:4}}
.ps{{color:#cccccc}} .cmd{{color:#f9f1a5}}
html:has(body.code){{background:#1e1e1e}} body.code{{background:#1e1e1e}} body.code .inner{{color:#d4d4d4}}
.row{{display:flex}} .no{{flex:0 0 76px;color:#6e7681;text-align:right;padding-right:22px;user-select:none}} .src{{flex:1;min-width:0}}
.hljs{{background:transparent!important;padding:0!important}}
"""
HLJS = ('<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/highlightjs/cdn-release@11.9.0/build/styles/vs2015.min.css">'
        '<script src="https://cdn.jsdelivr.net/gh/highlightjs/cdn-release@11.9.0/build/highlight.min.js"></script>')

def shoot_paged(page, doc, out_base):
    """Write <out_base>-pN.png (1920x1080 each) and <out_base>-full.png (whole output, for scrolling)."""
    page.set_viewport_size({'width': W, 'height': H})
    page.set_content(doc, wait_until='networkidle')
    page.evaluate("() => document.fonts.ready")
    total = page.evaluate("() => document.querySelector('.inner').scrollHeight")
    pages = max(1, -(-total // BODY))
    made = []
    for k in range(pages):
        top = k * BODY if k < pages - 1 or pages == 1 else max(0, total - BODY)
        page.evaluate("(y) => { document.querySelector('.view').scrollTop = y }", top)
        name = f"{out_base}-p{k + 1}.png" if pages > 1 else f"{out_base}.png"
        page.screenshot(path=name)
        made.append(Path(name).name)
    if pages > 1:
        page.evaluate("(h) => { const v = document.querySelector('.view'); v.scrollTop = 0; v.style.height = h + 'px' }", total)
        page.set_viewport_size({'width': W, 'height': BAR + 2 * PAD + total})
        page.screenshot(path=f"{out_base}-full.png", full_page=True)
        made.append(Path(f"{out_base}-full.png").name)
    return made, total // LINE

def terminal_doc(command, output):
    body = (f'<span class="ps">PS C:\\code\\auto-ontology-accelerator&gt; </span><span class="cmd">{html.escape(command)}</span>\n'
            f'{html.escape(output.rstrip())}\n\n<span class="ps">PS C:\\code\\auto-ontology-accelerator&gt; </span>')
    return (f'<!doctype html><meta charset="utf-8"><style>{CSS}</style><body>'
            f'<div class="bar"><div class="tab"><span class="dot"></span>Windows PowerShell</div></div>'
            f'<div class="view"><div class="inner">{body}</div></div></body>')

def code_doc(title, lines, first, lang, badge=''):
    rows = ''.join(f'<div class="row"><span class="no">{first + i}</span><span class="src" data-lang="{lang}">{html.escape(l) or " "}</span></div>'
                   for i, l in enumerate(lines))
    tag = f'<div class="badge">{html.escape(badge)}</div>' if badge else ''
    script = ("<script>document.querySelectorAll('.src').forEach(e=>{try{e.innerHTML=hljs.highlight(e.textContent,{language:e.dataset.lang,ignoreIllegals:true}).value}catch(_){}})</script>")
    return (f'<!doctype html><meta charset="utf-8">{HLJS}<style>{CSS}</style><body class="code">'
            f'<div class="bar"><div class="tab code">{html.escape(title)}</div>{tag}</div>'
            f'<div class="view"><div class="inner">{rows}</div></div>{script}</body>')

manifest = []
with sync_playwright() as p:
    browser = p.chromium.launch()
    ctx = browser.new_context(viewport={'width': W, 'height': H}, device_scale_factor=SCALE)
    page = ctx.new_page()

    # ---- terminal frames --------------------------------------------------
    for track in [t for t in ('employee-experience', 'semantic-layer') if t in TRACKS]:
        tdir, fdir = KIT / track / 'terminal', KIT / track / 'frames'
        fdir.mkdir(exist_ok=True)
        for row in (tdir / 'commands.tsv').read_text(encoding='utf-8').splitlines():
            cid, command = row.split('\t', 1)
            output = (tdir / f'{cid}.txt').read_text(encoding='utf-8', errors='replace').replace('\r\n', '\n')
            made, lines = shoot_paged(page, terminal_doc(command, output), str(fdir / f'term-{cid}'))
            manifest.append({'track': track, 'kind': 'terminal', 'id': cid, 'command': command,
                             'text': f'terminal/{cid}.txt', 'frames': [f'frames/{m}' for m in made]})
            print('terminal', track, cid, made)

    # ---- code frames ------------------------------------------------------
    def excerpt(path, a, b):
        return (REPO / path).read_text(encoding='utf-8').splitlines()[a - 1:b]
    CODE = [
        ('employee-experience', 'code-contract', 'workflows/onboarding_unblocker.yaml', 6, 43, 'yaml', ''),
        ('employee-experience', 'code-policy-action', 'policies/people_actions.yaml', 17, 66, 'yaml', ''),
        ('employee-experience', 'code-policy-scenarios', 'policies/people_actions.yaml', 94, 173, 'yaml', ''),
        ('employee-experience', 'code-agent', 'agents/onboarding_unblocker_agent.py', 24, 74, 'python', ''),
        ('employee-experience', 'code-pack-guard', 'semantic-packs/employee_experience.yaml', 20, 29, 'yaml', ''),
        ('employee-experience', 'code-pack-metric', 'semantic-packs/employee_experience.yaml', 105, 132, 'yaml', ''),
        ('semantic-layer', 'code-pack-guard', 'semantic-packs/marketing_kpis.yaml', 24, 38, 'yaml', ''),
        ('semantic-layer', 'code-pack-attributed-revenue', 'semantic-packs/marketing_kpis.yaml', 69, 84, 'yaml', ''),
        ('semantic-layer', 'code-pack-true-roas', 'semantic-packs/marketing_kpis.yaml', 85, 115, 'yaml', ''),
        ('semantic-layer', 'code-pack-spend-ramp-certified', 'semantic-packs/marketing_kpis.yaml', 142, 175, 'yaml', ''),
        ('semantic-layer', 'code-policy-action', 'policies/marketing_actions.yaml', 36, 77, 'yaml', ''),
    ]
    for track, cid, path, a, b, lang, badge in [c for c in CODE if c[0] in TRACKS]:
        fdir = KIT / track / 'frames'
        made, _ = shoot_paged(page, code_doc(path, excerpt(path, a, b), a, lang, badge), str(fdir / cid))
        manifest.append({'track': track, 'kind': 'code', 'id': cid, 'source': f'{path} lines {a}-{b}', 'frames': [f'frames/{m}' for m in made]})
        print('code', track, cid, made)
    EXTRA = [
        ('code-model-written-evidence', 'terminal/b04-model-written-evidence.sql', 'evidence SQL written by the model in run b04 (recorded in the ledger)', 'sql', 1, 52, ''),
        ('code-sketch-metric-view', 'sketch/databricks_metric_view.sql', 'databricks_metric_view.sql', 'sql', 1, 99, 'Sketch · not run by this project'),
        ('code-sketch-pack-entry', 'sketch/kpi_pack_calling_metric_view.yaml', 'kpi_pack_calling_metric_view.yaml', 'yaml', 1, 99, 'Sketch · not run by this project'),
    ]
    for cid, rel, title, lang, a, b, badge in (EXTRA if 'semantic-layer' in TRACKS else []):
        lines = (KIT / 'semantic-layer' / rel).read_text(encoding='utf-8').splitlines()[a - 1:b]
        made, _ = shoot_paged(page, code_doc(title, lines, a, lang, badge), str(KIT / 'semantic-layer' / 'frames' / cid))
        manifest.append({'track': 'semantic-layer', 'kind': 'code', 'id': cid, 'source': f'video-kit/semantic-layer/{rel}', 'frames': [f'frames/{m}' for m in made]})
        print('code', cid, made)

    # ---- diagrams ---------------------------------------------------------
    ddir = KIT / 'shared' / 'diagrams'
    ddir.mkdir(parents=True, exist_ok=True)
    DIAGRAMS = [('docs/DEMO.md', 0, 'architecture-employee-experience'), ('docs/DEMO.md', 1, 'architecture-semantic-layer-databricks'),
                ('README.md', 0, 'architecture-overview'), ('docs/WORKFLOWS.md', 0, 'sequence-propose-decide-approve'),
                ('docs/ENTERPRISE_ADOPTION.md', 0, 'interchange-ossie')]
    for path, index, name in (DIAGRAMS if 'shared' in TRACKS else []):
        src = re.findall(r"```mermaid\n(.*?)```", (REPO / path).read_text(encoding='utf-8'), re.S)[index]
        doc = ('<!doctype html><meta charset="utf-8"><style>html,body{margin:0;background:#fff} #g{padding:60px;display:flex;justify-content:center} #g svg{width:1800px;max-width:none;height:auto}</style>'
               '<body><div id="g"></div><script type="module">import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs";'
               'mermaid.initialize({startOnLoad:false,theme:"neutral",themeVariables:{fontSize:"20px"}});'
               f'const r=await mermaid.render("d",{json.dumps(src)});document.getElementById("g").innerHTML=r.svg;document.body.dataset.done="1";</script></body>')
        page.set_viewport_size({'width': W, 'height': H})
        page.set_content(doc, wait_until='networkidle')
        page.wait_for_selector('body[data-done="1"]', timeout=30000)
        page.locator('#g').screenshot(path=str(ddir / f'{name}.png'))
        (ddir / f'{name}.mmd').write_text(src, encoding='utf-8')
        manifest.append({'track': 'shared', 'kind': 'diagram', 'id': name, 'source': f'{path} (mermaid block {index + 1})', 'frames': [f'diagrams/{name}.png']})
        print('diagram', name)

    part = 'manifest-part1.json' if len(TRACKS) == 3 else 'manifest-part1.' + '+'.join(TRACKS) + '.json'
    (KIT / 'shared' / part).write_text(json.dumps(manifest, indent=1), encoding='utf-8')
    browser.close()
