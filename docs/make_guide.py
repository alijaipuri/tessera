"""Render GUIDE.md into docs/guide.html in the website's style:  python docs/make_guide.py"""
import os
import re

import markdown

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
md = open(os.path.join(ROOT, "GUIDE.md"), encoding="utf-8").read()
md = md.replace("(README.md#download)", "(index.html#download)").replace("(README.md)", "(https://github.com/alijaipuri/tessera#readme)")
body = markdown.markdown(md, extensions=["tables", "toc"])
body = body.replace("\\|", "|")   # escaped pipes inside table code cells
body = re.sub(r"<table>", '<div class="gtw"><table class="gt">', body).replace("</table>", "</table></div>")
page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Tessera guidebook · how to use it</title>
<meta name="description" content="How Tessera works, what each screen shows and what every button does.">
<meta name="theme-color" content="#090d15">
<link rel="icon" href="icon.svg" type="image/svg+xml">
<link rel="stylesheet" href="fonts/fonts.css">
<link rel="stylesheet" href="site.css?v=9">
</head>
<body class="guide">
<header class="nav"><a class="brand" href="index.html"><span>TESSERA</span></a>
  <nav><a href="index.html">Home</a><a href="index.html#tour">Tour</a><a href="index.html#download">Download</a></nav></header>
<main class="gmain">
{body}
</main>
</body>
</html>
"""
open(os.path.join(ROOT, "docs", "guide.html"), "w", encoding="utf-8").write(page)
print("wrote docs/guide.html")
