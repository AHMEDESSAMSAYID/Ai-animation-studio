"""Contact sheets assembled from APPROVED individual references (never generated)."""
from __future__ import annotations

import html
import os

from .assets import AssetRegistry, requirements
from .util import StudioError, atomic_write_text, now


def contact_sheet(series, aid: str, actor: str, group: str | None = None, cell: int = 320) -> dict:
    series.ws.require_role(actor, "producer")
    reg = AssetRegistry(series)
    a = reg.get(aid)
    items = []
    for name, s in a["slots"].items():
        if group and not name.startswith(group):
            continue
        if s["approved_version"]:
            v = s["versions"][s["approved_version"] - 1]
            items.append((name, v, str(series.ws.root / v["file"])))
    if not items:
        raise StudioError("NOTHING_APPROVED", "No approved references to assemble.")
    cols = min(6, len(items))
    rows = (len(items) + cols - 1) // cols
    W, H = cols * cell, rows * (cell + 30) + 40
    out_dir = series.dir / "registries" / "sheets"
    out_dir.mkdir(parents=True, exist_ok=True)
    n = len(list(out_dir.glob(f"{aid}-{group or 'all'}-v*.svg"))) + 1
    svg_path = out_dir / f"{aid}-{group or 'all'}-v{n:02d}.svg"
    labels = requirements()["labels_ar"]
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
             '<rect width="100%" height="100%" fill="#f4f4f4"/>',
             f'<text x="12" y="26" font-size="18" font-family="sans-serif">{html.escape(a["name"])} — {html.escape(aid)} '
             f'(identity v{a["identity"]["version"]})</text>']
    for i, (name, v, path) in enumerate(items):
        r, c = divmod(i, cols)
        x, y = c * cell, 40 + r * (cell + 30)
        scale = min((cell - 20) / v["width"], (cell - 20) / v["height"])   # uniform
        w, h = v["width"] * scale, v["height"] * scale
        href = html.escape(os.path.relpath(path, out_dir))
        parts.append(f'<image x="{x + (cell - w) / 2:.1f}" y="{y + (cell - h) / 2:.1f}" width="{w:.1f}" height="{h:.1f}" href="{href}"/>')
        parts.append(f'<text x="{x + cell / 2:.1f}" y="{y + cell + 18:.1f}" font-size="13" text-anchor="middle" '
                     f'font-family="sans-serif">{html.escape(labels.get(name, name))} · v{v["version"]}</text>')
    parts.append("</svg>")
    atomic_write_text(svg_path, "\n".join(parts))
    png = None
    try:
        from PIL import Image, ImageDraw  # type: ignore
        canvas = Image.new("RGB", (W, H), (244, 244, 244))
        d = ImageDraw.Draw(canvas)
        for i, (name, v, path) in enumerate(items):
            r, c = divmod(i, cols)
            x, y = c * cell, 40 + r * (cell + 30)
            with Image.open(path) as im:
                im = im.convert("RGBA")
                im.thumbnail((cell - 20, cell - 20))
                canvas.paste(im, (int(x + (cell - im.width) / 2), int(y + (cell - im.height) / 2)), im)
            d.text((x + 10, y + cell + 4), f"{name} v{v['version']}", fill=(0, 0, 0))
        png = svg_path.with_suffix(".png")
        canvas.save(png)
    except ImportError:
        pass
    if group is None:
        from .util import read_json, sha256_file
        idx_path = out_dir / "index.json"
        files = [svg_path] + ([png] if png else [])
        with series.ws.lock(actor):
            idx = read_json(idx_path, default={"assets": {}})
            idx["assets"].setdefault(aid, []).append({
                "svg": str(svg_path.relative_to(series.ws.root)), "png": str(png.relative_to(series.ws.root)) if png else None,
                "items": sorted(f"{aid}/{n}@v{v['version']}" for n, v, _ in items),
                "identity_version": a["identity"]["version"], "created_by": actor, "created_at": now(),
                "file_hashes": {str(f.relative_to(series.ws.root)): sha256_file(f) for f in files}})
            series.ws.save_doc(idx_path, idx, new=not idx_path.exists())
    series.ws.audit(actor, "asset.contact_sheet", f"{series.id}/{aid}", {"file": svg_path.name})
    return {"svg": str(svg_path), "png": str(png) if png else None, "items": [f"{aid}/{n}@v{v['version']}" for n, v, _ in items],
            "created_at": now()}
