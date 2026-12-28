# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with python -m astraforge. No network, account, character or inference API."""

import argparse
import json
import zipfile
from . import __version__
from .mesh import Mesh, read_json, save_json
from .checks import compare, cut, health
from .inspect import pick
from .workflow import apply, inspect_mesh, demo


def main(argv=None):
    cli = argparse.ArgumentParser(prog="astraforge", description=__doc__)
    cli.add_argument("--version", action="version", version=__version__)
    sub = cli.add_subparsers(dest="action", required=True)

    def output(p):
        p.add_argument(
            "--out", required=True, help="New output, existing paths are refused"
        )

    def pixels(p):
        p.add_argument(
            "--size", type=int, default=420, help="Square proof size, 64 to 2048"
        )

    d = sub.add_parser(
        "demo", help="Build a five-panel sail, fit it and make an HTML review"
    )
    output(d)
    pixels(d)
    h = sub.add_parser("stats", help="Mesh identity, area and edge counts")
    h.add_argument("mesh")
    i = sub.add_parser(
        "inspect", help="Orthographic previews, hit maps and an empty recipe"
    )
    i.add_argument("mesh")
    output(i)
    pixels(i)
    i.add_argument(
        "--views",
        nargs="+",
        default=["front", "quarter", "reverse"],
        choices=["front", "quarter", "side", "back", "reverse"],
    )
    p = sub.add_parser(
        "pick", help="Read the visible triangle and nearest corner at a pixel"
    )
    p.add_argument("map")
    p.add_argument("x", type=int)
    p.add_argument("y", type=int)
    e = sub.add_parser(
        "fit", help="Apply reviewed pin targets to an independent mesh copy"
    )
    e.add_argument("mesh")
    e.add_argument("recipe")
    output(e)
    c = sub.add_parser(
        "compare",
        help="Same coordinate frame required. No alignment or unit conversion.",
    )
    c.add_argument("mesh")
    c.add_argument("candidate")
    c.add_argument("--samples", type=int, default=12000)
    output(c)
    r = sub.add_parser(
        "review", help="Compare two meshes under the same cameras and depth scale"
    )
    r.add_argument("mesh")
    r.add_argument("candidate")
    r.add_argument(
        "--views",
        nargs="+",
        default=["front", "quarter", "reverse"],
        choices=["front", "quarter", "side", "back", "reverse"],
    )
    output(r)
    pixels(r)
    s = sub.add_parser("section", help="Cut raw triangle segments at a plane")
    s.add_argument("mesh")
    s.add_argument("--center", nargs=3, type=float, required=True)
    s.add_argument("--normal", nargs=3, type=float, required=True)
    output(s)
    lamp = sub.add_parser(
        "light", help="Inspect geometry with 36 different light directions"
    )
    lamp.add_argument("mesh")
    lamp.add_argument(
        "--view",
        default="quarter",
        choices=["front", "quarter", "side", "back", "reverse"],
    )
    lamp.add_argument(
        "--flat",
        action="store_true",
        help="Use face normals in place of averaged vertex normals",
    )
    lamp.add_argument(
        "--box",
        nargs=4,
        type=float,
        metavar=("X", "Y", "W", "H"),
        help="Normalized scoring rectangle, top-left origin",
    )
    pixels(lamp)
    output(lamp)
    args = cli.parse_args(argv)
    try:
        if hasattr(args, "size") and not 64 <= args.size <= 2048:
            raise ValueError("Size must be 64–2048")
        if args.action == "demo":
            result = demo(args.out, args.size)
        elif args.action == "pick":
            result = pick(args.map, args.x, args.y)
        else:
            mesh = Mesh.read(args.mesh)
            if args.action == "stats":
                result = health(mesh)
            elif args.action == "inspect":
                result = inspect_mesh(mesh, args.out, args.size, args.views)
            elif args.action == "fit":
                result = apply(mesh, read_json(args.recipe), args.out)
            elif args.action == "compare":
                result = compare(mesh, Mesh.read(args.candidate), args.samples)
                save_json(args.out, result)
            elif args.action == "review":
                from .review import review

                result = review(
                    mesh, Mesh.read(args.candidate), args.out, args.size, args.views
                )
            elif args.action == "light":
                from .lighting import sweep

                result = sweep(
                    mesh, args.out, args.size, args.view, args.flat, args.box
                )
            elif args.action == "section":
                info = cut(mesh, args.center, args.normal)
                save_json(args.out, info)
                result = {"segments": len(info["segments"])}
        print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
    except (
        KeyError,
        TypeError,
        ValueError,
        IndexError,
        OSError,
        ImportError,
        zipfile.BadZipFile,
        OverflowError,
    ) as err:
        cli.error(str(err))


if __name__ == "__main__":
    main()
