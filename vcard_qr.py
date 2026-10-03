#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.9"
# dependencies = [
#     "qrcode==8.2",
#     "pillow==12.2.0",
# ]
# ///
"""
Generate one vCard QR code per person from a CSV.

Sized for print: a CR80 card in portrait at 300dpi. The QR version is pinned so
every code renders at identical pixel dimensions with no padding, which lets a
design document place them all at one fixed position.

The vCard is deliberately minimal (no ADR/URL) to keep the symbol low-density,
which matters when the printed module size is already near the limit for
handheld scanners.
"""

import argparse
import csv
import io
import sys
from pathlib import Path
import xml.etree.ElementTree as ET

import qrcode
from qrcode.exceptions import DataOverflowError
from qrcode.image.svg import SvgPathImage

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace('', SVG_NS)

DEFAULT_CSV_PATH = Path("staff.csv")
DEFAULT_OUTPUT_DIR = Path("qr")

# Print geometry: CR80 / ID-1 card is 85.60 x 53.98 mm. Portrait, so the
# short edge is the width.
CARD_WIDTH_MM = 53.98
DEFAULT_DPI = 300

# Pinning the version is what keeps every output the same size. Letting qrcode
# pick it (make(fit=True)) sizes the symbol to the payload, so a short vCard
# would render smaller than a long one.
QR_VERSION = 11        # 61 modules; holds 321 bytes at ECC-M
MODULE_PX = 4          # 0.339mm at 300dpi
QR_BORDER = 2          # quiet zone, in modules

# Below this, printed modules get unreliable for handheld scanners.
MIN_MODULE_MM = 0.33

QR_FILL = "#000000"
QR_BACK = "#FFFFFF"

# CSV column -> internal field name. Columns not listed here are ignored, so a
# spreadsheet carrying extra columns works as-is.
CSV_COLUMNS = {
    'firstName': 'First name',
    'lastName': 'Last name',
    'email': 'Email Address',
    'role': 'Job title',
    'phone': 'Phone Number',
    'mobile': 'Mobile',
    'company': 'Company',
}


def map_csv_row(row: dict, default_company: str = "") -> dict:
    """Map CSV columns to internal field names.

    A Company column that is present but blank falls back to default_company,
    the same as a missing column would.
    """
    data = {key: (row.get(col) or '').strip() for key, col in CSV_COLUMNS.items()}
    if not data['company']:
        data['company'] = default_company
    return data


def vcard_escape(value: str) -> str:
    """Escape a vCard text value (RFC 6350 3.4): backslash, comma, semicolon."""
    return (value.replace('\\', '\\\\')
                 .replace(',', '\\,')
                 .replace(';', '\\;'))


def generate_vcard(data: dict) -> str:
    """vCard v4.0 without ADR/URL, to keep the QR low-density.

    Both N and FN are written. Contacts apps populate the First/Last name
    fields from the structured N property; FN alone only sets the display
    name, which on iOS leaves First/Last empty (initials still show).
    """
    first = vcard_escape(data['firstName'])
    last = vcard_escape(data['lastName'])
    lines = [
        "BEGIN:VCARD",
        "VERSION:4.0",
        f"N:{last};{first};;;",
        f"FN:{first} {last}",
    ]

    if data.get('company'):
        lines.append(f"ORG:{vcard_escape(data['company'])}")

    if data.get('role'):
        lines.append(f"TITLE:{vcard_escape(data['role'])}")

    if data.get('email'):
        lines.append(f"EMAIL:{data['email']}")

    if data.get('phone'):
        lines.append(f"TEL;TYPE=WORK:{data['phone'].replace(' ', '')}")

    if data.get('mobile'):
        lines.append(f"TEL;TYPE=CELL:{data['mobile'].replace(' ', '')}")

    lines.append("END:VCARD")
    return "\r\n".join(lines)


def qr_modules(version: int = QR_VERSION) -> int:
    """Module count across one edge of the symbol, quiet zone included."""
    return (4 * version + 17) + 2 * QR_BORDER


def canvas_px(module_px: int = MODULE_PX) -> int:
    """Output width/height in pixels. Derived, never targeted."""
    return qr_modules() * module_px


def capacity_bytes() -> int:
    """Byte-mode payload capacity of the pinned version at ECC-M."""
    from qrcode.util import BIT_LIMIT_TABLE
    return (BIT_LIMIT_TABLE[1][QR_VERSION] - 4 - 16) // 8


def build_qr(vcard_data: str, module_px: int = MODULE_PX) -> qrcode.QRCode:
    """Build a QR pinned to QR_VERSION.

    Raises DataOverflowError if the payload exceeds the pinned version.
    """
    qr = qrcode.QRCode(
        version=QR_VERSION,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=module_px,
        border=QR_BORDER,
    )
    qr.add_data(vcard_data)
    qr.make(fit=False)  # fit=True would silently upgrade past the pin
    return qr


def qr_to_png(qr: qrcode.QRCode, dpi: int, transparent: bool) -> bytes:
    """Render the symbol at exactly canvas_px, edge to edge, no padding."""
    img = qr.make_image(fill_color=QR_FILL, back_color=QR_BACK)
    img = img.convert("RGBA" if transparent else "RGB")

    expected = canvas_px(qr.box_size)
    assert img.width == img.height == expected, \
        f"expected {expected}px symbol, got {img.width}x{img.height}"

    if transparent:
        px = img.load()
        for y in range(img.height):
            for x in range(img.width):
                if px[x, y][:3] == (255, 255, 255):
                    px[x, y] = (255, 255, 255, 0)

    buf = io.BytesIO()
    img.save(buf, format="PNG", dpi=(dpi, dpi))
    return buf.getvalue()


def qr_to_svg(qr: qrcode.QRCode) -> str:
    buf = io.BytesIO()
    qr.make_image(image_factory=SvgPathImage).save(buf)
    root = ET.fromstring(buf.getvalue().decode('utf-8'))

    for path in root.iter(f'{{{SVG_NS}}}path'):
        path.set('fill', QR_FILL)
        path.set('stroke', 'none')

    return ET.tostring(root, encoding='unicode', xml_declaration=True)


def parse_args():
    parser = argparse.ArgumentParser(
        description="Generate vCard QR codes from a staff CSV.")
    parser.add_argument("-c", "--csv", type=Path, default=DEFAULT_CSV_PATH,
                        help=f"Input CSV (default: {DEFAULT_CSV_PATH})")
    parser.add_argument("-o", "--output", type=Path, default=DEFAULT_OUTPUT_DIR,
                        help=f"Output directory (default: {DEFAULT_OUTPUT_DIR})")
    parser.add_argument("--company", type=str, default="",
                        help="ORG value for rows with a blank/missing Company column")
    parser.add_argument("--format", choices=("png", "svg"), default="png")
    parser.add_argument("--dpi", type=int, default=DEFAULT_DPI)
    parser.add_argument("--module-px", type=int, default=MODULE_PX,
                        help=f"Pixels per QR module (default: {MODULE_PX})")
    parser.add_argument("--transparent", action="store_true",
                        help="Transparent background instead of white")
    parser.add_argument("--dump", action="store_true",
                        help="Print each vCard payload instead of only the summary line")
    return parser.parse_args()


def main():
    args = parse_args()
    args.output.mkdir(parents=True, exist_ok=True)

    width = canvas_px(args.module_px)
    mm = width / args.dpi * 25.4
    module_mm = args.module_px / args.dpi * 25.4
    capacity = capacity_bytes()

    with open(args.csv, 'r', encoding='utf-8-sig', newline='') as f:
        rows = [map_csv_row(row, args.company) for row in csv.DictReader(f)]

    if args.format == "png":
        print(f"{width}x{width}px = {mm:.2f}mm ({mm / CARD_WIDTH_MM * 100:.1f}% of "
              f"{CARD_WIDTH_MM}mm CR80 width) at {args.dpi}dpi, "
              f"v{QR_VERSION} pinned, module {module_mm:.3f}mm")
        if module_mm < MIN_MODULE_MM:
            print(f"WARNING: module size {module_mm:.3f}mm is under {MIN_MODULE_MM}mm "
                  f"and may scan poorly when printed. Raise --module-px.")
    print(f"Processing {len(rows)} people...\n")

    written = 0
    overflowed = []
    for i, row in enumerate(rows, 1):
        first, last = row['firstName'], row['lastName']
        if not first or not last:
            print(f"  [{i}/{len(rows)}] Skipping: missing name")
            continue

        vcard = generate_vcard(row)
        name = f"{first}_{last}"

        try:
            qr = build_qr(vcard, args.module_px)
        except DataOverflowError:
            overflowed.append((name, len(vcard)))
            print(f"  [{i}/{len(rows)}] OVERFLOW {name}: {len(vcard)} bytes "
                  f"exceeds v{QR_VERSION} capacity of {capacity}")
            continue

        if args.format == "svg":
            (args.output / f"{name}.svg").write_text(qr_to_svg(qr), encoding='utf-8')
        else:
            (args.output / f"{name}.png").write_bytes(
                qr_to_png(qr, args.dpi, args.transparent))

        written += 1
        print(f"  [{i}/{len(rows)}] {name + '.' + args.format:<38} "
              f"v{qr.version}, {len(vcard)}/{capacity} bytes")
        if args.dump:
            print("\n" + vcard + "\n")

    print(f"\nWrote {written} QR codes to {args.output.absolute()}")

    if overflowed:
        print(f"\nERROR: {len(overflowed)} vCard(s) exceed the v{QR_VERSION} capacity "
              f"of {capacity} bytes and were skipped:")
        for name, size in overflowed:
            print(f"  {name}: {size} bytes")
        print(f"Shorten the payload, or raise QR_VERSION (all QRs would then "
              f"change size together).")
        sys.exit(1)


if __name__ == "__main__":
    main()
