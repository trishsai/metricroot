"""Turn docs/*.md into site/docs/*.html. Needs: pip install markdown"""
import html, re
from pathlib import Path
import markdown

root = Path(__file__).resolve().parents[2]
PAGES = [("user-guide", "User guide"), ("architecture", "How it works"), ("performance", "Measured sizes"), ("packaging", "Install and build")]
template = (root / "site/tools/index.template.html").read_text(encoding="utf-8")
header = re.search(r'<header class="nav.*?</header>', template, re.S)[0].replace('href="docs/', 'href="').replace('href="#top"', 'href="../index.html"')
out = root / "site/docs"; out.mkdir(exist_ok=True)
for slug, title in PAGES:
    text = (root / f"docs/{slug}.md").read_text(encoding="utf-8")
    body = markdown.markdown(text, extensions=["tables", "fenced_code", "toc", "sane_lists"])
    body = body.replace("<table>", '<div class="tw"><table>').replace("</table>", "</table></div>")
    names = "|".join(s for s, _ in PAGES)
    body = re.sub(rf'href="(?:\./)?({names})\.md(#[^"]*)?"', lambda m: f'href="{m[1]}.html{m[2] or ""}"', body)
    body = re.sub(r'href="(?!https?:|#|mailto:)((?:\.\./|[\w-]+/|[\w-]+\.md)[^"]*)"', lambda m: m[0] if m[1].split("#")[0].endswith(".html") else
                  f'href="https://github.com/trishsai/metricroot/blob/main/{(Path("docs") / m[1]).as_posix().replace("docs/../", "")}"', body)
    nav = "".join(f'<a href="{s}.html"{" aria-current=page" if s == slug else ""}>{t}</a>' for s, t in PAGES)
    (out / f"{slug}.html").write_text(f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}, Metricroot</title><meta name="description" content="{html.escape(title)} for Metricroot.">
<link rel="icon" href="../img/favicon.svg" type="image/svg+xml"><link rel="preload" href="../fonts/archivo.woff2" as="font" type="font/woff2" crossorigin><link rel="stylesheet" href="../style.css"></head>
<body><a class="skip" href="#main">Skip to content</a>{header}
<div class="doc wrap"><nav aria-label="Documentation">{nav}</nav><main id="main"><article>{body}</article></main></div></body></html>
''', encoding="utf-8")
    print(slug, len(body))

# The app carries its own copy, so Help works with no network.
CSS = """:root{color-scheme:light dark;--g:light-dark(#f5f8fa,#101b22);--i:light-dark(#10222c,#e6eef2);--m:light-dark(#456070,#9fb2bd);--l:light-dark(#d3dee4,#2a3b45);--a:light-dark(#0f6f64,#5cc4b2)}
@font-face{font-family:Archivo;src:url(../fonts/Archivo-Regular.ttf);font-weight:400}@font-face{font-family:Archivo;src:url(../fonts/Archivo-SemiBold.ttf);font-weight:600}
body{margin:0;background:var(--g);color:var(--i);font:400 16px/1.6 Archivo,system-ui,sans-serif}main{max-width:70ch;margin:0 auto;padding:48px 24px 96px}
h1,h2,h3{font-weight:600;line-height:1.25;text-wrap:balance}h1{font-size:32px}h2{font-size:22px;margin-top:48px}h3{font-size:17px;margin-top:32px}a{color:var(--a)}
code,pre{font:14px/1.5 ui-monospace,Menlo,Consolas,monospace}pre{overflow:auto;white-space:pre-wrap;border:1px solid var(--l);border-radius:8px;padding:16px}
.tw{overflow-x:auto}table{border-collapse:collapse;font-size:14px}th,td{text-align:left;vertical-align:top;padding:8px 16px 8px 0;border-bottom:1px solid var(--l)}summary{cursor:pointer;padding:8px 0}
img{max-width:100%}@media print{body{background:#fff;color:#000}}"""
GITHUB = "https://github.com/trishsai/metricroot/blob/main/"


def app_page(name, title, body):
    help_dir = root / "app/src/metricroot/assets/help"
    help_dir.mkdir(exist_ok=True)
    body = body.replace("<table>", '<div class="tw"><table>').replace("</table>", "</table></div>")
    (help_dir / name).write_text(f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{title}, Metricroot</title><style>{CSS}</style></head>
<body><main>{body}</main></body></html>
''', encoding="utf-8")


def convert(path, base):
    body = markdown.markdown((root / path).read_text(encoding="utf-8"), extensions=["tables", "fenced_code", "toc", "sane_lists"])
    body = re.sub(r"<p><img [^>]*></p>", "", body)
    return re.sub(r'href="(?!https?:|#|mailto:)([^"]*)"', lambda m: f'href="{GITHUB}{(base + m[1]).replace("docs/../", "")}"', body)


app_page("user-guide.html", "User guide", convert("docs/user-guide.md", "docs/"))
texts = "".join(f"<details><summary>{html.escape(f.stem)}</summary><pre>{html.escape(f.read_text(encoding='utf-8', errors='replace'))}</pre></details>"
                for f in sorted((root / "app/licenses").glob("*.txt")) if not f.name.startswith("._"))
own = html.escape((root / "LICENSE").read_text(encoding="utf-8"))
app_page("licences.html", "Licences", convert("THIRD_PARTY_NOTICES.md", "") + f"<h2>Metricroot</h2><pre>{own}</pre><h2>Full texts</h2>{texts}")
