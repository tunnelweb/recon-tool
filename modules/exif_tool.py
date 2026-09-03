"""reads metadata baked into a local image, camera and device info, timestamps,
and gps coordinates if theyre in there. all local, no network.
"""

from PIL import Image
from PIL.ExifTags import TAGS, GPSTAGS


def _convert_to_degrees(value):
    d, m, s = value
    return float(d) + (float(m) / 60.0) + (float(s) / 3600.0)


def _extract_gps(gps_info):
    gps_data = {GPSTAGS.get(k, k): v for k, v in gps_info.items()}

    lat = gps_data.get("GPSLatitude")
    lat_ref = gps_data.get("GPSLatitudeRef")
    lon = gps_data.get("GPSLongitude")
    lon_ref = gps_data.get("GPSLongitudeRef")

    if not (lat and lon and lat_ref and lon_ref):
        return None

    lat_deg = _convert_to_degrees(lat)
    lon_deg = _convert_to_degrees(lon)
    if lat_ref != "N":
        lat_deg = -lat_deg
    if lon_ref != "E":
        lon_deg = -lon_deg

    return {
        "latitude": round(lat_deg, 6),
        "longitude": round(lon_deg, 6),
        "maps_url": f"https://www.google.com/maps?q={lat_deg:.6f},{lon_deg:.6f}",
    }


def extract_exif(image_path):
    try:
        img = Image.open(image_path)
        exif_raw = img.getexif()
    except Exception as e:
        return {"error": str(e)}

    if not exif_raw:
        return {"error": None, "has_data": False, "tags": {}, "gps": None}

    tags = {}
    gps_info = None

    for tag_id, value in exif_raw.items():
        tag_name = TAGS.get(tag_id, tag_id)
        if tag_name == "GPSInfo":
            gps_info = value
            continue
        # keep it to simple, readable values only
        if isinstance(value, (str, int, float)):
            tags[tag_name] = value
        else:
            tags[tag_name] = str(value)

    gps = None
    if gps_info:
        try:
            # gpsinfo is its own ifd, resolve it properly
            gps_ifd = exif_raw.get_ifd(0x8825)
            gps = _extract_gps(gps_ifd)
        except Exception:
            gps = None

    return {
        "error": None,
        "has_data": True,
        "tags": tags,
        "gps": gps,
    }
