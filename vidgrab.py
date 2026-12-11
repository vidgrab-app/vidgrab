#!/usr/bin/env python3
"""
vidgrab - a single-file video/audio downloader you can run on an old Android
phone (Termux), a laptop or a small server.

    python vidgrab.py            # http://<this-device-ip>:8000

Needs: python 3.10+, ffmpeg on PATH, and the yt-dlp package.
Nothing else: no framework, no database, no account.
"""

import json
import os
import re
import shutil
import subprocess
import socket
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yt_dlp

PORT = int(os.environ.get("PORT", "8000"))
MAX_DURATION_SEC = int(os.environ.get("MAX_DURATION_SEC", "3600"))
MAX_FILESIZE_MB = int(os.environ.get("MAX_FILESIZE_MB", "600"))
MAX_CONCURRENT = int(os.environ.get("MAX_CONCURRENT", "2"))
JOB_TTL_SEC = int(os.environ.get("JOB_TTL_SEC", "1800"))

HTML = '<!doctype html>\n<html lang="ar" dir="rtl">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n<meta name="theme-color" content="#0b0f14">\n<title>تنزيل فيديو</title>\n<style>\n  :root {\n    --bg: #0b0f14;\n    --card: #141b23;\n    --card-2: #1b242e;\n    --text: #f2f5f8;\n    --muted: #93a1b0;\n    --accent: #3ea6ff;\n    --accent-press: #2b8ee0;\n    --ok: #38d39f;\n    --err: #ff6b6b;\n    --radius: 16px;\n  }\n  * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }\n  html, body { margin: 0; padding: 0; }\n  body {\n    background: var(--bg);\n    color: var(--text);\n    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", system-ui, sans-serif;\n    font-size: 17px;\n    line-height: 1.45;\n    padding: 20px 16px calc(28px + env(safe-area-inset-bottom));\n    min-height: 100vh;\n    -webkit-text-size-adjust: 100%;\n  }\n  .wrap { max-width: 520px; margin: 0 auto; }\n  h1 { font-size: 22px; margin: 8px 0 4px; font-weight: 700; letter-spacing: -0.2px; }\n  .sub { color: var(--muted); font-size: 15px; margin: 0 0 20px; }\n\n  .card { background: var(--card); border-radius: var(--radius); padding: 16px; margin-bottom: 14px; }\n\n  label.field-label { display: block; font-size: 14px; color: var(--muted); margin-bottom: 8px; }\n  .input-row { display: flex; gap: 10px; align-items: stretch; }\n  input[type="url"] {\n    flex: 1 1 auto; min-width: 0;\n    background: var(--card-2);\n    border: 1px solid #263140;\n    border-radius: 12px;\n    color: var(--text);\n    font-size: 17px;\n    padding: 14px 12px;\n    direction: ltr;\n    text-align: left;\n  }\n  input[type="url"]:focus { outline: none; border-color: var(--accent); }\n  input[type="url"]::placeholder { color: #6b7a8a; }\n  button {\n    font-family: inherit; font-size: 17px; font-weight: 600;\n    border: 0; border-radius: 12px; cursor: pointer;\n  }\n  .paste-btn {\n    background: var(--card-2); color: var(--text);\n    border: 1px solid #263140;\n    padding: 0 16px; white-space: nowrap;\n  }\n  .paste-btn:active { background: #232f3b; }\n\n  .status { font-size: 15px; color: var(--muted); margin-top: 12px; min-height: 22px; }\n  .status.err { color: var(--err); }\n\n  .preview { display: none; }\n  .preview.on { display: block; }\n  .thumb-row { display: flex; gap: 12px; align-items: flex-start; }\n  .thumb {\n    width: 96px; height: 54px; flex: 0 0 auto;\n    border-radius: 10px; object-fit: cover; background: #0a0e12;\n  }\n  .meta { min-width: 0; }\n  .title { font-size: 15px; font-weight: 600; margin: 0 0 4px;\n    display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }\n  .meta .dim { font-size: 13px; color: var(--muted); }\n\n  .section-label { font-size: 14px; color: var(--muted); margin: 16px 0 8px; }\n  .chips { display: flex; flex-wrap: wrap; gap: 8px; }\n  .chip {\n    background: var(--card-2);\n    border: 1px solid #263140;\n    color: var(--text);\n    padding: 10px 14px;\n    border-radius: 999px;\n    font-size: 15px; font-weight: 500;\n    display: inline-flex; align-items: center; gap: 6px;\n  }\n  .chip .sz { font-size: 12px; color: var(--muted); }\n  .chip[aria-pressed="true"] {\n    background: var(--accent); border-color: var(--accent); color: #04121e;\n  }\n  .chip[aria-pressed="true"] .sz { color: #06304d; }\n  .chip:active { transform: scale(0.98); }\n\n  .go {\n    display: block; width: 100%;\n    background: var(--accent); color: #04121e;\n    padding: 17px 16px; margin-top: 18px;\n    font-size: 18px; font-weight: 700;\n    border-radius: 14px;\n  }\n  .go:active { background: var(--accent-press); }\n  .go:disabled { background: #2a3644; color: #7d8b9a; }\n\n  .hint { font-size: 13px; color: var(--muted); margin-top: 12px; line-height: 1.5; }\n  .hint b { color: #c3ccd6; font-weight: 600; }\n  .foot { text-align: center; font-size: 12px; color: #5f6d7c; margin-top: 22px; }\n  .spinner {\n    display: inline-block; width: 14px; height: 14px; vertical-align: -2px;\n    border: 2px solid #3a4756; border-top-color: var(--accent);\n    border-radius: 50%; animation: spin .8s linear infinite; margin-inline-end: 8px;\n  }\n  @keyframes spin { to { transform: rotate(360deg); } }\n</style>\n</head>\n<body>\n<div class="wrap">\n  <h1>تنزيل فيديو</h1>\n  <p class="sub">الصق لينك، اختار الجودة، ونزّل.</p>\n\n  <div class="card">\n    <label class="field-label" for="url">لينك الفيديو</label>\n    <div class="input-row">\n      <input id="url" type="url" inputmode="url" autocomplete="off" autocapitalize="off"\n             spellcheck="false" placeholder="https://...">\n      <button class="paste-btn" id="paste" type="button">الصق</button>\n    </div>\n    <div class="status" id="status"></div>\n  </div>\n\n  <div class="card preview" id="preview">\n    <div class="thumb-row">\n      <img class="thumb" id="thumb" alt="" referrerpolicy="no-referrer">\n      <div class="meta">\n        <p class="title" id="title"></p>\n        <div class="dim" id="dims"></div>\n      </div>\n    </div>\n\n    <div class="section-label">الجودة</div>\n    <div class="chips" id="chips"></div>\n\n    <button class="go" id="go" disabled>نزّل</button>\n    <div class="hint">\n      الملف بينزل في تطبيق <b>الملفات</b> ← <b>Downloads</b>. لو عايزه في <b>الصور</b>:\n      افتح الملف واضغط <b>مشاركة</b> ← <b>حفظ الفيديو</b>.\n    </div>\n  </div>\n\n  <div class="card" id="howto" style="margin-top:2px">\n    <div class="section-label" style="margin-top:0">إزاي بيشتغل</div>\n    <div class="hint" style="margin-top:0">\n      ١. من التطبيق (يوتيوب، انستجرام، تيك توك…) اضغط مشاركة ← نسخ اللينك.<br>\n      ٢. ارجع هنا والصق اللينك في الخانة اللي فوق.<br>\n      ٣. اختار الجودة أو "صوت بس" واضغط نزّل.\n    </div>\n  </div>\n\n  <p class="foot">بيجرّب يوتيوب، انستجرام، تيك توك، فيسبوك، إكس، ريديت، ساوند كلاود وغيرهم. لو موقع رفض الطلب هتلاقي رسالة واضحة.</p>\n</div>\n\n<script>\n(function () {\n  var $url = document.getElementById(\'url\');\n  var $paste = document.getElementById(\'paste\');\n  var $status = document.getElementById(\'status\');\n  var $preview = document.getElementById(\'preview\');\n  var $thumb = document.getElementById(\'thumb\');\n  var $title = document.getElementById(\'title\');\n  var $dims = document.getElementById(\'dims\');\n  var $chips = document.getElementById(\'chips\');\n  var $go = document.getElementById(\'go\');\n\n  var current = null;      // last info payload\n  var selected = null;     // {sel,label}\n  var timer = null;\n  var reqId = 0;\n\n  function setStatus(text, isErr) {\n    $status.textContent = text || \'\';\n    $status.className = \'status\' + (isErr ? \' err\' : \'\');\n  }\n\n  function setLoading(text) {\n    $status.innerHTML = \'<span class="spinner"></span>\' + text;\n    $status.className = \'status\';\n  }\n\n  function choose(sel, label) {\n    selected = { sel: sel, label: label };\n    Array.prototype.forEach.call($chips.querySelectorAll(\'.chip\'), function (c) {\n      c.setAttribute(\'aria-pressed\', String(c.dataset.sel === sel));\n    });\n    $go.disabled = !selected;\n    $go.textContent = selected ? (\'نزّل \' + label) : \'نزّل\';\n  }\n\n  function render(data) {\n    current = data;\n    $preview.classList.add(\'on\');\n    var h = document.getElementById(\'howto\'); if (h) h.style.display = \'none\';\n    if (data.thumbnail) { $thumb.src = data.thumbnail; $thumb.style.display = \'\'; }\n    else { $thumb.style.display = \'none\'; }\n    $title.textContent = data.title || \'فيديو\';\n    var bits = [];\n    if (data.uploader) bits.push(data.uploader);\n    if (data.duration) bits.push(data.duration);\n    $dims.textContent = bits.join(\' · \');\n\n    $chips.innerHTML = \'\';\n    var opts = (data.qualities || []).slice();\n    if (data.audio) opts.push(data.audio);\n    if (!opts.length) {\n      setStatus(\'مفيش جودات متاحة للينك ده.\', true);\n      $go.disabled = true;\n      return;\n    }\n    opts.forEach(function (o) {\n      var b = document.createElement(\'button\');\n      b.type = \'button\';\n      b.className = \'chip\';\n      b.dataset.sel = o.sel;\n      b.setAttribute(\'aria-pressed\', \'false\');\n      b.innerHTML = \'<span>\' + o.label + \'</span>\' + (o.size ? \'<span class="sz" dir="ltr">\' + o.size + \'</span>\' : \'\');\n      b.addEventListener(\'click\', function () { choose(o.sel, o.label); });\n      $chips.appendChild(b);\n    });\n    // default: audio last, so first video quality wins\n    var first = opts.find(function (o) { return o.sel !== \'audio\'; }) || opts[0];\n    choose(first.sel, first.label);\n    setStatus(\'\');\n  }\n\n  function lookup() {\n    var raw = $url.value.trim();\n    if (!raw) { $preview.classList.remove(\'on\'); setStatus(\'\'); return; }\n    var my = ++reqId;\n    setLoading(\'بجيب بيانات الفيديو…\');\n    $go.disabled = true;\n    fetch(\'/api/info\', {\n      method: \'POST\',\n      headers: { \'Content-Type\': \'application/json\' },\n      body: JSON.stringify({ url: raw })\n    }).then(function (r) {\n      return r.json().then(function (j) { return { ok: r.ok, body: j }; });\n    }).then(function (res) {\n      if (my !== reqId) return;\n      if (!res.ok) {\n        $preview.classList.remove(\'on\');\n        setStatus(res.body.detail || \'مش قادر أقرا اللينك ده.\', true);\n        return;\n      }\n      render(res.body);\n    }).catch(function () {\n      if (my !== reqId) return;\n      setStatus(\'النت مش شغال أو السيرفر مش متاح.\', true);\n    });\n  }\n\n  // ?url=... lets a link be shared straight into the app\n  (function () {\n    var q = new URLSearchParams(window.location.search).get(\'url\');\n    if (q) { $url.value = q; setTimeout(lookup, 100); }\n  })();\n\n  $url.addEventListener(\'input\', function () {\n    clearTimeout(timer);\n    $preview.classList.remove(\'on\');\n    $go.disabled = true;\n    setStatus(\'\');\n    timer = setTimeout(lookup, 700);\n  });\n  $url.addEventListener(\'paste\', function () { setTimeout(lookup, 60); });\n\n  $paste.addEventListener(\'click\', function () {\n    if (navigator.clipboard && navigator.clipboard.readText) {\n      navigator.clipboard.readText().then(function (t) {\n        $url.value = t.trim(); lookup();\n      }).catch(function () { $url.focus(); });\n    } else {\n      $url.focus();\n    }\n  });\n\n  $go.addEventListener(\'click\', function () {\n    if (!selected) return;\n    var raw = $url.value.trim();\n    if (!raw) return;\n    var u = \'/api/file?sel=\' + encodeURIComponent(selected.sel) + \'&url=\' + encodeURIComponent(raw);\n    setLoading(\'بيتجهّز… التحميل هيبدأ لوحده.\');\n    $go.disabled = true;\n    window.location.href = u;\n    setTimeout(function () {\n      $go.disabled = false;\n      setStatus(\'لو التحميل مبدأش، اضغط نزّل تاني.\', false);\n    }, 6000);\n  });\n})();\n</script>\n</body>\n</html>\n'

# --- generated by build_music.py ---
def __b64(x):
    import base64 as _b
    return _b.b64decode(x)

MUSIC_FILES = {
    'icon-192.png': ('image/png', __b64('iVBORw0KGgoAAAANSUhEUgAAAMAAAADACAYAAABS3GwHAAAFTUlEQVR4nO3dPVIcSxBF4UIhDwMHbBaBpx0RwXIUoR3hsQjZLAIZqCOGkXqm/6ryZt7zuU966qjK09WNBnFze3f/0QBT36IvAIhEALBGALBGALBGALBGALBGALBGALBGALBGALBGALBGALBGALBGALBGALBGALBGALBGALBGALBGALBGALBGALD2PfoCqnv69b7r9789Pxx0JfifG/5doP32DvlWxLEfAWwQNfDXEMR6BLCQ6tDPIYZlCOCCbEM/hxjmEcCZKkM/hxi+IoC/qg/+OUL4ZB+A2+Cfcw/BNgD3wT/nGoJdAAz+ZW4h2ATA4K/jEoLFZ4EY/vVc1qz0CeCyib1VPg3KngAM/3Eqr2XJACpvWJSqa1rqEajqJqmp9EhU5gRg+MeptNYlAqi0IVlUWfP0AVTZiIwqrH3qACpsQHbZ9yDlS3D2Ra8q48txuhOA4deVcW9SBZBxgd1k26NUAQBHSxNAtjuLs0x7lSKATAuKT1n2TD6ALAuJf2XYO+kAMiwgLlPfQ9kA1BcOyynvpWwAwAiSASjfMbCN6p7KfRRCdaGUvL48Rl9C+/Hz96bfp/ZxCakTgOG/TmH4W9t+HWp7LBUALlMZ/ona9WwhE4DanUGN6rBtuS6lvZYIQGlBMIbKnksEAEQJD0DlToDxFPY+PAAgUmgACncA7LP17wMm0TPACYDN9g6/grAAosvHPkcOf+Qs8JPiC6pwZx4l5ATg7o9zUTPBOwCsDQ+Auz/mRMwGJwCsEQCsDQ2Axx9cM3pGOAFgjQBgbVgAPP5gqZGzwgkAawQAa0MC4PEHa42aGU4AWCMAWCMAWOseAM//2GrE7HACwBoBwBoBwBoBwBoBwBoBwFrXAPgSKPbqPUOcALBGALBGALBGALBGALBGALBGALBGALBGALBGALBGALBGALBGALBGALBGALDWNYC354ee/3sY6D1D/JzgYK8vjxf/Oz/zty8CCHBt6Lf+WqxHAAMxzHp4CR6E4dfECdAZg6+NE6Ajhl9f9wD4Uii2GjE7nACdcPfPgQA6YPjzIABYGxIA7wFYa9TMcAIcjMefXAigGD47tM6wAHgMwlIjZ4UTANYIANaGBsBjEK4ZPSOcAAeLfAnlBXg9AoC14QHwGIQ5EbPBCdBBxKMIjz/bhATgcAqMHMgKwx81E5wAsBYWAKdAnj+jt8hZ4HuCO5sG9OgPyVUYfAWhj0AOp8DkyIGtNPzRM8AJMNDe06DS4Ku4ub27/4i+iKdf79GXEMb5n0aMvvu3xgkQrvKAZyDxZVCFOwHGUtlziQBa01kQ9Ke01zIBABGkAlC6M6APtT2WCqA1vQXCcRT3Vi6A1jQXCvuo7qlkAMAosgGo3jGwnvJeygbQmvbCYRn1PZQOoDX9BcS8DHsnH0BrORYSX2XZsxQBtJZnQZFrr9IEAPSQKoBMdxZX2fYoVQCt5VtgJxn3RuIbYrZy/kYaJRkHf5LuBDiVeeGryL4HqQNoLf8GZFZh7dMH0FqNjcimypqXCKC1OhuSQaW1Tv0SPIeX4z4qDf6kzAlwquJGRau6piUDaK3uhkWovJYlH4HO8Ui0TeXBn5Q9AU45bOTRXNbM4gQ4xWlwmcvgT+wCmBDCV26DP7ENYOIeguvgT+wDmLiF4D74EwI4Uz0EBv8rArigSgwM/TwCWChbDAz9MgSwgWoMDP16BHCAqCAY+P0IoLO9cTDkfREArFl8FgiYQwCwRgCwRgCwRgCwRgCwRgCwRgCwRgCwRgCwRgCwRgCwRgCwRgCwRgCwRgCwRgCwRgCwRgCwRgCwRgCwRgCw9gd0pWTXhBVqcAAAAABJRU5ErkJggg==')),
    'icon-512.png': ('image/png', __b64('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')),
    'index.html': ('text/html; charset=utf-8', __b64('PCFkb2N0eXBlIGh0bWw+CjxodG1sIGxhbmc9ImFyIiBkaXI9InJ0bCI+CjxoZWFkPgo8bWV0YSBjaGFyc2V0PSJ1dGYtOCI+CjxtZXRhIG5hbWU9InZpZXdwb3J0IiBjb250ZW50PSJ3aWR0aD1kZXZpY2Utd2lkdGgsIGluaXRpYWwtc2NhbGU9MSwgdmlld3BvcnQtZml0PWNvdmVyIj4KPG1ldGEgbmFtZT0idGhlbWUtY29sb3IiIGNvbnRlbnQ9IiMwYjBmMTQiPgo8bWV0YSBuYW1lPSJhcHBsZS1tb2JpbGUtd2ViLWFwcC1jYXBhYmxlIiBjb250ZW50PSJ5ZXMiPgo8bWV0YSBuYW1lPSJhcHBsZS1tb2JpbGUtd2ViLWFwcC1zdGF0dXMtYmFyLXN0eWxlIiBjb250ZW50PSJibGFjay10cmFuc2x1Y2VudCI+CjxtZXRhIG5hbWU9ImFwcGxlLW1vYmlsZS13ZWItYXBwLXRpdGxlIiBjb250ZW50PSLZhdmI2LPZitmC2YkiPgo8bGluayByZWw9Im1hbmlmZXN0IiBocmVmPSJtYW5pZmVzdC53ZWJtYW5pZmVzdCI+CjxsaW5rIHJlbD0iYXBwbGUtdG91Y2gtaWNvbiIgaHJlZj0iaWNvbi0xOTIucG5nIj4KPHRpdGxlPtmF2YjYs9mK2YLZiTwvdGl0bGU+CjxzdHlsZT4KICA6cm9vdHsKICAgIC0tYmc6IzBiMGYxNDsgLS1jYXJkOiMxNDFiMjM7IC0tY2FyZDI6IzFiMjQyZTsgLS1saW5lOiMyNjMxNDA7CiAgICAtLXRleHQ6I2YyZjVmODsgLS1tdXRlZDojOTNhMWIwOyAtLWFjY2VudDojM2VhNmZmOyAtLW9rOiMzOGQzOWY7IC0tZXJyOiNmZjZiNmI7CiAgfQogICp7Ym94LXNpemluZzpib3JkZXItYm94Oy13ZWJraXQtdGFwLWhpZ2hsaWdodC1jb2xvcjp0cmFuc3BhcmVudH0KICBodG1sLGJvZHl7bWFyZ2luOjA7cGFkZGluZzowfQogIGJvZHl7CiAgICBiYWNrZ3JvdW5kOnZhcigtLWJnKTtjb2xvcjp2YXIoLS10ZXh0KTsKICAgIGZvbnQtZmFtaWx5Oi1hcHBsZS1zeXN0ZW0sQmxpbmtNYWNTeXN0ZW1Gb250LCJTRiBQcm8gVGV4dCIsIlNlZ29lIFVJIixzeXN0ZW0tdWksc2Fucy1zZXJpZjsKICAgIGZvbnQtc2l6ZToxN3B4O2xpbmUtaGVpZ2h0OjEuNDU7LXdlYmtpdC10ZXh0LXNpemUtYWRqdXN0OjEwMCU7CiAgICBwYWRkaW5nOjE0cHggMTRweCBjYWxjKDE1MHB4ICsgZW52KHNhZmUtYXJlYS1pbnNldC1ib3R0b20pKTsKICAgIG1pbi1oZWlnaHQ6MTAwdmg7CiAgfQogIC53cmFwe21heC13aWR0aDo1MjBweDttYXJnaW46MCBhdXRvfQogIGgxe2ZvbnQtc2l6ZToyMXB4O21hcmdpbjo0cHggMCAxMnB4O2ZvbnQtd2VpZ2h0OjcwMH0KICAudGFic3tkaXNwbGF5OmZsZXg7Z2FwOjhweDttYXJnaW4tYm90dG9tOjE0cHh9CiAgLnRhYntmbGV4OjE7YmFja2dyb3VuZDp2YXIoLS1jYXJkMik7Ym9yZGVyOjFweCBzb2xpZCB2YXIoLS1saW5lKTtjb2xvcjp2YXIoLS10ZXh0KTsKICAgICAgIHBhZGRpbmc6MTFweDtib3JkZXItcmFkaXVzOjEycHg7Zm9udC1zaXplOjE1cHg7Zm9udC13ZWlnaHQ6NjAwO2ZvbnQtZmFtaWx5OmluaGVyaXR9CiAgLnRhYlthcmlhLXNlbGVjdGVkPSJ0cnVlIl17YmFja2dyb3VuZDp2YXIoLS1hY2NlbnQpO2JvcmRlci1jb2xvcjp2YXIoLS1hY2NlbnQpO2NvbG9yOiMwNDEyMWV9CiAgLmNhcmR7YmFja2dyb3VuZDp2YXIoLS1jYXJkKTtib3JkZXItcmFkaXVzOjE2cHg7cGFkZGluZzoxNHB4O21hcmdpbi1ib3R0b206MTJweH0KICAuc2VhcmNocm93e2Rpc3BsYXk6ZmxleDtnYXA6OHB4fQogIGlucHV0W3R5cGU9c2VhcmNoXXsKICAgIGZsZXg6MTttaW4td2lkdGg6MDtiYWNrZ3JvdW5kOnZhcigtLWNhcmQyKTtib3JkZXI6MXB4IHNvbGlkIHZhcigtLWxpbmUpO2JvcmRlci1yYWRpdXM6MTJweDsKICAgIGNvbG9yOnZhcigtLXRleHQpO2ZvbnQtc2l6ZToxN3B4O3BhZGRpbmc6MTNweCAxMnB4O2ZvbnQtZmFtaWx5OmluaGVyaXQKICB9CiAgaW5wdXRbdHlwZT1zZWFyY2hdOmZvY3Vze291dGxpbmU6bm9uZTtib3JkZXItY29sb3I6dmFyKC0tYWNjZW50KX0KICBidXR0b257Zm9udC1mYW1pbHk6aW5oZXJpdDtjdXJzb3I6cG9pbnRlcjtib3JkZXI6MH0KICAuZ297YmFja2dyb3VuZDp2YXIoLS1hY2NlbnQpO2NvbG9yOiMwNDEyMWU7Zm9udC13ZWlnaHQ6NzAwO3BhZGRpbmc6MCAxOHB4O2JvcmRlci1yYWRpdXM6MTJweDtmb250LXNpemU6MTZweH0KICAuZ286ZGlzYWJsZWR7YmFja2dyb3VuZDojMmEzNjQ0O2NvbG9yOiM3ZDhiOWF9CiAgLnJvd3tkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO2dhcDoxMHB4O3BhZGRpbmc6OXB4IDA7Ym9yZGVyLWJvdHRvbToxcHggc29saWQgIzFkMjczMn0KICAucm93Omxhc3QtY2hpbGR7Ym9yZGVyLWJvdHRvbTowfQogIC50aHVtYnt3aWR0aDo1MnB4O2hlaWdodDo1MnB4O2JvcmRlci1yYWRpdXM6MTBweDtvYmplY3QtZml0OmNvdmVyO2JhY2tncm91bmQ6IzBhMGUxMjtmbGV4OjAgMCBhdXRvfQogIC5tZXRhe21pbi13aWR0aDowO2ZsZXg6MX0KICAudHtmb250LXNpemU6MTVweDtmb250LXdlaWdodDo2MDA7bWFyZ2luOjA7ZGlzcGxheTotd2Via2l0LWJveDstd2Via2l0LWxpbmUtY2xhbXA6Mjstd2Via2l0LWJveC1vcmllbnQ6dmVydGljYWw7b3ZlcmZsb3c6aGlkZGVufQogIC5ke2ZvbnQtc2l6ZToxMi41cHg7Y29sb3I6dmFyKC0tbXV0ZWQpO21hcmdpbi10b3A6MnB4fQogIC5hY3R7d2lkdGg6NDJweDtoZWlnaHQ6NDJweDtib3JkZXItcmFkaXVzOjUwJTtiYWNrZ3JvdW5kOnZhcigtLWNhcmQyKTtjb2xvcjp2YXIoLS10ZXh0KTsKICAgICAgIGRpc3BsYXk6ZmxleDthbGlnbi1pdGVtczpjZW50ZXI7anVzdGlmeS1jb250ZW50OmNlbnRlcjtmb250LXNpemU6MTdweDtmbGV4OjAgMCBhdXRvO2JvcmRlcjoxcHggc29saWQgdmFyKC0tbGluZSl9CiAgLmFjdC5vbntiYWNrZ3JvdW5kOnZhcigtLWFjY2VudCk7Y29sb3I6IzA0MTIxZTtib3JkZXItY29sb3I6dmFyKC0tYWNjZW50KX0KICAuYWN0LmRvbmV7YmFja2dyb3VuZDojMTczYTJjO2NvbG9yOnZhcigtLW9rKTtib3JkZXItY29sb3I6IzFmNTM0MH0KICAuc3RhdHVze2ZvbnQtc2l6ZToxNHB4O2NvbG9yOnZhcigtLW11dGVkKTttYXJnaW4tdG9wOjEwcHg7bWluLWhlaWdodDoyMHB4fQogIC5zdGF0dXMuZXJye2NvbG9yOnZhcigtLWVycil9CiAgLmVtcHR5e2NvbG9yOnZhcigtLW11dGVkKTtmb250LXNpemU6MTRweDt0ZXh0LWFsaWduOmNlbnRlcjtwYWRkaW5nOjIycHggOHB4fQogIC5wbGF5ZXJ7CiAgICBwb3NpdGlvbjpmaXhlZDtpbnNldC1pbmxpbmU6MDtib3R0b206MDtiYWNrZ3JvdW5kOiMxMTE5MjJlZTtiYWNrZHJvcC1maWx0ZXI6Ymx1cigxMnB4KTsKICAgIGJvcmRlci10b3A6MXB4IHNvbGlkIHZhcigtLWxpbmUpO3BhZGRpbmc6MTBweCAxNHB4IGNhbGMoMTBweCArIGVudihzYWZlLWFyZWEtaW5zZXQtYm90dG9tKSk7CiAgICBkaXNwbGF5Om5vbmU7ei1pbmRleDoyMAogIH0KICAucGxheWVyLm9ue2Rpc3BsYXk6YmxvY2t9CiAgLnBsYXllciAucHR7Zm9udC1zaXplOjE0cHg7Zm9udC13ZWlnaHQ6NjAwO3doaXRlLXNwYWNlOm5vd3JhcDtvdmVyZmxvdzpoaWRkZW47dGV4dC1vdmVyZmxvdzplbGxpcHNpc30KICAucGxheWVyIC5wZHtmb250LXNpemU6MTJweDtjb2xvcjp2YXIoLS1tdXRlZCl9CiAgLmJhcntoZWlnaHQ6M3B4O2JhY2tncm91bmQ6IzI2MzEzZDtib3JkZXItcmFkaXVzOjJweDttYXJnaW46OHB4IDA7b3ZlcmZsb3c6aGlkZGVufQogIC5iYXIgaXtkaXNwbGF5OmJsb2NrO2hlaWdodDoxMDAlO3dpZHRoOjA7YmFja2dyb3VuZDp2YXIoLS1hY2NlbnQpfQogIC5jdHJsc3tkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO2p1c3RpZnktY29udGVudDpjZW50ZXI7Z2FwOjI2cHg7bWFyZ2luLXRvcDoycHh9CiAgLmN0cmxzIGJ1dHRvbntiYWNrZ3JvdW5kOm5vbmU7Y29sb3I6dmFyKC0tdGV4dCk7Zm9udC1zaXplOjI0cHg7cGFkZGluZzo0cHggMTBweH0KICAuaGludHtmb250LXNpemU6MTIuNXB4O2NvbG9yOiM2ZjdkOGM7bGluZS1oZWlnaHQ6MS42O21hcmdpbi10b3A6MTRweDt0ZXh0LWFsaWduOmNlbnRlcn0KICAucGlsbHtmb250LXNpemU6MTFweDtjb2xvcjp2YXIoLS1vayk7Ym9yZGVyOjFweCBzb2xpZCAjMWY1MzQwO2JhY2tncm91bmQ6IzEyMjkxZjtib3JkZXItcmFkaXVzOjk5OXB4O3BhZGRpbmc6MnB4IDhweH0KPC9zdHlsZT4KPC9oZWFkPgo8Ym9keT4KPGRpdiBjbGFzcz0id3JhcCI+CiAgPGgxPtmF2YjYs9mK2YLZiTwvaDE+CiAgPGRpdiBjbGFzcz0idGFicyIgcm9sZT0idGFibGlzdCI+CiAgICA8YnV0dG9uIGNsYXNzPSJ0YWIiIGlkPSJ0YWItc2VhcmNoIiByb2xlPSJ0YWIiIGFyaWEtc2VsZWN0ZWQ9InRydWUiPtio2K3YqzwvYnV0dG9uPgogICAgPGJ1dHRvbiBjbGFzcz0idGFiIiBpZD0idGFiLWxpYiIgcm9sZT0idGFiIiBhcmlhLXNlbGVjdGVkPSJmYWxzZSI+2YXZg9iq2KjYqtmKIDxzcGFuIGlkPSJsaWJjb3VudCI+PC9zcGFuPjwvYnV0dG9uPgogIDwvZGl2PgoKICA8ZGl2IGlkPSJzY3JlZW4tc2VhcmNoIj4KICAgIDxkaXYgY2xhc3M9ImNhcmQiPgogICAgICA8ZGl2IGNsYXNzPSJzZWFyY2hyb3ciPgogICAgICAgIDxpbnB1dCBpZD0icSIgdHlwZT0ic2VhcmNoIiBwbGFjZWhvbGRlcj0i2KfYs9mFINin2YTYo9i62YbZitipINij2Ygg2KfZhNmF2LrZhtmKIiBhdXRvY29tcGxldGU9Im9mZiIgZW50ZXJrZXloaW50PSJzZWFyY2giPgogICAgICAgIDxidXR0b24gY2xhc3M9ImdvIiBpZD0iYnRuLXNlYXJjaCI+2K/ZiNmR2LE8L2J1dHRvbj4KICAgICAgPC9kaXY+CiAgICAgIDxkaXYgY2xhc3M9InN0YXR1cyIgaWQ9InMtc3RhdHVzIj48L2Rpdj4KICAgIDwvZGl2PgogICAgPGRpdiBjbGFzcz0iY2FyZCIgaWQ9InJlc3VsdHMtY2FyZCIgc3R5bGU9ImRpc3BsYXk6bm9uZSI+CiAgICAgIDxkaXYgaWQ9InJlc3VsdHMiPjwvZGl2PgogICAgPC9kaXY+CiAgPC9kaXY+CgogIDxkaXYgaWQ9InNjcmVlbi1saWIiIHN0eWxlPSJkaXNwbGF5Om5vbmUiPgogICAgPGRpdiBjbGFzcz0iY2FyZCI+CiAgICAgIDxkaXYgaWQ9ImxpYnJhcnkiPjwvZGl2PgogICAgPC9kaXY+CiAgPC9kaXY+CgogIDxwIGNsYXNzPSJoaW50IiBpZD0iaW5zdGFsbC1oaW50Ij7Yudi02KfZhiDYqtit2LfZh9inINi52YTZiSDYp9mE2LTYp9i02Kkg2KfZhNix2KbZitiz2YrYqTog2YXZhiDYs9mB2KfYsdmKINin2LbYuti3INiy2LEg2KfZhNmF2LTYp9ix2YPYqdiMINmI2KjYudiv2YrZhiDCq9il2LbYp9mB2Kkg2KXZhNmJINin2YTYtNin2LTYqSDYp9mE2LHYptmK2LPZitipwrsuPC9wPgo8L2Rpdj4KCjxkaXYgY2xhc3M9InBsYXllciIgaWQ9InBsYXllciI+CiAgPGRpdiBjbGFzcz0icHQiIGlkPSJwLXRpdGxlIj48L2Rpdj4KICA8ZGl2IGNsYXNzPSJwZCIgaWQ9InAtYXJ0aXN0Ij48L2Rpdj4KICA8ZGl2IGNsYXNzPSJiYXIiPjxpIGlkPSJwLWJhciI+PC9pPjwvZGl2PgogIDxkaXYgY2xhc3M9ImN0cmxzIj4KICAgIDxidXR0b24gaWQ9InAtcHJldiI+4o+uPC9idXR0b24+CiAgICA8YnV0dG9uIGlkPSJwLXBsYXkiPuKWtu+4jjwvYnV0dG9uPgogICAgPGJ1dHRvbiBpZD0icC1uZXh0Ij7ij608L2J1dHRvbj4KICA8L2Rpdj4KPC9kaXY+CjxhdWRpbyBpZD0iYXVkaW8iIHByZWxvYWQ9ImF1dG8iPjwvYXVkaW8+Cgo8c2NyaXB0PgooZnVuY3Rpb24oKXsKICB2YXIgJCA9IGZ1bmN0aW9uKGlkKXsgcmV0dXJuIGRvY3VtZW50LmdldEVsZW1lbnRCeUlkKGlkKTsgfTsKICB2YXIgREJfTkFNRSA9ICdtdXNpYy1kYicsIFNUT1JFID0gJ3RyYWNrcycsIGRicCA9IG51bGw7CiAgdmFyIHRyYWNrcyA9IFtdOyAgICAgICAvLyBsaWJyYXJ5IG1ldGFkYXRhCiAgdmFyIHF1ZXVlID0gW107ICAgICAgICAvLyBpZHMgY3VycmVudGx5IGluIHBsYXkgb3JkZXIKICB2YXIgY3VycmVudElkID0gbnVsbDsKICB2YXIgdXJscyA9IHt9OyAgICAgICAgIC8vIGlkIC0+IG9iamVjdCBVUkwKCiAgLy8gLS0tLS0tLS0tLSBzdG9yYWdlIC0tLS0tLS0tLS0KICBmdW5jdGlvbiBkYigpewogICAgaWYgKGRicCkgcmV0dXJuIGRicDsKICAgIGRicCA9IG5ldyBQcm9taXNlKGZ1bmN0aW9uKHJlcywgcmVqKXsKICAgICAgdmFyIHIgPSBpbmRleGVkREIub3BlbihEQl9OQU1FLCAxKTsKICAgICAgci5vbnVwZ3JhZGVuZWVkZWQgPSBmdW5jdGlvbigpeyByLnJlc3VsdC5jcmVhdGVPYmplY3RTdG9yZShTVE9SRSwge2tleVBhdGg6J2lkJ30pOyB9OwogICAgICByLm9uc3VjY2VzcyA9IGZ1bmN0aW9uKCl7IHJlcyhyLnJlc3VsdCk7IH07CiAgICAgIHIub25lcnJvciA9IGZ1bmN0aW9uKCl7IHJlaihyLmVycm9yKTsgfTsKICAgIH0pOwogICAgcmV0dXJuIGRicDsKICB9CiAgZnVuY3Rpb24gdHgobW9kZSl7IHJldHVybiBkYigpLnRoZW4oZnVuY3Rpb24oZCl7IHJldHVybiBkLnRyYW5zYWN0aW9uKFNUT1JFLCBtb2RlKS5vYmplY3RTdG9yZShTVE9SRSk7IH0pOyB9CiAgZnVuY3Rpb24gaWRiUHV0KGl0ZW0pewogICAgcmV0dXJuIHR4KCdyZWFkd3JpdGUnKS50aGVuKGZ1bmN0aW9uKHMpeyByZXR1cm4gbmV3IFByb21pc2UoZnVuY3Rpb24ocmVzLHJlail7CiAgICAgIHZhciBxID0gcy5wdXQoaXRlbSk7IHEub25zdWNjZXNzID0gZnVuY3Rpb24oKXtyZXMoKX07IHEub25lcnJvciA9IGZ1bmN0aW9uKCl7cmVqKHEuZXJyb3IpfTsKICAgIH0pO30pOwogIH0KICBmdW5jdGlvbiBpZGJBbGwoKXsKICAgIHJldHVybiB0eCgncmVhZG9ubHknKS50aGVuKGZ1bmN0aW9uKHMpeyByZXR1cm4gbmV3IFByb21pc2UoZnVuY3Rpb24ocmVzLHJlail7CiAgICAgIHZhciBvdXQgPSBbXTsgdmFyIHEgPSBzLm9wZW5DdXJzb3IoKTsKICAgICAgcS5vbnN1Y2Nlc3MgPSBmdW5jdGlvbihlKXsgdmFyIGMgPSBlLnRhcmdldC5yZXN1bHQ7IGlmIChjKSB7IG91dC5wdXNoKGMudmFsdWUpOyBjLmNvbnRpbnVlKCk7IH0gZWxzZSB7IHJlcyhvdXQpOyB9IH07CiAgICAgIHEub25lcnJvciA9IGZ1bmN0aW9uKCl7IHJlaihxLmVycm9yKTsgfTsKICAgIH0pO30pOwogIH0KICBmdW5jdGlvbiBpZGJHZXQoaWQpewogICAgcmV0dXJuIHR4KCdyZWFkb25seScpLnRoZW4oZnVuY3Rpb24ocyl7IHJldHVybiBuZXcgUHJvbWlzZShmdW5jdGlvbihyZXMscmVqKXsKICAgICAgdmFyIHEgPSBzLmdldChpZCk7IHEub25zdWNjZXNzID0gZnVuY3Rpb24oKXtyZXMocS5yZXN1bHQpfTsgcS5vbmVycm9yID0gZnVuY3Rpb24oKXtyZWoocS5lcnJvcil9OwogICAgfSk7fSk7CiAgfQogIGZ1bmN0aW9uIGlkYkRlbChpZCl7CiAgICByZXR1cm4gdHgoJ3JlYWR3cml0ZScpLnRoZW4oZnVuY3Rpb24ocyl7IHJldHVybiBuZXcgUHJvbWlzZShmdW5jdGlvbihyZXMscmVqKXsKICAgICAgdmFyIHEgPSBzLmRlbGV0ZShpZCk7IHEub25zdWNjZXNzID0gZnVuY3Rpb24oKXtyZXMoKX07IHEub25lcnJvciA9IGZ1bmN0aW9uKCl7cmVqKHEuZXJyb3IpfTsKICAgIH0pO30pOwogIH0KCiAgZnVuY3Rpb24gYXNrUGVyc2lzdCgpewogICAgaWYgKG5hdmlnYXRvci5zdG9yYWdlICYmIG5hdmlnYXRvci5zdG9yYWdlLnBlcnNpc3QpIHsKICAgICAgbmF2aWdhdG9yLnN0b3JhZ2UucGVyc2lzdGVkKCkudGhlbihmdW5jdGlvbihwKXsKICAgICAgICBpZiAoIXApIG5hdmlnYXRvci5zdG9yYWdlLnBlcnNpc3QoKS5jYXRjaChmdW5jdGlvbigpe30pOwogICAgICB9KTsKICAgIH0KICB9CgogIC8vIC0tLS0tLS0tLS0gdWkgaGVscGVycyAtLS0tLS0tLS0tCiAgZnVuY3Rpb24gc2V0U3RhdHVzKHRleHQsIGlzRXJyKXsKICAgIHZhciBlbCA9ICQoJ3Mtc3RhdHVzJyk7IGVsLnRleHRDb250ZW50ID0gdGV4dCB8fCAnJzsKICAgIGVsLmNsYXNzTmFtZSA9ICdzdGF0dXMnICsgKGlzRXJyID8gJyBlcnInIDogJycpOwogIH0KICBmdW5jdGlvbiBmbXQocyl7IHMgPSBNYXRoLnJvdW5kKHN8fDApOyB2YXIgbSA9IE1hdGguZmxvb3Iocy82MCk7IHZhciB4ID0gcyU2MDsgcmV0dXJuIG0gKyAnOicgKyAoeDwxMD8nMCc6JycpICsgeDsgfQogIGZ1bmN0aW9uIHNpemUoYil7IGlmKCFiKSByZXR1cm4gJyc7IHZhciBtYiA9IGIvMTA0ODU3NjsgcmV0dXJuIG1iIDwgMSA/IE1hdGgucm91bmQoYi8xMDI0KSArICcgS0InIDogbWIudG9GaXhlZCgxKSArICcgTUInOyB9CgogIGZ1bmN0aW9uIHNob3dTY3JlZW4od2hpY2gpewogICAgdmFyIGlzU2VhcmNoID0gd2hpY2ggPT09ICdzZWFyY2gnOwogICAgJCgnc2NyZWVuLXNlYXJjaCcpLnN0eWxlLmRpc3BsYXkgPSBpc1NlYXJjaCA/ICcnIDogJ25vbmUnOwogICAgJCgnc2NyZWVuLWxpYicpLnN0eWxlLmRpc3BsYXkgPSBpc1NlYXJjaCA/ICdub25lJyA6ICcnOwogICAgJCgndGFiLXNlYXJjaCcpLnNldEF0dHJpYnV0ZSgnYXJpYS1zZWxlY3RlZCcsIFN0cmluZyhpc1NlYXJjaCkpOwogICAgJCgndGFiLWxpYicpLnNldEF0dHJpYnV0ZSgnYXJpYS1zZWxlY3RlZCcsIFN0cmluZyghaXNTZWFyY2gpKTsKICAgIGlmICghaXNTZWFyY2gpIHJlbmRlckxpYnJhcnkoKTsKICB9CgogIC8vIC0tLS0tLS0tLS0gc2VhcmNoIC0tLS0tLS0tLS0KICB2YXIgbGFzdFJlc3VsdHMgPSBbXTsKICBmdW5jdGlvbiBkb1NlYXJjaCgpewogICAgdmFyIHEgPSAkKCdxJykudmFsdWUudHJpbSgpOwogICAgaWYgKCFxKSByZXR1cm47CiAgICBzZXRTdGF0dXMoJ9io2K/ZiNmR2LHigKYnKTsKICAgICQoJ2J0bi1zZWFyY2gnKS5kaXNhYmxlZCA9IHRydWU7CiAgICBmZXRjaCgnL2FwaS9zZWFyY2g/cT0nICsgZW5jb2RlVVJJQ29tcG9uZW50KHEpKQogICAgICAudGhlbihmdW5jdGlvbihyKXsgcmV0dXJuIHIuanNvbigpLnRoZW4oZnVuY3Rpb24oail7IHJldHVybiB7b2s6ci5vaywgajpqfTsgfSk7IH0pCiAgICAgIC50aGVuKGZ1bmN0aW9uKHJlcyl7CiAgICAgICAgJCgnYnRuLXNlYXJjaCcpLmRpc2FibGVkID0gZmFsc2U7CiAgICAgICAgaWYgKCFyZXMub2spIHsgc2V0U3RhdHVzKHJlcy5qLmRldGFpbCB8fCAn2KfZhNio2K3YqyDZgdi02YQuJywgdHJ1ZSk7IHJldHVybjsgfQogICAgICAgIGxhc3RSZXN1bHRzID0gcmVzLmoucmVzdWx0cyB8fCBbXTsKICAgICAgICByZW5kZXJSZXN1bHRzKCk7CiAgICAgICAgc2V0U3RhdHVzKGxhc3RSZXN1bHRzLmxlbmd0aCA/ICcnIDogJ9mF2YHZiti0INmG2KrYp9mK2KwuJyk7CiAgICAgIH0pCiAgICAgIC5jYXRjaChmdW5jdGlvbigpeyAkKCdidG4tc2VhcmNoJykuZGlzYWJsZWQgPSBmYWxzZTsgc2V0U3RhdHVzKCfYp9mE2YbYqiDZhdi0INi02LrYp9mEINij2Ygg2KfZhNiz2YrYsdmB2LEg2YXYtCDZhdiq2KfYrS4nLCB0cnVlKTsgfSk7CiAgfQoKICBmdW5jdGlvbiByZW5kZXJSZXN1bHRzKCl7CiAgICB2YXIgYm94ID0gJCgncmVzdWx0cycpOwogICAgYm94LmlubmVySFRNTCA9ICcnOwogICAgJCgncmVzdWx0cy1jYXJkJykuc3R5bGUuZGlzcGxheSA9IGxhc3RSZXN1bHRzLmxlbmd0aCA/ICcnIDogJ25vbmUnOwogICAgbGFzdFJlc3VsdHMuZm9yRWFjaChmdW5jdGlvbihpdGVtKXsKICAgICAgdmFyIHJvdyA9IGRvY3VtZW50LmNyZWF0ZUVsZW1lbnQoJ2RpdicpOyByb3cuY2xhc3NOYW1lID0gJ3Jvdyc7CiAgICAgIHZhciBpbWcgPSBkb2N1bWVudC5jcmVhdGVFbGVtZW50KCdpbWcnKTsgaW1nLmNsYXNzTmFtZT0ndGh1bWInOyBpbWcubG9hZGluZz0nbGF6eSc7CiAgICAgIGlmIChpdGVtLnRodW1iKSBpbWcuc3JjID0gaXRlbS50aHVtYjsgZWxzZSBpbWcuc3R5bGUudmlzaWJpbGl0eT0naGlkZGVuJzsKICAgICAgdmFyIG1ldGEgPSBkb2N1bWVudC5jcmVhdGVFbGVtZW50KCdkaXYnKTsgbWV0YS5jbGFzc05hbWU9J21ldGEnOwogICAgICB2YXIgdCA9IGRvY3VtZW50LmNyZWF0ZUVsZW1lbnQoJ3AnKTsgdC5jbGFzc05hbWU9J3QnOyB0LnRleHRDb250ZW50ID0gaXRlbS50aXRsZTsKICAgICAgdmFyIGQgPSBkb2N1bWVudC5jcmVhdGVFbGVtZW50KCdkaXYnKTsgZC5jbGFzc05hbWU9J2QnOwogICAgICBkLnRleHRDb250ZW50ID0gW2l0ZW0uYXJ0aXN0LCBpdGVtLmR1cmF0aW9uXS5maWx0ZXIoQm9vbGVhbikuam9pbignIMK3ICcpOwogICAgICBtZXRhLmFwcGVuZENoaWxkKHQpOyBtZXRhLmFwcGVuZENoaWxkKGQpOwogICAgICB2YXIgYnRuID0gZG9jdW1lbnQuY3JlYXRlRWxlbWVudCgnYnV0dG9uJyk7IGJ0bi5jbGFzc05hbWU9J2FjdCc7IGJ0bi50ZXh0Q29udGVudD0n4qSTJzsKICAgICAgYnRuLnNldEF0dHJpYnV0ZSgnYXJpYS1sYWJlbCcsJ9mG2LLZkdmEJyk7CiAgICAgIGJ0bi5vbmNsaWNrID0gZnVuY3Rpb24oKXsgZG93bmxvYWQoaXRlbSwgYnRuKTsgfTsKICAgICAgcm93LmFwcGVuZENoaWxkKGltZyk7IHJvdy5hcHBlbmRDaGlsZChtZXRhKTsgcm93LmFwcGVuZENoaWxkKGJ0bik7CiAgICAgIGJveC5hcHBlbmRDaGlsZChyb3cpOwogICAgfSk7CiAgfQoKICAvLyAtLS0tLS0tLS0tIGRvd25sb2FkIC0tLS0tLS0tLS0KICBmdW5jdGlvbiBkb3dubG9hZChpdGVtLCBidG4pewogICAgaWYgKGJ0bi5jbGFzc0xpc3QuY29udGFpbnMoJ2RvbmUnKSkgcmV0dXJuOwogICAgYnRuLmRpc2FibGVkID0gdHJ1ZTsgYnRuLnRleHRDb250ZW50ID0gJ+KApic7CiAgICB2YXIgdXJsID0gJy9hcGkvYXVkaW8/aWQ9JyArIGVuY29kZVVSSUNvbXBvbmVudChpdGVtLmlkKTsKICAgIGZldGNoKHVybCkudGhlbihmdW5jdGlvbihyKXsKICAgICAgaWYgKCFyLm9rKSB7CiAgICAgICAgcmV0dXJuIHIuanNvbigpLmNhdGNoKGZ1bmN0aW9uKCl7IHJldHVybiB7fTsgfSkudGhlbihmdW5jdGlvbihqKXsKICAgICAgICAgIHRocm93IG5ldyBFcnJvcihqLmRldGFpbCB8fCAn2KfZhNiq2K3ZhdmK2YQg2YHYtNmELicpOwogICAgICAgIH0pOwogICAgICB9CiAgICAgIHZhciB0b3RhbCA9IE51bWJlcihyLmhlYWRlcnMuZ2V0KCdDb250ZW50LUxlbmd0aCcpIHx8IDApOwogICAgICBpZiAoIXIuYm9keSB8fCAhci5ib2R5LmdldFJlYWRlcikgcmV0dXJuIHIuYmxvYigpOwogICAgICB2YXIgcmVhZGVyID0gci5ib2R5LmdldFJlYWRlcigpOyB2YXIgY2h1bmtzID0gW107IHZhciBnb3QgPSAwOwogICAgICByZXR1cm4gKGZ1bmN0aW9uIHB1bXAoKXsKICAgICAgICByZXR1cm4gcmVhZGVyLnJlYWQoKS50aGVuKGZ1bmN0aW9uKHJlcyl7CiAgICAgICAgICBpZiAocmVzLmRvbmUpIHJldHVybiBuZXcgQmxvYihjaHVua3MsIHt0eXBlOiByLmhlYWRlcnMuZ2V0KCdDb250ZW50LVR5cGUnKSB8fCAnYXVkaW8vbXA0J30pOwogICAgICAgICAgY2h1bmtzLnB1c2gocmVzLnZhbHVlKTsgZ290ICs9IHJlcy52YWx1ZS5sZW5ndGg7CiAgICAgICAgICBpZiAodG90YWwpIGJ0bi50ZXh0Q29udGVudCA9IE1hdGgucm91bmQoZ290L3RvdGFsKjEwMCkgKyAnJSc7CiAgICAgICAgICByZXR1cm4gcHVtcCgpOwogICAgICAgIH0pOwogICAgICB9KSgpOwogICAgfSkudGhlbihmdW5jdGlvbihibG9iKXsKICAgICAgdmFyIHJlYyA9IHsKICAgICAgICBpZDogaXRlbS5pZCwgdGl0bGU6IGl0ZW0udGl0bGUsIGFydGlzdDogaXRlbS5hcnRpc3QgfHwgJycsCiAgICAgICAgZHVyYXRpb246IGl0ZW0uZHVyYXRpb24gfHwgJycsIHRodW1iOiBpdGVtLnRodW1iIHx8ICcnLAogICAgICAgIHNpemU6IGJsb2Iuc2l6ZSwgYWRkZWQ6IERhdGUubm93KCksIGJsb2I6IGJsb2IKICAgICAgfTsKICAgICAgcmV0dXJuIGlkYlB1dChyZWMpLnRoZW4oZnVuY3Rpb24oKXsKICAgICAgICBidG4udGV4dENvbnRlbnQgPSAn4pyTJzsgYnRuLmNsYXNzTGlzdC5hZGQoJ2RvbmUnKTsgYnRuLmRpc2FibGVkID0gZmFsc2U7CiAgICAgICAgcmV0dXJuIHJlZnJlc2hMaWJyYXJ5KCk7CiAgICAgIH0pOwogICAgfSkuY2F0Y2goZnVuY3Rpb24oZXJyKXsKICAgICAgYnRuLnRleHRDb250ZW50ID0gJ+Kkkyc7IGJ0bi5kaXNhYmxlZCA9IGZhbHNlOwogICAgICBzZXRTdGF0dXMoZXJyLm1lc3NhZ2UgfHwgJ9in2YTYqtit2YXZitmEINmB2LTZhC4nLCB0cnVlKTsKICAgIH0pOwogIH0KCiAgLy8gLS0tLS0tLS0tLSBsaWJyYXJ5IC0tLS0tLS0tLS0KICBmdW5jdGlvbiByZWZyZXNoTGlicmFyeSgpewogICAgcmV0dXJuIGlkYkFsbCgpLnRoZW4oZnVuY3Rpb24oYWxsKXsKICAgICAgYWxsLnNvcnQoZnVuY3Rpb24oYSxiKXsgcmV0dXJuIChiLmFkZGVkfHwwKSAtIChhLmFkZGVkfHwwKTsgfSk7CiAgICAgIHRyYWNrcyA9IGFsbDsKICAgICAgJCgnbGliY291bnQnKS50ZXh0Q29udGVudCA9IGFsbC5sZW5ndGggPyAnKCcgKyBhbGwubGVuZ3RoICsgJyknIDogJyc7CiAgICAgIGlmICgkKCdzY3JlZW4tbGliJykuc3R5bGUuZGlzcGxheSAhPT0gJ25vbmUnKSByZW5kZXJMaWJyYXJ5KCk7CiAgICB9KTsKICB9CgogIGZ1bmN0aW9uIHJlbmRlckxpYnJhcnkoKXsKICAgIHZhciBib3ggPSAkKCdsaWJyYXJ5Jyk7IGJveC5pbm5lckhUTUwgPSAnJzsKICAgIGlmICghdHJhY2tzLmxlbmd0aCkgewogICAgICBib3guaW5uZXJIVE1MID0gJzxkaXYgY2xhc3M9ImVtcHR5Ij7ZhNiz2Ycg2YXZgdmK2LQg2KPYutin2YbZii4g2K/ZiNmR2LEg2YjZhtiy2ZHZhCDZhdmGINiq2KfYqCDCq9io2K3Yq8K7LjwvZGl2Pic7CiAgICAgIHJldHVybjsKICAgIH0KICAgIHRyYWNrcy5mb3JFYWNoKGZ1bmN0aW9uKHRyKXsKICAgICAgdmFyIHJvdyA9IGRvY3VtZW50LmNyZWF0ZUVsZW1lbnQoJ2RpdicpOyByb3cuY2xhc3NOYW1lPSdyb3cnOwogICAgICB2YXIgaW1nID0gZG9jdW1lbnQuY3JlYXRlRWxlbWVudCgnaW1nJyk7IGltZy5jbGFzc05hbWU9J3RodW1iJzsgaW1nLmxvYWRpbmc9J2xhenknOwogICAgICBpZiAodHIudGh1bWIpIGltZy5zcmMgPSB0ci50aHVtYjsgZWxzZSBpbWcuc3R5bGUudmlzaWJpbGl0eT0naGlkZGVuJzsKICAgICAgdmFyIG1ldGEgPSBkb2N1bWVudC5jcmVhdGVFbGVtZW50KCdkaXYnKTsgbWV0YS5jbGFzc05hbWU9J21ldGEnOwogICAgICB2YXIgdCA9IGRvY3VtZW50LmNyZWF0ZUVsZW1lbnQoJ3AnKTsgdC5jbGFzc05hbWU9J3QnOyB0LnRleHRDb250ZW50ID0gdHIudGl0bGU7CiAgICAgIHZhciBkID0gZG9jdW1lbnQuY3JlYXRlRWxlbWVudCgnZGl2Jyk7IGQuY2xhc3NOYW1lPSdkJzsKICAgICAgZC50ZXh0Q29udGVudCA9IFt0ci5hcnRpc3QsIHRyLmR1cmF0aW9uLCBzaXplKHRyLnNpemUpXS5maWx0ZXIoQm9vbGVhbikuam9pbignIMK3ICcpOwogICAgICBtZXRhLmFwcGVuZENoaWxkKHQpOyBtZXRhLmFwcGVuZENoaWxkKGQpOwogICAgICB2YXIgcGxheSA9IGRvY3VtZW50LmNyZWF0ZUVsZW1lbnQoJ2J1dHRvbicpOyBwbGF5LmNsYXNzTmFtZT0nYWN0JzsgcGxheS50ZXh0Q29udGVudD0n4pa277iOJzsKICAgICAgcGxheS5vbmNsaWNrID0gZnVuY3Rpb24oKXsgcGxheVRyYWNrKHRyLmlkKTsgfTsKICAgICAgdmFyIGRlbCA9IGRvY3VtZW50LmNyZWF0ZUVsZW1lbnQoJ2J1dHRvbicpOyBkZWwuY2xhc3NOYW1lPSdhY3QnOyBkZWwudGV4dENvbnRlbnQ9J+KclSc7CiAgICAgIGRlbC5zZXRBdHRyaWJ1dGUoJ2FyaWEtbGFiZWwnLCfYp9mF2LPYrScpOwogICAgICBkZWwub25jbGljayA9IGZ1bmN0aW9uKCl7CiAgICAgICAgaWRiRGVsKHRyLmlkKS50aGVuKGZ1bmN0aW9uKCl7CiAgICAgICAgICBpZiAoY3VycmVudElkID09PSB0ci5pZCkgeyBhdWRpby5wYXVzZSgpOyAkKCdwbGF5ZXInKS5jbGFzc0xpc3QucmVtb3ZlKCdvbicpOyBjdXJyZW50SWQgPSBudWxsOyB9CiAgICAgICAgICByZWZyZXNoTGlicmFyeSgpOwogICAgICAgIH0pOwogICAgICB9OwogICAgICByb3cuYXBwZW5kQ2hpbGQoaW1nKTsgcm93LmFwcGVuZENoaWxkKG1ldGEpOyByb3cuYXBwZW5kQ2hpbGQocGxheSk7IHJvdy5hcHBlbmRDaGlsZChkZWwpOwogICAgICBib3guYXBwZW5kQ2hpbGQocm93KTsKICAgIH0pOwogIH0KCiAgLy8gLS0tLS0tLS0tLSBwbGF5YmFjayAtLS0tLS0tLS0tCiAgdmFyIGF1ZGlvID0gJCgnYXVkaW8nKTsKICB2YXIgd3JhcHBlZCA9IGZhbHNlOwoKICBmdW5jdGlvbiBwbGF5VHJhY2soaWQpewogICAgaWYgKGN1cnJlbnRJZCA9PT0gaWQgJiYgIWF1ZGlvLnBhdXNlZCkgeyBhdWRpby5wYXVzZSgpOyByZXR1cm47IH0KICAgIGlkYkdldChpZCkudGhlbihmdW5jdGlvbihyZWMpewogICAgICBpZiAoIXJlYykgcmV0dXJuOwogICAgICBpZiAoIXVybHNbaWRdKSB1cmxzW2lkXSA9IFVSTC5jcmVhdGVPYmplY3RVUkwocmVjLmJsb2IpOwogICAgICBjdXJyZW50SWQgPSBpZDsKICAgICAgYXVkaW8uc3JjID0gdXJsc1tpZF07CiAgICAgIGF1ZGlvLmxvb3AgPSB0cnVlOyAgICAgICAgICAvLyBrZWVwcyB0aGUgaU9TIGF1ZGlvIHNlc3Npb24gYWxpdmUgYmV0d2VlbiB0cmFja3MKICAgICAgd3JhcHBlZCA9IGZhbHNlOwogICAgICBhdWRpby5wbGF5KCkudGhlbihmdW5jdGlvbigpewogICAgICAgICQoJ3BsYXllcicpLmNsYXNzTGlzdC5hZGQoJ29uJyk7CiAgICAgICAgJCgncC10aXRsZScpLnRleHRDb250ZW50ID0gcmVjLnRpdGxlOwogICAgICAgICQoJ3AtYXJ0aXN0JykudGV4dENvbnRlbnQgPSByZWMuYXJ0aXN0IHx8ICcnOwogICAgICAgICQoJ3AtcGxheScpLnRleHRDb250ZW50ID0gJ+KdmuKdmic7CiAgICAgICAgaWYgKCdtZWRpYVNlc3Npb24nIGluIG5hdmlnYXRvcikgewogICAgICAgICAgbmF2aWdhdG9yLm1lZGlhU2Vzc2lvbi5tZXRhZGF0YSA9IG5ldyBNZWRpYU1ldGFkYXRhKHsKICAgICAgICAgICAgdGl0bGU6IHJlYy50aXRsZSwgYXJ0aXN0OiByZWMuYXJ0aXN0IHx8ICcnLAogICAgICAgICAgICBhcnR3b3JrOiByZWMudGh1bWIgPyBbe3NyYzogcmVjLnRodW1iLCBzaXplczonNTEyeDUxMicsIHR5cGU6J2ltYWdlL2pwZWcnfV0gOiBbXQogICAgICAgICAgfSk7CiAgICAgICAgfQogICAgICB9KS5jYXRjaChmdW5jdGlvbigpewogICAgICAgIHNldFN0YXR1cygn2YXYtCDZgtin2K/YsSDZiti02LrZkdmEINin2YTZhdmE2YEg2K/Zhy4nLCB0cnVlKTsKICAgICAgfSk7CiAgICB9KTsKICB9CgogIGZ1bmN0aW9uIG5leHRUcmFjayhzdGVwKXsKICAgIGlmICghdHJhY2tzLmxlbmd0aCkgcmV0dXJuOwogICAgdmFyIGkgPSB0cmFja3MuZmluZEluZGV4KGZ1bmN0aW9uKHQpeyByZXR1cm4gdC5pZCA9PT0gY3VycmVudElkOyB9KTsKICAgIGlmIChpIDwgMCkgaSA9IDA7CiAgICB2YXIgbiA9IChpICsgc3RlcCArIHRyYWNrcy5sZW5ndGgpICUgdHJhY2tzLmxlbmd0aDsKICAgIHBsYXlUcmFjayh0cmFja3Nbbl0uaWQpOwogIH0KCiAgYXVkaW8uYWRkRXZlbnRMaXN0ZW5lcigndGltZXVwZGF0ZScsIGZ1bmN0aW9uKCl7CiAgICB2YXIgcGN0ID0gYXVkaW8uZHVyYXRpb24gPyAoYXVkaW8uY3VycmVudFRpbWUvYXVkaW8uZHVyYXRpb24qMTAwKSA6IDA7CiAgICAkKCdwLWJhcicpLnN0eWxlLndpZHRoID0gcGN0LnRvRml4ZWQoMSkgKyAnJSc7CiAgfSk7CiAgLy8gd2hlbiB0aGUgdHJhY2sgd3JhcHMgdG8gMDowMCBieSBpdHNlbGYsIG1vdmUgdG8gdGhlIG5leHQgb25lCiAgYXVkaW8uYWRkRXZlbnRMaXN0ZW5lcignc2Vla2luZycsIGZ1bmN0aW9uKCl7CiAgICBpZiAoYXVkaW8ubG9vcCAmJiBhdWRpby5jdXJyZW50VGltZSA8IDEuNSAmJiBhdWRpby5fbGFzdCA+IDMgJiYgIWF1ZGlvLl9tYW51YWwpIHsKICAgICAgd3JhcHBlZCA9IHRydWU7CiAgICAgIG5leHRUcmFjaygxKTsKICAgIH0KICAgIGF1ZGlvLl9sYXN0ID0gYXVkaW8uY3VycmVudFRpbWU7CiAgfSk7CiAgYXVkaW8uYWRkRXZlbnRMaXN0ZW5lcigndGltZXVwZGF0ZScsIGZ1bmN0aW9uKCl7IGF1ZGlvLl9sYXN0ID0gYXVkaW8uY3VycmVudFRpbWU7IH0pOwoKICAkKCdwLXBsYXknKS5vbmNsaWNrID0gZnVuY3Rpb24oKXsKICAgIGlmIChhdWRpby5wYXVzZWQpIHsgYXVkaW8ucGxheSgpOyAkKCdwLXBsYXknKS50ZXh0Q29udGVudD0n4p2a4p2aJzsgfQogICAgZWxzZSB7IGF1ZGlvLnBhdXNlKCk7ICQoJ3AtcGxheScpLnRleHRDb250ZW50PSfilrbvuI4nOyB9CiAgfTsKICAkKCdwLW5leHQnKS5vbmNsaWNrID0gZnVuY3Rpb24oKXsgbmV4dFRyYWNrKDEpOyB9OwogICQoJ3AtcHJldicpLm9uY2xpY2sgPSBmdW5jdGlvbigpeyBuZXh0VHJhY2soLTEpOyB9OwoKICBpZiAoJ21lZGlhU2Vzc2lvbicgaW4gbmF2aWdhdG9yKSB7CiAgICB0cnkgewogICAgICBuYXZpZ2F0b3IubWVkaWFTZXNzaW9uLnNldEFjdGlvbkhhbmRsZXIoJ3BsYXknLCBmdW5jdGlvbigpeyBhdWRpby5wbGF5KCk7IH0pOwogICAgICBuYXZpZ2F0b3IubWVkaWFTZXNzaW9uLnNldEFjdGlvbkhhbmRsZXIoJ3BhdXNlJywgZnVuY3Rpb24oKXsgYXVkaW8ucGF1c2UoKTsgfSk7CiAgICAgIG5hdmlnYXRvci5tZWRpYVNlc3Npb24uc2V0QWN0aW9uSGFuZGxlcignbmV4dHRyYWNrJywgZnVuY3Rpb24oKXsgbmV4dFRyYWNrKDEpOyB9KTsKICAgICAgbmF2aWdhdG9yLm1lZGlhU2Vzc2lvbi5zZXRBY3Rpb25IYW5kbGVyKCdwcmV2aW91c3RyYWNrJywgZnVuY3Rpb24oKXsgbmV4dFRyYWNrKC0xKTsgfSk7CiAgICB9IGNhdGNoKGUpe30KICB9CgogIC8vIC0tLS0tLS0tLS0gd2lyaW5nIC0tLS0tLS0tLS0KICAkKCdidG4tc2VhcmNoJykub25jbGljayA9IGRvU2VhcmNoOwogICQoJ3EnKS5hZGRFdmVudExpc3RlbmVyKCdrZXlkb3duJywgZnVuY3Rpb24oZSl7IGlmIChlLmtleSA9PT0gJ0VudGVyJykgeyBlLnByZXZlbnREZWZhdWx0KCk7IGRvU2VhcmNoKCk7IH0gfSk7CiAgJCgndGFiLXNlYXJjaCcpLm9uY2xpY2sgPSBmdW5jdGlvbigpeyBzaG93U2NyZWVuKCdzZWFyY2gnKTsgfTsKICAkKCd0YWItbGliJykub25jbGljayA9IGZ1bmN0aW9uKCl7IHNob3dTY3JlZW4oJ2xpYicpOyB9OwoKICBpZiAoJ3NlcnZpY2VXb3JrZXInIGluIG5hdmlnYXRvcikgewogICAgbmF2aWdhdG9yLnNlcnZpY2VXb3JrZXIucmVnaXN0ZXIoJ3N3LmpzJywge3Njb3BlOiAnLi8nfSkuY2F0Y2goZnVuY3Rpb24oKXt9KTsKICB9CiAgaWYgKHdpbmRvdy5tYXRjaE1lZGlhKCcoZGlzcGxheS1tb2RlOiBzdGFuZGFsb25lKScpLm1hdGNoZXMpIHsKICAgIHZhciBoID0gJCgnaW5zdGFsbC1oaW50Jyk7IGlmIChoKSBoLnN0eWxlLmRpc3BsYXkgPSAnbm9uZSc7CiAgfQoKICBhc2tQZXJzaXN0KCk7CiAgcmVmcmVzaExpYnJhcnkoKTsKfSkoKTsKPC9zY3JpcHQ+CjwvYm9keT4KPC9odG1sPgo=')),
    'manifest.webmanifest': ('application/manifest+json', __b64('ewogICJuYW1lIjogItmF2YjYs9mK2YLZiSIsCiAgInNob3J0X25hbWUiOiAi2YXZiNiz2YrZgtmJIiwKICAic3RhcnRfdXJsIjogIi4vIiwKICAic2NvcGUiOiAiLi8iLAogICJkaXNwbGF5IjogInN0YW5kYWxvbmUiLAogICJvcmllbnRhdGlvbiI6ICJwb3J0cmFpdCIsCiAgImRpciI6ICJydGwiLAogICJsYW5nIjogImFyIiwKICAiYmFja2dyb3VuZF9jb2xvciI6ICIjMGIwZjE0IiwKICAidGhlbWVfY29sb3IiOiAiIzBiMGYxNCIsCiAgImljb25zIjogWwogICAgeyJzcmMiOiAiaWNvbi0xOTIucG5nIiwgInNpemVzIjogIjE5MngxOTIiLCAidHlwZSI6ICJpbWFnZS9wbmciLCAicHVycG9zZSI6ICJhbnkifSwKICAgIHsic3JjIjogImljb24tNTEyLnBuZyIsICJzaXplcyI6ICI1MTJ4NTEyIiwgInR5cGUiOiAiaW1hZ2UvcG5nIiwgInB1cnBvc2UiOiAiYW55In0KICBdCn0K')),
    'sw.js': ('application/javascript; charset=utf-8', __b64('Ly8gY2FjaGUgdGhlIGFwcCBzaGVsbCBzbyB0aGUgbGlicmFyeSBvcGVucyBvZmZsaW5lCmNvbnN0IENBQ0hFID0gJ211c2ljLXYxJzsKY29uc3QgU0hFTEwgPSBbJy4vJywgJ21hbmlmZXN0LndlYm1hbmlmZXN0JywgJ2ljb24tMTkyLnBuZycsICdpY29uLTUxMi5wbmcnXTsKCnNlbGYuYWRkRXZlbnRMaXN0ZW5lcignaW5zdGFsbCcsIChlKSA9PiB7CiAgZS53YWl0VW50aWwoY2FjaGVzLm9wZW4oQ0FDSEUpLnRoZW4oKGMpID0+IGMuYWRkQWxsKFNIRUxMKSkudGhlbigoKSA9PiBzZWxmLnNraXBXYWl0aW5nKCkpKTsKfSk7CgpzZWxmLmFkZEV2ZW50TGlzdGVuZXIoJ2FjdGl2YXRlJywgKGUpID0+IHsKICBlLndhaXRVbnRpbCgKICAgIGNhY2hlcy5rZXlzKCkudGhlbigoa2V5cykgPT4gUHJvbWlzZS5hbGwoa2V5cy5maWx0ZXIoKGspID0+IGsgIT09IENBQ0hFKS5tYXAoKGspID0+IGNhY2hlcy5kZWxldGUoaykpKSkKICAgICAgLnRoZW4oKCkgPT4gc2VsZi5jbGllbnRzLmNsYWltKCkpCiAgKTsKfSk7CgpzZWxmLmFkZEV2ZW50TGlzdGVuZXIoJ2ZldGNoJywgKGUpID0+IHsKICBjb25zdCB1cmwgPSBuZXcgVVJMKGUucmVxdWVzdC51cmwpOwogIGlmIChlLnJlcXVlc3QubWV0aG9kICE9PSAnR0VUJykgcmV0dXJuOwogIC8vIG5ldmVyIGNhY2hlIHRoZSBBUEkKICBpZiAodXJsLnBhdGhuYW1lLnN0YXJ0c1dpdGgoJy9hcGkvJykpIHJldHVybjsKICBlLnJlc3BvbmRXaXRoKAogICAgY2FjaGVzLm1hdGNoKGUucmVxdWVzdCkudGhlbigoaGl0KSA9PiBoaXQgfHwgZmV0Y2goZS5yZXF1ZXN0KS50aGVuKChyZXMpID0+IHsKICAgICAgY29uc3QgY29weSA9IHJlcy5jbG9uZSgpOwogICAgICBjYWNoZXMub3BlbihDQUNIRSkudGhlbigoYykgPT4gYy5wdXQoZS5yZXF1ZXN0LCBjb3B5KSkuY2F0Y2goKCkgPT4ge30pOwogICAgICByZXR1cm4gcmVzOwogICAgfSkuY2F0Y2goKCkgPT4gY2FjaGVzLm1hdGNoKCcuLycpKSkKICApOwp9KTsK')),
}
# --- end generated ---
SEM = threading.BoundedSemaphore(MAX_CONCURRENT)
MIME = {"mp4": "video/mp4", "m4a": "audio/mp4", "mp3": "audio/mpeg",
        "webm": "video/webm", "mov": "video/quicktime", "opus": "audio/ogg"}


# ---------------------------------------------------------------- helpers ---
def ydl_opts(extra=None):
    opts = {
        "quiet": True, "no_warnings": True, "noplaylist": True,
        "nocheckcertificate": True, "restrictfilenames": True,
        "concurrent_fragment_downloads": 4, "socket_timeout": 20,
        "retries": 3, "cachedir": False,
    }
    if extra:
        opts.update(extra)
    return opts


def human_size(num):
    if not num:
        return ""
    num = float(num)
    for unit in ("B", "KB", "MB", "GB"):
        if num < 1024 or unit == "GB":
            return f"{num:.0f} {unit}" if unit == "B" else f"{num:.1f} {unit}"
        num /= 1024
    return ""


def fmt_duration(sec):
    try:
        sec = int(sec or 0)
    except (TypeError, ValueError):
        return ""
    if not sec:
        return ""
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def safe_name(title, ext):
    title = re.sub(r"[\\/:*?\"<>|\r\n\t]+", " ", title or "video").strip()
    title = re.sub(r"\s+", " ", title)[:80].strip() or "video"
    return f"{title}.{ext}"


def validate_url(raw):
    raw = (raw or "").strip()
    if not raw:
        raise ValueError("من فضلك الصق لينك الأول.")
    if not re.match(r"^https?://", raw, re.I):
        raw = "https://" + raw
    p = urllib.parse.urlparse(raw)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError("اللينك مش صحيح.")
    try:
        import ipaddress
        for info in socket.getaddrinfo(p.hostname, None):
            ip = ipaddress.ip_address(info[4][0])
            if (ip.is_private or ip.is_loopback or ip.is_link_local
                    or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
                raise ValueError("اللينك ده مش مسموح.")
    except socket.gaierror:
        raise ValueError("اللينك مش صحيح.")
    return raw


def build_info(url):
    with yt_dlp.YoutubeDL(ydl_opts({"skip_download": True})) as ydl:
        data = ydl.extract_info(url, download=False)
    if data.get("_type") == "playlist":
        entries = [e for e in (data.get("entries") or []) if e]
        if not entries:
            raise ValueError("مفيش فيديو في اللينك ده.")
        data = entries[0]

    formats = data.get("formats") or []
    audio_sizes = [f.get("filesize") or f.get("filesize_approx") or 0
                   for f in formats if f.get("vcodec") == "none" and f.get("acodec") != "none"]
    best_audio_size = max(audio_sizes) if audio_sizes else 0
    has_audio_only = bool(audio_sizes) or data.get("acodec") not in (None, "none")

    heights = sorted({f.get("height") for f in formats
                      if f.get("vcodec") not in (None, "none") and f.get("height")}, reverse=True)
    heights = [h for h in heights if 144 <= h <= 4320][:8]

    qualities = []
    for h in heights:
        sizes = [f.get("filesize") or f.get("filesize_approx") or 0
                 for f in formats if f.get("vcodec") not in (None, "none") and f.get("height") == h]
        v = max(sizes) if sizes else 0
        qualities.append({"sel": f"v:{h}", "label": f"{h}p",
                          "size": human_size((v + best_audio_size) if v else 0)})
    if qualities:
        top = max([f.get("filesize") or f.get("filesize_approx") or 0 for f in formats
                   if f.get("vcodec") not in (None, "none")] or [0])
        qualities.insert(0, {"sel": "best", "label": "أعلى جودة",
                             "size": human_size(top + best_audio_size)})
    elif not has_audio_only:
        qualities = [{"sel": "best", "label": "الملف الأصلي",
                      "size": human_size(data.get("filesize") or data.get("filesize_approx"))}]

    return {
        "title": data.get("title") or "",
        "uploader": data.get("uploader") or data.get("channel") or "",
        "duration": fmt_duration(data.get("duration")),
        "duration_sec": data.get("duration") or 0,
        "thumbnail": data.get("thumbnail") or "",
        "extractor": data.get("extractor_key") or data.get("extractor") or "",
        "qualities": qualities,
        "audio": {"sel": "audio", "label": "صوت بس (M4A)",
                  "size": human_size(best_audio_size)} if has_audio_only else None,
        "max_duration_sec": MAX_DURATION_SEC,
    }


def ensure_ios_playable(path):
    """Photos and QuickTime on iOS will not take VP9/AV1 in an MP4. Re-encode those."""
    if os.environ.get("IOS_SAFE", "1") != "1":
        return path
    ext = os.path.splitext(path)[1].lower()
    if ext not in (".mp4", ".mov", ".m4v"):
        return path
    try:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=codec_name", "-of", "csv=p=0", path],
            capture_output=True, text=True, timeout=60)
        codec = (probe.stdout or "").strip().lower()
    except Exception:
        return path
    if codec in ("h264", "hevc"):
        return path
    out = os.path.splitext(path)[0] + ".ios.mp4"
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", path, "-c:v", "libx264", "-preset", "veryfast",
             "-crf", "23", "-c:a", "aac", "-movflags", "+faststart", out],
            capture_output=True, timeout=1800, check=True)
    except Exception:
        return path
    if os.path.exists(out) and os.path.getsize(out) > 0:
        try:
            os.remove(path)
        except OSError:
            pass
        return out
    return path


def yt_search(query, limit=12):
    """SoundCloud first (it serves full tracks), YouTube only if it returns nothing."""
    out = []
    for prefix in ("scsearch", "ytsearch"):
        try:
            with yt_dlp.YoutubeDL(ydl_opts({"extract_flat": "in_playlist", "skip_download": True})) as ydl:
                data = ydl.extract_info(f"{prefix}{limit}:{query}", download=False)
        except Exception:
            continue
        for e in (data.get("entries") or []):
            if not e:
                continue
            thumbs = e.get("thumbnails") or []
            thumb = (thumbs[-1].get("url") if thumbs else "") or e.get("thumbnail") or ""
            link = e.get("webpage_url") or e.get("url") or ""
            if not str(link).startswith("http"):
                link = "https://www.youtube.com/watch?v=" + str(e.get("id") or "")
            if not e.get("id") and not link:
                continue
            out.append({
                "id": link,
                "title": e.get("title") or "",
                "artist": e.get("uploader") or e.get("channel") or "",
                "duration": fmt_duration(e.get("duration")),
                "thumb": thumb or "",
            })
        if out:
            break
    return out


def fetch_media(url, sel):
    """Download to a temp dir, return (path, title). Caller deletes the dir."""
    tmpdir = tempfile.mkdtemp(prefix="vidgrab-")
    if sel == "audio":
        fmt, post, merge = "bestaudio/best", [{"key": "FFmpegExtractAudio",
                                               "preferredcodec": "m4a",
                                               "preferredquality": "0"}], None
    elif sel == "best":
        # prefer h264: iOS Photos will not take a VP9/AV1 file
        fmt, post, merge = ("bestvideo*[vcodec^=avc1]+bestaudio[ext=m4a]/"
                            "best[ext=mp4][vcodec^=avc1]/"
                            "bestvideo*[vcodec^=avc1]+bestaudio/"
                            "best[ext=mp4]/bestvideo*+bestaudio/best"), [], "mp4"
    else:
        h = sel.split(":")[1]
        fmt = (f"bestvideo[height<={h}][vcodec^=avc1]+bestaudio[ext=m4a]/"
               f"best[height<={h}][ext=mp4][vcodec^=avc1]/"
               f"bestvideo[height<={h}][ext=mp4]+bestaudio[ext=m4a]/"
               f"bestvideo[height<={h}]+bestaudio/best[height<={h}]/best")
        post, merge = [], "mp4"

    opts = ydl_opts({
        "format": fmt,
        "outtmpl": os.path.join(tmpdir, "%(title).80s.%(ext)s"),
        "merge_output_format": merge,
        "postprocessors": post,
        "max_filesize": MAX_FILESIZE_MB * 1024 * 1024,
    })
    with yt_dlp.YoutubeDL(opts) as ydl:
        meta = ydl.extract_info(url, download=True)
        if meta.get("duration") and meta["duration"] > MAX_DURATION_SEC:
            raise ValueError(f"الفيديو أطول من {MAX_DURATION_SEC // 60} دقيقة.")
        path = ydl.prepare_filename(meta)
        if not os.path.exists(path):
            files = [p for p in Path(tmpdir).glob("*") if p.is_file()]
            if not files:
                raise ValueError("التحميل فشل.")
            path = str(files[0])
    path = ensure_ios_playable(path)
    return path, meta.get("title") or "video"


# ------------------------------------------------------------------ server ---
class Handler(BaseHTTPRequestHandler):
    server_version = "vidgrab"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args), flush=True)

    def _send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _error(self, code, msg):
        self._send_json({"detail": msg}, code)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            body = HTML.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path == "/healthz":
            self._send_json({"ok": True})
            return
        if parsed.path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        if parsed.path.startswith("/music"):
            name = parsed.path[len("/music"):].lstrip("/") or "index.html"
            asset = MUSIC_FILES.get(name)
            if not asset:
                self._error(404, "not found")
                return
            mime, blob = asset
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(blob)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(blob)
            return
        if parsed.path == "/api/search":
            q = (urllib.parse.parse_qs(parsed.query).get("q", [""])[0] or "").strip()
            if not q:
                self._error(400, "اكتب اسم الأغنية الأول.")
                return
            try:
                if q.lower().startswith(("http://", "https://")):
                    with yt_dlp.YoutubeDL(ydl_opts({"skip_download": True})) as ydl:
                        d = ydl.extract_info(q, download=False)
                    if d.get("_type") == "playlist":
                        d = [e for e in (d.get("entries") or []) if e][0]
                    self._send_json({"results": [{
                        "id": q, "title": d.get("title") or "",
                        "artist": d.get("uploader") or d.get("channel") or "",
                        "duration": fmt_duration(d.get("duration")),
                        "thumb": d.get("thumbnail") or "",
                    }]})
                else:
                    self._send_json({"results": yt_search(q)})
            except Exception:
                self._error(502, "البحث فشل. جرّب تاني.")
            return
        if parsed.path == "/api/audio":
            qs = urllib.parse.parse_qs(parsed.query)
            target = (qs.get("url", [""])[0] or "").strip()
            vid = (qs.get("id", [""])[0] or "").strip()
            if not target and vid:
                target = vid if vid.lower().startswith(("http://", "https://")) \
                    else "https://www.youtube.com/watch?v=" + vid
            self.handle_file(target, "audio")
            return
        if parsed.path == "/api/file":
            q = urllib.parse.parse_qs(parsed.query)
            self.handle_file(q.get("url", [""])[0], q.get("sel", ["best"])[0])
            return
        self._error(404, "not found")

    def do_POST(self):
        if urllib.parse.urlparse(self.path).path != "/api/info":
            self._error(404, "not found")
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(length) or b"{}")
            url = validate_url(payload.get("url", ""))
        except ValueError as exc:
            self._error(400, str(exc))
            return
        except Exception:
            self._error(400, "الطلب مش صحيح.")
            return
        try:
            self._send_json(build_info(url))
        except ValueError as exc:
            self._error(400, str(exc))
        except Exception as exc:
            text = str(exc)
            if "Sign in to confirm" in text or "not a bot" in text:
                self._error(502, "الموقع رفض الطلب من السيرفر (بيطلب تسجيل دخول). جرّب لينك تاني.")
            elif "larger than max" in text:
                self._error(413, f"الملف أكبر من {MAX_FILESIZE_MB} ميجا.")
            else:
                self._error(502, "مش قادر أجيب الفيديو ده. جرّب لينك تاني.")

    def handle_file(self, url, sel):
        try:
            url = validate_url(url)
        except ValueError as exc:
            self._error(400, str(exc))
            return
        if sel != "audio" and sel != "best" and not re.match(r"^v:\d{3,4}$", sel):
            self._error(400, "اختيار غير معروف.")
            return
        if not SEM.acquire(blocking=False):
            self._error(429, "السيرفر مشغول دلوقتي. جرّب بعد شوية.")
            return
        tmpdir = None
        try:
            path, title = fetch_media(url, sel)
            tmpdir = os.path.dirname(path)
            size = os.path.getsize(path)
            ext = os.path.splitext(path)[1].lstrip(".").lower() or "mp4"
            name = safe_name(title, ext)
            ascii_name = name.encode("ascii", "ignore").decode().strip() or f"video.{ext}"
            quoted = urllib.parse.quote(name)
            self.send_response(200)
            self.send_header("Content-Type", MIME.get(ext, "application/octet-stream"))
            self.send_header("Content-Length", str(size))
            self.send_header(
                "Content-Disposition",
                f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quoted}")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            with open(path, "rb") as fh:
                shutil.copyfileobj(fh, self.wfile, 256 * 1024)
        except ValueError as exc:
            self._error(400, str(exc))
        except BrokenPipeError:
            pass
        except Exception as exc:
            text = str(exc)
            if "larger than max" in text:
                self._error(413, f"الملف أكبر من {MAX_FILESIZE_MB} ميجا.")
            elif "Sign in to confirm" in text or "not a bot" in text:
                self._error(502, "الموقع رفض التحميل من السيرفر. جرّب لينك تاني.")
            else:
                self._error(502, "التحميل فشل. جرّب تاني.")
        finally:
            if tmpdir:
                shutil.rmtree(tmpdir, ignore_errors=True)
            SEM.release()


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


def main():
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    server.daemon_threads = True
    ip = lan_ip()
    print("=" * 46, flush=True)
    print(" vidgrab شغال", flush=True)
    print(f" من الموبايل على نفس الواي فاي:  http://{ip}:{PORT}", flush=True)
    print(f" من نفس الجهاز:                  http://127.0.0.1:{PORT}", flush=True)
    print("=" * 46, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nقفلت السيرفر.", flush=True)


if __name__ == "__main__":
    main()
