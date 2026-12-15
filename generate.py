#!/usr/bin/env python3
"""
Make a "head follows the mouse" portrait from one photo.

  python generate.py foto.jpg                 # -> dist/foto/
  python generate.py foto.jpg --name anna --grid 9 --alt "Anna Muster"
  python generate.py foto.jpg --preview       # quick 3x3 check first
  python generate.py hero.jpg --full          # whole photo (hero), only the head moves
  python generate.py --from dist/hero/manifest.json             # same again (uses the mask from the editor)
  python generate.py --from dist/hero/manifest.json --preview   # quick 3x3 check with the same settings

Frames are cached in work/<name>/. If the run stops, start it again: it continues.
"""
import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from lookingportrait.face import landmarks, NoFaceError
from lookingportrait.export import export


def square_crop(img, lmk, zoom, shift_y, work_px):
    """Square around the face (with hair and shoulders), padded if it goes past the photo."""
    x0, y0 = lmk.min(0)
    x1, y1 = lmk.max(0)
    face = max(x1 - x0, y1 - y0)
    side = int(round(face * zoom))
    cx = (x0 + x1) / 2
    cy = (y0 + y1) / 2 + shift_y * face
    left, top = int(round(cx - side / 2)), int(round(cy - side / 2))
    pad = max(0, -left, -top, left + side - img.shape[1], top + side - img.shape[0])
    if pad:
        img = cv2.copyMakeBorder(img, pad, pad, pad, pad, cv2.BORDER_REPLICATE)
        left += pad
        top += pad
    sq = img[top:top + side, left:left + side]
    return cv2.resize(sq, (work_px, work_px), interpolation=cv2.INTER_AREA if side > work_px else cv2.INTER_CUBIC)


def crop_box(img, lmk, zoom, shift_y):
    """The square of square_crop as shares of the photo: [x, y, w, h]. It can reach past the photo."""
    x0, y0 = lmk.min(0)
    x1, y1 = lmk.max(0)
    face = max(x1 - x0, y1 - y0)
    side = int(round(face * zoom))
    left, top = int(round((x0 + x1) / 2 - side / 2)), int(round((y0 + y1) / 2 + shift_y * face - side / 2))
    H, W = img.shape[:2]
    return [round(left / W, 5), round(top / H, 5), round(side / W, 5), round(side / H, 5)]


def fit(img, longest):
    """Scale down so the longest side is at most `longest` (never up)."""
    h, w = img.shape[:2]
    f = longest / max(h, w)
    return img if f >= 1 else cv2.resize(img, (round(w * f), round(h * f)), interpolation=cv2.INTER_AREA)


def eye_point(lmk, shape):
    """Middle between the irises, as shares of the image (0..1)."""
    from lookingportrait.face import IRIS_A, IRIS_B
    x, y = (lmk[IRIS_A] + lmk[IRIS_B]) / 2
    return round(float(x) / shape[1], 4), round(float(y) / shape[0], 4)


RENDER_KEYS = ("grid", "yaw", "pitch", "pitch_up", "eye_x", "eye_y", "zoom", "shift_y", "full", "max_side",
               "smile", "smile_open", "no_blink", "no_detail", "head", "size", "quality", "old_eyes", "eyes",
               "expressions")


def from_manifest(p, a):
    """Use the settings of an earlier export as defaults; options typed on the command line still win."""
    man = json.loads(a.from_.read_text(encoding="utf-8"))
    st = dict(man.get("settings") or {})
    st.update(man.get("next_render") or {})  # values the editor saved for the next render
    if "eyes" in st:
        st.pop("old_eyes", None)  # the newer setting wins
    elif not st.get("old_eyes"):
        st["eyes"] = "photo"  # a head from before the browser gaze keeps its kind of eyes
    defaults = {k: st[k] for k in RENDER_KEYS if k in st}
    defaults["name"] = man.get("name")
    if man.get("alt"):
        defaults["alt"] = man["alt"]
    if st.get("photo"):
        defaults["photo"] = Path(st["photo"])
    if man.get("mask") and (a.from_.parent / man["mask"]).exists():
        defaults["mask"] = a.from_.parent / man["mask"]
    defaults["out"] = a.from_.parent.parent
    p.set_defaults(**defaults)
    b = p.parse_args()
    if b.photo is None and defaults.get("photo"):
        b.photo = defaults["photo"]
    if not b.photo or not Path(b.photo).exists():
        p.error(f"photo {b.photo} not found. Give it: python generate.py PHOTO --from {a.from_}")
    return b


T_START = time.time()


def render_info(a, settings, out_dir, t0):
    """
    What this render was: when, where (server or GPU), how long, which values. The editor shows it («Gerechnet mit»).
    The editor's job queue gives the start time and the place in env (LP_JOB_*); the last 20 renders stay in "history".
    """
    import os
    where = os.environ.get("LP_JOB_DEVICE") or ("gpu" if "cuda" in str(a.device) else "server")
    started = float(os.environ.get("LP_JOB_STARTED") or t0)
    info = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "where": "gpu" if where == "gpu" else "server",
            "gpu": os.environ.get("LP_JOB_GPU") or None, "seconds": round(time.time() - started),
            "preview": bool(a.preview), "settings": {k: v for k, v in settings.items() if k != "photo"},
            "photo": Path(settings.get("photo", "")).name}
    hist = []
    try:
        old = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
        hist = list(old.get("history") or [])
        if old.get("render"):
            hist.insert(0, old["render"])
        elif old.get("settings"):  # made before renders were noted: keep at least its values
            hist.insert(0, {"at": None, "settings": {k: v for k, v in old["settings"].items() if k != "photo"}})
    except (OSError, ValueError):
        pass
    out = {"render": info, "history": hist[:20]}
    try:  # a quick test of a variant belongs to the same photo family in the editor's list
        src = json.loads(Path(a.from_).read_text(encoding="utf-8")) if getattr(a, "from_", None) else {}
        if src.get("variant_of"):
            out["variant_of"] = src["variant_of"]
    except (OSError, ValueError):
        pass
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("photo", type=Path, nargs="?", help="portrait photo (jpg/png/webp), face looking at the camera")
    p.add_argument("--from", dest="from_", type=Path, metavar="MANIFEST",
                   help="render again with the settings (and mask) of an export: dist/<name>/manifest.json. "
                        "Other options given here win.")
    p.add_argument("--mask", type=Path,
                   help="region map (PNG, same aspect as the photo/crop): white = may move, black = stays still. "
                        "Make it in the editor (python edit.py). 'none' = no mask")
    p.add_argument("--name", help="output name (default: file name)")
    p.add_argument("--alt", default="", help="text for screen readers, e.g. 'Portrait von Anna'")
    p.add_argument("--grid", type=int, default=7, help="frames per row/column (7 = 49 frames)")
    p.add_argument("--size", type=int, default=720, help="max pixel size (longest side) of one frame in the export; frames are never scaled up")
    p.add_argument("--quality", type=int, default=80, help="WebP quality 1-100")
    p.add_argument("--yaw", type=float, default=12, help="max head turn left/right in degrees")
    p.add_argument("--pitch", type=float, default=7, help="max head tilt down in degrees")
    p.add_argument("--pitch-up", type=float, default=6,
                   help="max head tilt up in degrees (more gives a double chin line on many photos)")
    p.add_argument("--eye-x", type=float, default=9, help="eye movement left/right (0-20)")
    p.add_argument("--eye-y", type=float, default=6, help="eye movement up/down (0-15)")
    p.add_argument("--zoom", type=float, default=2.6, help="crop size relative to the face (bigger = more shoulders)")
    p.add_argument("--shift-y", type=float, default=-0.12, help="move the crop up (-) or down (+), share of face size")
    p.add_argument("--head", type=float, default=3.6,
                   help="size of the area the AI moves, relative to the face. 3.6 = whole head with hat and hair, "
                        "2.3 = face only (the old way: hair and hat stay still, gives seams at chin and hat)")
    p.add_argument("--smile", type=float, default=0.7, help="smile strength for hover frames, 0 = no smile frames")
    p.add_argument("--smile-open", type=float, default=0,
                   help="how far the lips open in the smile, 0-1. 0 = closed lips (default, looks best), "
                        "1 = the old smile (lips apart, the AI paints blurry grey teeth)")
    p.add_argument("--expressions", default="", metavar="NAMES",
                   help="more faces than the smile, shown like it in the browser (attribute face, or data-lp-mimik on a "
                        "button): brauen (eyebrows up), zwinkern (wink), skeptisch (sceptical), or \"alle\". Several with "
                        "commas. Each one costs about a third more render time; the browser loads it only when it is used. "
                        "See docs/mimik.md")
    p.add_argument("--no-blink", action="store_true", help="no blink frames")
    p.add_argument("--no-detail", action="store_true",
                   help="do not add the photo's fine detail back (faster, softer)")
    p.add_argument("--eyes", choices=("browser", "photo", "model", "old"), default="browser",
                   help="how the eyes are made. browser = the frames get NO gaze (--eye-x/--eye-y count as 0): the "
                        "browser slides the iris itself, always the same piece of the photo, so the eyes never "
                        "flicker (default; needs the body model). The older ways, the AI paints the gaze into every "
                        "frame: photo = the photo's sharp iris is moved, the lids stay the photo's. model = the AI's "
                        "own eye (softer, can show a second lower lid). old = photo detail also inside the eyes "
                        "(a faint second pupil at far turns)")
    p.add_argument("--no-body", action="store_true",
                   help="do not make the body model (hat, long hair, shoulders and wall move a little with the head; "
                        "player attribute body, 0 = off). It costs ~15 s and ~0.5 MB more to load. See docs/koerper.md")
    p.add_argument("--body", action="store_true", help=argparse.SUPPRESS)  # the old switch: the model is always made now
    p.add_argument("--old-eyes", action="store_true",
                   help="the old eye rendering (photo detail also inside the eyes: a faint second "
                        "pupil shows when the eyes look far to a side). Default: the photo's own sharp iris "
                        "is moved to where the AI looks")
    p.add_argument("--device", default="auto", help="auto | cpu | cuda | mps")
    p.add_argument("--out", type=Path, default=Path("dist"))
    p.add_argument("--work", type=Path, default=Path("work"))
    p.add_argument("--fresh", action="store_true", help="ignore cached frames")
    p.add_argument("--preview", action="store_true", help="quick 3x3 grid to check crop and direction")
    p.add_argument("--full", action="store_true",
                   help="keep the whole photo (hero image): only the head area is animated, the rest stays sharp")
    p.add_argument("--max-side", type=int, default=2400, help="--full: scale the photo down to this longest side")
    p.add_argument("--part", default="", metavar="K/N",
                   help="render only every N-th missing pose, starting at K (0..N-1), no export; for several processes "
                        "at once (the GPU worker). Part 0 prepares the folder, the others wait for it.")
    p.add_argument("--only-expressions", action="store_true",
                   help="render only the frames of --expressions (x-<name>_i_j.png) into the work folder, no other frame "
                        "and no export. For a GPU that adds expressions to a portrait whose other frames are already done "
                        "on the server (lookingportrait/gpu_generate.py)")
    p.add_argument("--plan", action="store_true",
                   help="render nothing: print one line 'PLAN {json}' that says which kinds of frames are missing in the "
                        "work folder (\"fresh\": true = the settings changed, every frame is made again)")
    a = p.parse_args()
    if a.from_:
        a = from_manifest(p, a)
    if a.old_eyes:
        a.eyes = "old"
    a.old_eyes = False  # kept only as a short way to say --eyes old
    a.body = not a.no_body or a.eyes == "browser"  # the browser gaze needs the body model
    eye_x, eye_y = (0, 0) if a.eyes == "browser" else (a.eye_x, a.eye_y)
    if a.photo is None:
        p.error("photo is missing (or use --from dist/<name>/manifest.json)")

    if a.preview:
        a.grid = 3
    if a.grid < 2:
        sys.exit("--grid must be 2 or more")
    name = a.name or re.sub(r"[^a-z0-9-]+", "-", a.photo.stem.lower()).strip("-") or "portrait"
    if a.preview and not name.endswith("-preview"):
        name += "-preview"

    img = cv2.imread(str(a.photo))
    if img is None:
        sys.exit(f"Cannot read {a.photo}")
    img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    try:
        lmk = photo_lmk = landmarks(img)
        work_img = fit(img, a.max_side) if a.full else square_crop(img, lmk, a.zoom, a.shift_y, 1024)
        lmk = landmarks(work_img)
    except NoFaceError as e:
        sys.exit(str(e))

    settings = {k: getattr(a, k) for k in ("grid", "yaw", "pitch", "pitch_up", "eye_x", "eye_y", "zoom", "shift_y",
                                            "full", "max_side", "smile", "smile_open", "no_blink", "no_detail", "head", "eyes")}
    region = None
    if a.mask and str(a.mask) != "none":
        m = cv2.imread(str(a.mask), cv2.IMREAD_GRAYSCALE)
        if m is None:
            sys.exit(f"Cannot read mask {a.mask}")
        H, W = work_img.shape[:2]
        region = cv2.resize(m, (W, H), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
        if region.max() < 0.01:
            sys.exit(f"Mask {a.mask} is all black: nothing may move")
        settings["mask"] = hashlib.sha1(a.mask.read_bytes()).hexdigest()[:12]
    settings["version"] = 12  # bump when the renderer changes, so old frames are made again
    settings["photo"] = str(a.photo.resolve())
    frames = a.work / name
    frames.mkdir(parents=True, exist_ok=True)
    stamp = frames / "settings.json"
    part_k, part_n = (int(x) for x in a.part.split("/")) if a.part else (0, 1)
    n = a.grid
    from lookingportrait.export import EXPRESSIONS, expressions
    asked = expressions(a.expressions)
    mimik = [] if a.preview or n % 2 == 0 else asked  # they need the smooth mode (odd grid)
    kinds = ["open"] + ([] if a.no_blink else ["blink"]) + (["smile"] if a.smile else []) + ["x-" + k for k in mimik]
    path = lambda kind, i, j: frames / (f"{i}_{j}.png" if kind == "open" else f"{kind}_{i}_{j}.png")
    if a.plan:  # what a render would have to make (nothing is changed)
        fresh = a.fresh or not stamp.exists() or json.loads(stamp.read_text()) != settings
        missing = [k for k in kinds if fresh or not all(path(k, i, j).exists() for i in range(n) for j in range(n))]
        print("PLAN " + json.dumps({"name": name, "fresh": fresh, "kinds": kinds, "missing": missing}), flush=True)
        return
    if part_k > 0:  # part 0 cleans the folder and writes the stamp: wait for it
        while not (frames / "source.png").exists():
            time.sleep(0.5)
    elif a.fresh or not stamp.exists() or json.loads(stamp.read_text()) != settings:
        for f in [*frames.glob("*.png"), *frames.glob("*.npy")]:
            f.unlink()
        stamp.write_text(json.dumps(settings, indent=2))
    if part_k == 0:
        tmp = frames / "source.tmp.png"
        cv2.imwrite(str(tmp), cv2.cvtColor(work_img, cv2.COLOR_RGB2BGR))
        tmp.replace(frames / "source.png")

    from lookingportrait.render import Renderer  # heavy import, only now
    # bigger area: the model sees (and moves) hair and hat too; shift it up a bit for the top of the head
    r = Renderer(work_img, lmk, a.device, detail=not a.no_detail, crop_scale=a.head,
                 crop_y=-0.125 - 0.12 * max(0.0, a.head - 2.3), region=region, clean_eyes=a.eyes != "old",
                 smile_open=a.smile_open, eye_mode="photo" if a.eyes == "browser" else a.eyes)
    H, W = work_img.shape[:2]
    if a.full:
        bx, by, bw, bh = r.patch_box()
        cv2.imwrite(str(frames / "poster.png"), cv2.cvtColor(work_img, cv2.COLOR_RGB2BGR))
    else:
        bx, by, bw, bh = 0, 0, W, H
    ex, ey = eye_point(lmk, work_img.shape)
    layout = {
        "eye": [ex, ey],
        "ratio": [W, H],
        "patch": [round(bx / W, 5), round(by / H, 5), round(bw / W, 5), round(bh / H, 5)],
        "patch_px": [bx, by, bw, bh],
    }
    if a.only_expressions:  # the other frames are somewhere else (on the server): make only the faces here
        kinds = ["x-" + k for k in mimik]
    poses = [(i, j) for i in range(n) for j in range(n)][part_k::part_n]  # split before the check: parts never overlap
    todo = [(i, j) for i, j in poses if not all(path(k, i, j).exists() for k in kinds)]
    print(f"{name}: {n}x{n} poses x {len(kinds)} ({', '.join(kinds)}) on {r.device}, {len(todo)} to render", flush=True)
    t0 = time.time()
    for k, (i, j) in enumerate(todo, 1):
        look_x, look_y = j / (n - 1) * 2 - 1, i / (n - 1) * 2 - 1
        pitch = a.pitch_up if look_y < 0 else a.pitch
        need = [kd for kd in kinds if not path(kd, i, j).exists()]
        if need and all(kd.startswith("x-") for kd in need):  # only expressions are missing (added later): the rest stays
            imgs = {kd: r.render(look_x, look_y, a.yaw, pitch, eye_x, eye_y, express=kd[2:]) for kd in need}
        else:
            need, imgs = kinds, r.pose(look_x, look_y, a.yaw, pitch, eye_x, eye_y, blink="blink" in kinds, smile=a.smile, express=mimik)
        for kind in need:
            if kind == "blink":  # where the blink changes the frame (for the eye strip in the export)
                np.save(frames / f"blink_alpha_{i}_{j}.npy", (imgs["blink_alpha"][by:by + bh, bx:bx + bw] * 255).astype(np.uint8))
            tmp = frames / f"{kind}_{i}_{j}.tmp.png"
            cv2.imwrite(str(tmp), cv2.cvtColor(imgs[kind][by:by + bh, bx:bx + bw], cv2.COLOR_RGB2BGR))
            tmp.replace(path(kind, i, j))  # atomic: a stopped run never leaves a broken frame
        left = (time.time() - t0) / k * (len(todo) - k)
        print(f"  [{k}/{len(todo)}] {i}_{j}  ~{left:.0f}s left", flush=True)
    if a.part or a.only_expressions:
        return  # the caller exports when all parts are done

    if region is not None:  # keep the mask next to the export, so the editor shows it and --from finds it again
        (a.out / name).mkdir(parents=True, exist_ok=True)
        mask_name = f"{name}-mask.png"
        if a.mask.resolve() != (a.out / name / mask_name).resolve():
            (a.out / name / mask_name).write_bytes(a.mask.read_bytes())
        layout["mask"] = mask_name
    settings["size"], settings["quality"], settings["body"] = a.size, a.quality, bool(a.body)
    if asked:  # not part of the stamp above: adding an expression later keeps the frames that are done.
        # A quick test (--preview) makes no faces but keeps the wish: the full render after it makes them.
        settings["expressions"] = "alle" if set(asked) == set(EXPRESSIONS) else ",".join(asked)
    if not a.full:  # where the square sits in the photo (a video made from the photo is laid exactly over it)
        layout["crop"] = crop_box(img, photo_lmk, a.zoom, a.shift_y)
    m = export(frames, a.out / name, name, n, a.size, a.quality, a.alt, layout,
               {"settings": settings, **render_info(a, settings, a.out / name, T_START)}, mimik)
    from lookingportrait import body
    if a.body:  # after the export: it removes pictures it does not know
        from lookingportrait.export import write_pages
        print("Körper-Modell …", flush=True)
        try:
            m["body"] = body.build(frames, a.out / name, n, layout["patch"], a.eyes == "browser",
                                   log=lambda t: print("  " + t, flush=True))
            m.setdefault("player", {}).setdefault("body", 1)  # show it at once; the editor's slider turns it down or off
        except Exception as e:  # the head itself is fine without it
            print(f"  Körper-Modell ging nicht: {e}", flush=True)
            body.clean(a.out / name)
        write_pages(a.out / name, m)
    else:
        body.clean(a.out / name)
    print(f"\nDone: {a.out / name}/  ({m['bytes'] / 1e6:.1f} MB sprite)")
    print(f"  open {a.out / name}/standalone.html to test")


if __name__ == "__main__":
    main()
