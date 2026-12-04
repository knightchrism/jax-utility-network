"""The published map keeps every Folium layer, without the inline GeoJSON blob."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from jaxnet.slim_map import publish_map, slim_saved_map

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
WEB = ROOT / "web"

# Counts read from the Folium page before externalizing. Empty layers are omitted.
EXPECTED_COUNTS = {
    "real-parcels-fdor.geojson": 2789,
    "real-transmission-hifld.geojson": 3,
    "synthetic-water-mains.geojson": 1418,
    "synthetic-valves.geojson": 848,
    "real-hydrants-coj-jea.geojson": 206,
    "isolation-trace-break-wm00645.geojson": 5,
    "isolation-affected-parcels.geojson": 5,
    "synthetic-feeder-fdr-101.geojson": 183,
    "synthetic-feeder-fdr-102.geojson": 139,
    "synthetic-feeder-fdr-103.geojson": 94,
    "synthetic-transformers.geojson": 629,
    "synthetic-fuses.geojson": 82,
    "outage-fu0004-customers.geojson": 139,
    "synthetic-substation.geojson": 1,
    "synthetic-sewer-mains.geojson": 611,
    "synthetic-manholes.geojson": 616,
    "sewer-downstream-trace.geojson": 32,
    "synthetic-lift-stations.geojson": 3,
    "real-septic-phase-out-areas-coj.geojson": 4,
    "real-osm-power-lines-duval.geojson": 1712,
    "real-osm-substations-duval.geojson": 117,
    "northside-hydrant-distance-real.geojson": 2671,
    "northside-parcels-gt-500-ft-from-hydrant.geojson": 342,
    "northside-real-hydrants.geojson": 318,
}

# Tooltip fields the page still has to show. Layers with no tooltip keep no properties.
EXPECTED_FIELDS = {
    "real-parcels-fdor.geojson": ["PARCEL_ID", "PHY_ADDR1"],
    "real-transmission-hifld.geojson": ["ID", "OWNER", "VOLTAGE"],
    "synthetic-water-mains.geojson": ["main_id", "diameter_in", "material", "install_year", "qc_injected"],
    "synthetic-valves.geojson": ["valve_id", "qc_injected"],
    "real-hydrants-coj-jea.geojson": ["Hydrant_ID", "Facility_Owner"],
    "isolation-trace-break-wm00645.geojson": [],
    "isolation-affected-parcels.geojson": ["PARCEL_ID", "PHY_ADDR1"],
    "synthetic-feeder-fdr-101.geojson": ["seg_id", "feeder_id", "phase", "kind"],
    "synthetic-feeder-fdr-102.geojson": ["seg_id", "feeder_id", "phase", "kind"],
    "synthetic-feeder-fdr-103.geojson": ["seg_id", "feeder_id", "phase", "kind"],
    "synthetic-transformers.geojson": ["xfmr_id", "feeder_id", "phase", "kva", "n_customers"],
    "synthetic-fuses.geojson": ["fuse_id", "feeder_id", "amps"],
    "outage-fu0004-customers.geojson": ["PARCEL_ID", "PHY_ADDR1"],
    "synthetic-substation.geojson": ["sub_id", "name", "tie_hifld_id"],
    "synthetic-sewer-mains.geojson": ["main_id", "diameter_in", "slope_pct", "us_invert_ft", "ds_invert_ft", "lift_station", "qc_injected"],
    "synthetic-manholes.geojson": ["mh_id", "rim_ft", "invert_ft", "depth_ft", "lift_station"],
    "sewer-downstream-trace.geojson": [],
    "synthetic-lift-stations.geojson": ["ls_id", "name"],
    "real-septic-phase-out-areas-coj.geojson": [],
    "real-osm-power-lines-duval.geojson": ["osm_id", "power", "voltage", "operator"],
    "real-osm-substations-duval.geojson": ["osm_id", "name", "operator", "voltage"],
    "northside-hydrant-distance-real.geojson": ["PARCEL_ID", "PHY_ADDR1", "dist_hydrant_ft"],
    "northside-parcels-gt-500-ft-from-hydrant.geojson": ["PARCEL_ID", "PHY_ADDR1", "dist_hydrant_ft"],
    "northside-real-hydrants.geojson": ["Hydrant_ID", "Facility_Owner"],
}

FIXTURE = """<!DOCTYPE html>
<html>
<head>
    <script src="https://cdn.jsdelivr.net/npm/leaflet@1.9.3/dist/leaflet.js"></script>
    <script src="https://code.jquery.com/jquery-3.7.1.min.js"></script>
    <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/leaflet@1.9.3/dist/leaflet.css"/>
    <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/bootstrap@5.2.2/dist/css/bootstrap.min.css"/>
    <style>
        .foliumtooltip { }
        .foliumtooltip table{ margin: auto; }
    </style>
    <style>
        .foliumtooltip { }
        .foliumtooltip table{ margin: auto; }
    </style>
</head>
<body>
    <div id="map_x"></div>
</body>
<script>
    var map_x = L.map("map_x", {center: [30.3, -81.7], zoom: 15});
    function geo_json_aaa_add (data) { geo_json_aaa.addData(data); }
    geo_json_aaa_add({"features": [{"type": "Feature", "id": "0", "geometry": {"type": "Point", "coordinates": [-81.7032373704845, 30.309674474001703]}, "properties": {"keep": "yes", "drop": "secret"}}]});
    geo_json_aaa.bindTooltip(function(layer){
        let fields = ["keep"];
        let aliases = ["keep"];
        return layer.feature.properties[fields[0]];
    }, {"sticky": true, "className": "foliumtooltip"});
    geo_json_aaa.addTo(feature_group_fg1);
    function geo_json_bbb_add (data) { geo_json_bbb.addData(data); }
    geo_json_bbb_add({"features": [{"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[-81.111111111, 30.222222222], [-81.100000000, 30.200000000]]}, "properties": {"secret": "no-tooltip"}}]});
    geo_json_bbb.addTo(feature_group_fg2);
    var layer_control_x_layers = {
        overlays : {
            "Layer One" : feature_group_fg1,
            "Layer Two" : feature_group_fg2,
        },
    };
    L.control.layers(null, layer_control_x_layers.overlays, {"collapsed": false});
</script>
</html>
"""


def _coordinate_arrays(text: str):
    """Raw GeoJSON coordinate arrays, so precision is checked on geometry only."""
    key = '"coordinates":'
    start = 0
    while True:
        found = text.find(key, start)
        if found < 0:
            break
        index = found + len(key)
        while index < len(text) and text[index] in " \n\r\t":
            index += 1
        if index >= len(text) or text[index] != "[":
            start = index
            continue
        depth = 0
        end = index
        while end < len(text):
            if text[end] == "[":
                depth += 1
            elif text[end] == "]":
                depth -= 1
                if depth == 0:
                    yield text[index:end + 1]
                    break
            end += 1
        start = end + 1


class SlimFixtureTests(unittest.TestCase):
    def test_externalize_rounds_coords_and_keeps_only_tooltip_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "index.html"
            page.write_text(FIXTURE)
            stats = slim_saved_map(page)
            self.assertEqual(stats["layers"], 2)
            self.assertEqual(stats["features"], 2)
            text = page.read_text()
            self.assertNotIn("code.jquery.com", text)
            self.assertNotIn("bootstrap.bundle.min.js", text)
            self.assertIn("bootstrap@5.2.2/dist/css/bootstrap.min.css", text)
            self.assertIn("leaflet@1.9.3/dist/leaflet.js", text)
            self.assertIn("leaflet@1.9.3/dist/leaflet.css", text)
            self.assertEqual(text.count(".foliumtooltip {"), 1)
            self.assertIn('gkLoad("map-data/layer-one.geojson", geo_json_aaa_add);', text)
            self.assertIn('gkLoad("map-data/layer-two.geojson", geo_json_bbb_add);', text)
            self.assertNotIn('"features"', text)
            one = json.loads((Path(tmp) / "map-data" / "layer-one.geojson").read_text())
            self.assertEqual(one["features"][0]["properties"], {"keep": "yes"})
            self.assertNotIn("id", one["features"][0])
            self.assertEqual(one["features"][0]["geometry"]["coordinates"], [-81.703237, 30.309674])
            two = json.loads((Path(tmp) / "map-data" / "layer-two.geojson").read_text())
            self.assertEqual(two["features"][0]["properties"], {})
            raw = (Path(tmp) / "map-data" / "layer-two.geojson").read_text()
            self.assertIn("-81.111111", raw)
            self.assertIn("-81.1,", raw)
            self.assertNotIn("secret", raw)
            again = slim_saved_map(page)
            self.assertEqual(again["layers"], 0)
            self.assertTrue((Path(tmp) / "map-data" / "layer-one.geojson").exists())

    def test_publish_mirrors_html_and_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            web = root / "web"
            docs = root / "docs"
            web.mkdir()
            page = web / "index.html"
            page.write_text(FIXTURE)
            publish_map(page, docs / "map.html")
            self.assertEqual((docs / "map.html").read_text(), page.read_text())
            self.assertEqual(
                (docs / "map-data" / "layer-one.geojson").read_bytes(),
                (web / "map-data" / "layer-one.geojson").read_bytes(),
            )


class PublishedMapTests(unittest.TestCase):
    def test_generator_publishes_the_slim_page(self):
        source = (ROOT / "src/jaxnet/analyze.py").read_text()
        self.assertIn("publish_map(WEB / \"index.html\", WEB.parent / \"docs\" / \"map.html\")", source)

    def test_published_copies_match_and_stay_small(self):
        docs_html = (DOCS / "map.html").read_text()
        web_html = (WEB / "index.html").read_text()
        self.assertEqual(docs_html, web_html)
        self.assertLess(len(docs_html.encode()), 200_000)
        self.assertIn("function gkLoad(", docs_html)
        self.assertIn("leaflet@1.9.3/dist/leaflet.js", docs_html)
        self.assertIn("bootstrap@5.2.2/dist/css/bootstrap.min.css", docs_html)
        self.assertIn("bootstrap-glyphicons.css", docs_html)
        self.assertNotIn("code.jquery.com", docs_html)
        self.assertNotIn("bootstrap.bundle.min.js", docs_html)
        self.assertNotIn("fontawesome", docs_html)
        self.assertNotIn("awesome-markers", docs_html)
        self.assertEqual(docs_html.count("<style>\n                        .foliumtooltip"), 1)
        self.assertNotIn('geo_json_', docs_html[: docs_html.find("function gkLoad")])
        loads = re.findall(r'gkLoad\("(map-data/[^"]+\.geojson)"', docs_html)
        self.assertEqual(sorted(Path(url).name for url in loads), sorted(EXPECTED_COUNTS))
        docs_data = DOCS / "map-data"
        web_data = WEB / "map-data"
        self.assertEqual(sorted(p.name for p in docs_data.glob("*.geojson")), sorted(EXPECTED_COUNTS))
        long_number = re.compile(r"-?\d+\.\d{7,}")
        for name, count in EXPECTED_COUNTS.items():
            docs_file = docs_data / name
            web_file = web_data / name
            self.assertEqual(docs_file.read_bytes(), web_file.read_bytes(), name)
            text = docs_file.read_text()
            for blob in _coordinate_arrays(text):
                self.assertIsNone(long_number.search(blob), name)
            data = json.loads(text)
            self.assertEqual(data["type"], "FeatureCollection")
            self.assertEqual(len(data["features"]), count, name)
            allowed = set(EXPECTED_FIELDS[name])
            for feature in data["features"]:
                self.assertEqual(set(feature["properties"]), allowed, name)
                self.assertNotIn("id", feature)


if __name__ == "__main__":
    unittest.main()
