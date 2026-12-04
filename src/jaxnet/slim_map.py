"""Move inline Folium GeoJSON out of the generated map page.

`leaflet()` saves a self-contained Folium HTML file. This step runs immediately
after that save: each inline FeatureCollection becomes a compact `.geojson`
file next to the page, and the page loads it with `fetch`. Coordinates are
written at 6 decimal degrees. Properties the layer tooltip does not read are
omitted. jQuery, Bootstrap's JavaScript, Font Awesome, and Awesome Markers are
dropped. Leaflet stays on the jsDelivr CDN. Bootstrap's stylesheet and the
glyphicons sheet stay, because that sheet sets the root font size the layer
control is drawn with.

The same relative `map-data/` path is used for `web/index.html` and
`docs/map.html`, so both copies stay identical and each directory carries its
own data files.
"""
import json
import re
import shutil
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

COORD_DECIMALS = 6
DATA_DIRNAME = "map-data"

# Folium injects these even when the map never calls them.
# Bootstrap CSS and the glyphicons sheet stay. The glyphicons sheet sets
# html { font-size: 62.5% }, which is what sizes the layer control.
_UNUSED_LIBRARY_MARKERS = (
    "code.jquery.com/jquery",
    "/js/bootstrap.bundle.min.js",
    "fontawesome-free",
    "leaflet.awesome-markers",
    "leaflet.awesome.rotate",
)

_CALL_RE = re.compile(r"geo_json_([0-9a-f]+)_add\(")
_OVERLAY_RE = re.compile(r'"((?:\\.|[^"\\])*)"\s*:\s*feature_group_([0-9a-z]+)')
_FIELDS_RE = re.compile(r"let fields = (\[[^\]]*\]);")
_QUANT = Decimal("1").scaleb(-COORD_DECIMALS)


class _RawFloat(float):
    """Float that json.dumps writes back with its original literal."""

    def __new__(cls, token: str):
        value = float.__new__(cls, token)
        value.token = token
        return value

    def __repr__(self):
        return self.token


class _RoundedCoord(float):
    """Coordinate written with at most COORD_DECIMALS decimal places."""

    def __new__(cls, token: str):
        value = float.__new__(cls, token)
        value.token = token
        return value

    def __repr__(self):
        return self.token


def _round_token(token: str) -> str:
    quantized = Decimal(token).quantize(_QUANT, rounding=ROUND_HALF_UP)
    text = format(quantized, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if text in ("", "-0"):
        return "0"
    return text


def _round_coords(value):
    if isinstance(value, float):
        token = getattr(value, "token", None)
        if token is None:
            token = format(Decimal(str(value)), "f")
        return _RoundedCoord(_round_token(token))
    if isinstance(value, list):
        return [_round_coords(item) for item in value]
    return value


def _slug(name: str) -> str:
    text = name.replace(">", " gt ").replace("<", " lt ")
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    if not slug:
        raise ValueError(f"cannot slug layer name {name!r}")
    return slug


def _loads(text: str, index: int):
    return json.JSONDecoder(parse_float=_RawFloat).raw_decode(text, index)


def _inline_calls(text: str):
    for match in _CALL_RE.finditer(text):
        prefix = text[max(0, match.start() - 16):match.start()]
        if "function" in prefix:
            continue
        data, end = _loads(text, match.end())
        if not isinstance(data, dict) or "features" not in data:
            continue
        close = end
        while close < len(text) and text[close] in " \t\r\n":
            close += 1
        if close >= len(text) or text[close] != ")":
            raise ValueError(f"inline GeoJSON call for {match.group(1)} did not end at ')'")
        close += 1
        if close < len(text) and text[close] == ";":
            close += 1
        yield match.group(1), data, match.start(), end, close


def _tooltip_fields(text: str, layer_id: str, data_end: int):
    """Fields this layer's tooltip reads. Stop before the layer is added, so a
    layer with no tooltip does not inherit the next layer's field list."""
    bound = text.find(f"geo_json_{layer_id}.addTo(", data_end)
    if bound < 0:
        bound = len(text)
    found = _FIELDS_RE.search(text, data_end, bound)
    if not found:
        return []
    fields = json.loads(found.group(1))
    if not isinstance(fields, list) or not all(isinstance(item, str) for item in fields):
        raise ValueError(f"tooltip fields for {layer_id} are not a list of strings")
    return fields


def _overlay_names(text: str):
    # The layer dictionary is `overlays : { ... }`. A later `.overlays` reference
    # points at that object and has no names, so don't start the search there.
    start = text.rfind("overlays :")
    if start < 0:
        return {}
    names = {}
    for raw_name, group_id in _OVERLAY_RE.findall(text, start):
        names[group_id] = json.loads('"' + raw_name + '"')
    return names


def _layer_name(text: str, layer_id: str, data_end: int, overlays: dict):
    found = re.search(
        rf"geo_json_{layer_id}\.addTo\(feature_group_([0-9a-z]+)\)",
        text[data_end:data_end + 30000],
    )
    if not found:
        return layer_id
    return overlays.get(found.group(1), layer_id)


def _slim_feature(feature: dict, keep: set):
    geometry = feature.get("geometry") or {}
    properties = feature.get("properties") or {}
    kept = {key: properties[key] for key in properties if key in keep}
    return {
        "type": "Feature",
        "geometry": {
            "type": geometry["type"],
            "coordinates": _round_coords(geometry["coordinates"]),
        },
        "properties": kept,
    }


def _dump(features: list) -> bytes:
    payload = {"type": "FeatureCollection", "features": features}
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"


def _dedupe_tooltip_css(text: str) -> str:
    blocks = []
    pos = 0
    while True:
        start = text.find("<style>", pos)
        if start < 0:
            break
        end = text.find("</style>", start)
        if end < 0:
            break
        end += len("</style>")
        if ".foliumtooltip" in text[start:end]:
            blocks.append((start, end))
        pos = end
    for start, end in reversed(blocks[1:]):
        text = text[:start] + text[end:]
    return text


def _collapse_blank_lines(text: str) -> str:
    """Folium leaves a blank style block per layer. After the duplicates go, fold the gap."""
    return re.sub(r"\n(?:[ \t]*\n){2,}", "\n\n", text)


def _drop_unused_libraries(text: str) -> str:
    kept = []
    for line in text.splitlines(keepends=True):
        stripped = line.lstrip()
        if stripped.startswith(("<script", "<link")) and any(marker in line for marker in _UNUSED_LIBRARY_MARKERS):
            continue
        kept.append(line)
    return "".join(kept)


_LOADER = """
    function gkLoad(url, add) {
        fetch(url).then(function (response) {
            if (!response.ok) {
                throw new Error("map data " + response.status + " " + url);
            }
            return response.json();
        }).then(add).catch(function (error) {
            console.error(error);
        });
    }
"""


def _insert_loader(text: str) -> str:
    if "function gkLoad(" in text:
        return text
    body = text.find("</body>")
    script = text.find("<script>", body if body >= 0 else 0)
    if script < 0:
        raise ValueError("map page has no script to load the external layers")
    insert_at = script + len("<script>")
    return text[:insert_at] + _LOADER + text[insert_at:]


def slim_saved_map(html_path: Path) -> dict:
    """Replace inline GeoJSON in `html_path` with files in a sibling map-data directory.

    Returns counts and byte sizes. A page that is already externalized is left
    unchanged so a second run does not delete the data files.
    """
    html_path = Path(html_path)
    text = html_path.read_text()
    calls = list(_inline_calls(text))
    if not calls:
        return {"layers": 0, "features": 0, "html_bytes": html_path.stat().st_size, "data_bytes": 0}

    overlays = _overlay_names(text)
    used_slugs = {}
    files = []
    replacements = []
    feature_total = 0
    for layer_id, data, start, data_end, call_end in calls:
        fields = _tooltip_fields(text, layer_id, data_end)
        name = _layer_name(text, layer_id, data_end, overlays)
        slug = _slug(name)
        used_slugs[slug] = used_slugs.get(slug, 0) + 1
        if used_slugs[slug] > 1:
            slug = f"{slug}-{used_slugs[slug]}"
        features = [_slim_feature(feature, set(fields)) for feature in data["features"]]
        blob = _dump(features)
        files.append((slug, name, len(features), fields, blob))
        feature_total += len(features)
        replacements.append((start, call_end, f'gkLoad("{DATA_DIRNAME}/{slug}.geojson", geo_json_{layer_id}_add);'))

    rewritten = []
    cursor = 0
    for start, end, replacement in replacements:
        rewritten.append(text[cursor:start])
        rewritten.append(replacement)
        cursor = end
    rewritten.append(text[cursor:])
    text = _insert_loader("".join(rewritten))
    text = _dedupe_tooltip_css(text)
    text = _drop_unused_libraries(text)
    text = _collapse_blank_lines(text)

    data_dir = html_path.parent / DATA_DIRNAME
    data_dir.mkdir(exist_ok=True)
    written = set()
    data_bytes = 0
    for slug, _name, _count, _fields, blob in files:
        path = data_dir / f"{slug}.geojson"
        path.write_bytes(blob)
        written.add(path.name)
        data_bytes += len(blob)
    for stale in data_dir.glob("*.geojson"):
        if stale.name not in written:
            stale.unlink()

    html_path.write_text(text)
    return {
        "layers": len(files),
        "features": feature_total,
        "html_bytes": html_path.stat().st_size,
        "data_bytes": data_bytes,
        "files": [
            {"slug": slug, "name": name, "features": count, "fields": fields, "bytes": len(blob)}
            for slug, name, count, fields, blob in files
        ],
    }


def mirror_map(html_path: Path, dest_html: Path) -> None:
    """Copy the slimmed page and its map-data directory so both URLs keep working."""
    html_path = Path(html_path)
    dest_html = Path(dest_html)
    dest_html.parent.mkdir(parents=True, exist_ok=True)
    dest_html.write_text(html_path.read_text())
    source = html_path.parent / DATA_DIRNAME
    dest = dest_html.parent / DATA_DIRNAME
    if dest.exists():
        shutil.rmtree(dest)
    if source.exists():
        shutil.copytree(source, dest)


def publish_map(web_html: Path, docs_html: Path) -> dict:
    """Externalize `web_html` and mirror it to the GitHub Pages copy."""
    stats = slim_saved_map(web_html)
    mirror_map(web_html, docs_html)
    return stats
