"""Relative scale registry, proportion registry and programmatic scale charts.

Heights are creative decisions (approved per character); pixel measurements
from approved references only supply *within-character* ratios. Charts are
assembled from approved cutouts with ONE uniform scale factor per image, on a
common ground line. Nothing is stretched along a single axis.
"""
from __future__ import annotations

import html
import os
import pathlib

from .assets import AssetRegistry
from .media import dominant_colors, foreground_bbox
from .util import StudioError, atomic_write_json, atomic_write_text, now, read_json

ANCHOR_UNITS = 100.0


class ScaleRegistry:
    def __init__(self, series):
        self.series = series
        self.ws = series.ws
        self.assets = AssetRegistry(series)
        self.path = series.dir / "registries" / "scale.json"

    def doc(self) -> dict:
        return read_json(self.path, default={"rev": 0, "anchor_id": None, "units": ANCHOR_UNITS, "entries": {}, "charts": []})

    def _save(self, d: dict) -> None:
        if d.get("rev", 0) == 0 and not self.path.exists():
            d.pop("rev", None)
            self.ws.save_doc(self.path, d, new=True)
        else:
            self.ws.save_doc(self.path, d)

    def anchor(self) -> str:
        a = self.series.setting("characters", "anchor_character_id")
        if not a:
            raise StudioError("NO_ANCHOR", "No anchor character confirmed in setup (characters.anchor_character_id).")
        return a

    def measure(self, aid: str, actor: str, *, slot: str = "view.front", anatomical_top: int | None = None,
                eye_level: int | None = None, chin: int | None = None, shoulder_left: int | None = None,
                shoulder_right: int | None = None) -> dict:
        actor = self.ws.require_role(actor, "producer")
        a = self.assets.get(aid)
        if a["type"] != "character":
            raise StudioError("INVALID_TYPE", "Scale measurement applies to characters.")
        if slot not in a["slots"] or not a["slots"][slot]["approved_version"]:
            slot = "master"
        ref = self.assets.approved_ref(aid, slot)
        path = self.assets.resolve_ref(ref)["path"]
        bb = foreground_bbox(path)
        ground = bb["bottom"]
        sil_top = bb["top"]
        anat_top = anatomical_top if anatomical_top is not None else sil_top
        if not (sil_top <= anat_top < ground):
            raise StudioError("INVALID_VALUE", "anatomical_top must lie between the silhouette top and the ground line.")
        anat_px = ground - anat_top + 1
        m = {"ref": ref, "bbox": bb, "ground_px": ground, "silhouette_top_px": sil_top, "anatomical_top_px": anat_top,
             "anatomical_height_px": anat_px, "silhouette_height_px": bb["height_px"],
             "anatomical_top_source": "manual" if anatomical_top is not None else "bbox (no extensions declared)",
             "measured_by": actor, "measured_at": now()}
        ratios = {"silhouette_to_anatomical": round(bb["height_px"] / anat_px, 4)}
        if eye_level is not None:
            ratios["eye_level_fraction"] = round((ground - eye_level) / anat_px, 4)
        if chin is not None:
            ratios["head_to_body_ratio"] = round((chin - anat_top) / anat_px, 4)
            ratios["heads_tall"] = round(anat_px / max(1, chin - anat_top), 3)
        if shoulder_left is not None and shoulder_right is not None:
            ratios["shoulder_width_fraction"] = round(abs(shoulder_right - shoulder_left) / anat_px, 4)
        if bb["touches_edge"]:
            m["warning"] = "subject touches the image edge; silhouette may be cropped"
        with self.ws.lock(actor):
            d = self.doc()
            d["anchor_id"] = self.anchor()
            e = d["entries"].setdefault(aid, {"status": "unmeasured", "relative_height_units": None})
            e["measurement"] = m
            e["ratios"] = ratios
            if e["status"] == "approved":
                e["status"] = "needs_review"
            elif e["relative_height_units"] is not None:
                e["status"] = "proposed"
            if aid == d["anchor_id"]:
                e["relative_height_units"] = ANCHOR_UNITS
                e["status"] = "proposed" if e["status"] != "needs_review" else e["status"]
            self._save(d)
            self.ws.audit(actor, "scale.measure", f"{self.series.id}/{aid}", {"ref": ref})
        return e

    def set_height(self, aid: str, units: float, actor: str) -> dict:
        actor = self.ws.require_role(actor, "producer")
        with self.ws.lock(actor):
            d = self.doc()
            d["anchor_id"] = self.anchor()
            if aid == d["anchor_id"] and units != ANCHOR_UNITS:
                raise StudioError("ANCHOR_FIXED", f"The anchor character is always {ANCHOR_UNITS:g} units.")
            if units <= 0:
                raise StudioError("INVALID_VALUE", "Relative height must be positive.")
            e = d["entries"].setdefault(aid, {"status": "unmeasured"})
            e.update(relative_height_units=float(units), status="proposed", proposed_by=actor, proposed_at=now())
            self._save(d)
            self.ws.audit(actor, "scale.set_height", f"{self.series.id}/{aid}", {"units": units})
        return e

    def approve(self, aid: str, actor: str) -> dict:
        actor = self.ws.require_role(actor, "approver")
        with self.ws.lock(actor):
            d = self.doc()
            e = d["entries"].get(aid)
            if not e or not e.get("measurement") or e.get("relative_height_units") is None:
                raise StudioError("INCOMPLETE", f"'{aid}' needs a measurement and a relative height before approval.")
            e.update(status="approved", approved_by=actor, approved_at=now())
            u = e["relative_height_units"]
            r = e["ratios"]
            e["derived_units"] = {"anatomical": u, "silhouette": round(u * r["silhouette_to_anatomical"], 2)}
            if "eye_level_fraction" in r:
                e["derived_units"]["eye_level"] = round(u * r["eye_level_fraction"], 2)
            if "shoulder_width_fraction" in r:
                e["derived_units"]["shoulder_width"] = round(u * r["shoulder_width_fraction"], 2)
            self._save(d)
            self.ws.audit(actor, "scale.approve", f"{self.series.id}/{aid}", {"units": u})
        return e

    # ---------------- chart ----------------
    def chart(self, actor: str, *, include: list[str] | None = None, grid: bool = True,
              px_per_unit: float = 6.0) -> dict:
        actor = self.ws.require_role(actor, "producer")
        d = self.doc()
        roster = [c["id"] for c in (self.series.setting("characters", "roster") or [])]
        ids = include or roster
        not_ready = [i for i in ids if d["entries"].get(i, {}).get("status") != "approved"]
        if not_ready:
            raise StudioError("INCOMPLETE", "Every charted character needs an approved scale entry.", not_ready=not_ready)
        placements, x = [], 40.0
        max_units = max(d["entries"][i]["derived_units"]["silhouette"] for i in ids)
        baseline = 60 + max_units * px_per_unit
        for i in ids:
            e = d["entries"][i]
            m = e["measurement"]
            ref = self.assets.resolve_ref(m["ref"])
            s = (e["relative_height_units"] * px_per_unit) / m["anatomical_height_px"]   # ONE factor, both axes
            bb = m["bbox"]
            w_img, h_img = bb["image_width"] * s, bb["image_height"] * s
            left = x - bb["left"] * s
            top = baseline - (m["ground_px"] + 1) * s
            placements.append({"id": i, "ref": m["ref"], "path": ref["path"], "scale": s, "x": left, "y": top,
                               "width": w_img, "height": h_img, "subject_width": bb["width_px"] * s,
                               "anatomical_units": e["relative_height_units"],
                               "silhouette_units": e["derived_units"]["silhouette"]})
            x += bb["width_px"] * s + 40
        W, H = x + 20, baseline + 70
        version = len(d.get("charts", [])) + 1
        out_dir = self.series.dir / "registries" / "charts"
        out_dir.mkdir(parents=True, exist_ok=True)
        svg_path = out_dir / f"scale-chart-v{version:02d}.svg"
        atomic_write_text(svg_path, self._svg(placements, W, H, baseline, px_per_unit, grid, max_units, svg_path.parent))
        png_path = None
        try:
            from PIL import Image  # type: ignore
            canvas = Image.new("RGBA", (int(W), int(H)), (255, 255, 255, 255))
            for p in placements:
                with Image.open(p["path"]) as im:
                    im = im.convert("RGBA").resize((max(1, round(p["width"])), max(1, round(p["height"]))))
                    canvas.alpha_composite(im, (round(p["x"]), round(p["y"])))
            png_path = out_dir / f"scale-chart-v{version:02d}.png"
            canvas.convert("RGB").save(png_path)
        except ImportError:
            pass
        rec = {"version": version, "svg": str(svg_path.relative_to(self.ws.root)),
               "png": str(png_path.relative_to(self.ws.root)) if png_path else None,
               "px_per_unit": px_per_unit, "placements": [{k: v for k, v in p.items() if k != "path"} for p in placements],
               "created_by": actor, "created_at": now(), "status": "candidate",
               "note": "Assembled programmatically; uniform scale per image; common ground line."}
        with self.ws.lock(actor):
            d = self.doc()
            d.setdefault("charts", []).append(rec)
            self._save(d)
            self.ws.audit(actor, "scale.chart", self.series.id, {"version": version})
        return rec

    @staticmethod
    def _svg(pl, W, H, baseline, ppu, grid, max_units, base_dir) -> str:
        out = [f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
               f'width="{W:.0f}" height="{H:.0f}" viewBox="0 0 {W:.1f} {H:.1f}">',
               f'<rect width="100%" height="100%" fill="#ffffff"/>']
        if grid:
            u = 0
            while u <= max_units + 10:
                y = baseline - u * ppu
                strong = u % 50 == 0
                out.append(f'<line x1="0" x2="{W:.1f}" y1="{y:.1f}" y2="{y:.1f}" stroke="{"#888" if strong else "#ddd"}" stroke-width="{1.2 if strong else 0.6}"/>')
                out.append(f'<text x="4" y="{y - 2:.1f}" font-size="10" fill="#666">{u}</text>')
                u += 10
        for p in pl:
            href = html.escape(os.path.relpath(p["path"], base_dir))
            out.append(f'<image x="{p["x"]:.2f}" y="{p["y"]:.2f}" width="{p["width"]:.2f}" height="{p["height"]:.2f}" '
                       f'preserveAspectRatio="none" href="{href}" xlink:href="{href}"/>')
            cx = p["x"] + (p["width"] / 2)
            out.append(f'<text x="{cx:.1f}" y="{baseline + 18:.1f}" font-size="13" text-anchor="middle" '
                       f'font-family="sans-serif">{html.escape(p["id"])}</text>')
            out.append(f'<text x="{cx:.1f}" y="{baseline + 34:.1f}" font-size="11" text-anchor="middle" fill="#444" '
                       f'font-family="sans-serif">{p["anatomical_units"]:g} u (silhouette {p["silhouette_units"]:g})</text>')
        out.append(f'<line x1="0" x2="{W:.1f}" y1="{baseline:.1f}" y2="{baseline:.1f}" stroke="#000" stroke-width="2"/>')
        out.append("</svg>")
        return "\n".join(out)


def build_registries(series, actor: str) -> dict:
    """Color bible, material/texture guide, lighting guide and proportion registry from approved data."""
    actor = series.ws.require_role(actor, "producer")
    reg = AssetRegistry(series)
    scale = ScaleRegistry(series).doc()
    out_dir = series.dir / "registries"
    colors, materials = {}, {}
    for a in reg.list():
        entry = {"name": a["name"], "type": a["type"],
                 "declared": {k: a["profile"].get(k) for k in ("primary_colors", "secondary_colors", "colors") if a["profile"].get(k)}}
        m = a["slots"].get("master", {})
        if m.get("approved_version"):
            ref = f"{a['id']}/master@v{m['approved_version']}"
            try:
                entry["sampled_swatches"] = dominant_colors(reg.resolve_ref(ref)["path"])
                entry["sampled_from"] = ref
            except StudioError as e:
                entry["sampling_error"] = e.message
        colors[a["id"]] = entry
        if a["profile"].get("materials"):
            materials[a["id"]] = {"name": a["name"], "materials": a["profile"]["materials"]}
    lighting = {"rendering_conventions": series.setting("visual_direction", "rendering_conventions"),
                "environments": {a["id"]: a["profile"].get("lighting_conditions") for a in reg.list("environment")}}
    proportions = {k: {"relative_height_units": e.get("relative_height_units"), "ratios": e.get("ratios"),
                       "derived_units": e.get("derived_units"), "status": e.get("status")}
                   for k, e in scale.get("entries", {}).items()}
    docs = {"color-bible.json": {"generated_at": now(), "note": "Sampled swatches are estimates from lit images.",
                                 "assets": colors},
            "material-guide.json": {"generated_at": now(), "assets": materials},
            "lighting-guide.json": {"generated_at": now(), **lighting},
            "proportion-registry.json": {"generated_at": now(), "anchor_id": scale.get("anchor_id"),
                                         "anchor_units": ANCHOR_UNITS, "characters": proportions}}
    with series.ws.lock(actor):
        for name, doc in docs.items():
            atomic_write_json(out_dir / name, doc)
        series.ws.audit(actor, "registries.build", series.id, {"files": sorted(docs)})
    return {"written": [str((out_dir / n).relative_to(series.ws.root)) for n in docs]}
