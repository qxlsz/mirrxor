"""The Mac icon artwork is the same emblem as the web favicon, and is symmetric left to right."""
import re
import unittest
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent.parent
SVG = "{http://www.w3.org/2000/svg}"


def shapes(path):
    group = ElementTree.parse(path).getroot().find(SVG + "g")
    return group, [(p.get("fill"), [tuple(map(float, xy.split(","))) for xy in p.get("points").split()])
                   for p in group.findall(SVG + "polygon")]


class IconArtwork(unittest.TestCase):
    def test_mac_icon_matches_the_web_favicon(self):
        _, mac = shapes(ROOT / "mac_app/assets/MirrXor-icon.svg")
        _, web = shapes(ROOT / "webapp/public/favicon.svg")
        self.assertEqual(mac, web)
        self.assertEqual([fill for fill, _ in mac], ["#ffffff"] * 4 + ["#e53945"])

    def test_emblem_is_bilaterally_symmetric_with_45_degree_diagonals(self):
        _, mac = shapes(ROOT / "mac_app/assets/MirrXor-icon.svg")
        points = {point for _, polygon in mac for point in polygon}
        self.assertEqual(points, {(512 - x, y) for x, y in points})
        for _, polygon in mac:
            for (ax, ay), (bx, by) in zip(polygon, polygon[1:] + polygon[:1]):
                self.assertTrue(ax == bx or ay == by or abs(ax - bx) == abs(ay - by), (ax, ay, bx, by))

    def test_artwork_is_centred_and_in_the_form_the_build_script_reads(self):
        root = ElementTree.parse(ROOT / "mac_app/assets/MirrXor-icon.svg").getroot()
        self.assertEqual(root.get("viewBox"), "0 0 1024 1024")
        rect = root.find(SVG + "rect")
        self.assertEqual(float(rect.get("x")) * 2 + float(rect.get("width")), 1024)
        self.assertEqual(float(rect.get("y")) * 2 + float(rect.get("height")), 1024)
        group, _ = shapes(ROOT / "mac_app/assets/MirrXor-icon.svg")
        dx, dy, zoom = map(float, re.fullmatch(
            r"translate\(([\d.]+) ([\d.]+)\) scale\(([\d.]+)\)", group.get("transform")).groups())
        self.assertEqual((dx + 256 * zoom, dy + 256 * zoom), (512, 512))
        self.assertEqual(len(list(root)), 3)


if __name__ == "__main__":
    unittest.main()
