# vcard-qr

Generate print-ready vCard QR codes from a CSV. One PNG or SVG per person.

Every code renders at the same pixel size no matter how much data it holds, so
they drop into a fixed slot in a down stream design template.

```
BEGIN:VCARD
VERSION:4.0
N:Hopper;Grace;;;
FN:Grace Hopper
ORG:Example College
TITLE:Head of Computing
EMAIL:grace.hopper@example.com
TEL;TYPE=WORK:+61355500100
TEL;TYPE=CELL:+61400555001
END:VCARD
```

## Install

Needs [uv](https://docs.astral.sh/uv/).

1. Install Homebrew from [brew.sh](https://brew.sh/).
2. Install uv and clone:

```bash
brew install uv
git clone https://github.com/regraded/vcard-qr.git
cd vcard-qr
```

## Usage

```bash
uv run vcard_qr.py -c example.csv -o /output/directory
```


Files are named `{First}_{Last}.png`. The script declares its dependencies inline
([PEP 723](https://peps.python.org/pep-0723/)), so uv installs them on the first
run and caches them after that. No virtualenv needed.

### Options

| Flag | Default | Purpose |
|---|---|---|
| `-c`, `--csv` | `staff.csv` | Input CSV |
| `-o`, `--output` | `qr/` | Output directory |
| `--company` | *(none)* | `ORG` fallback for rows with a blank Company column |
| `--format` | `png` | `png` or `svg` |
| `--dpi` | `300` | DPI written into the PNG |
| `--module-px` | `4` | Pixels per QR module. The main size control. |
| `--transparent` | off | Transparent background instead of white |
| `--dump` | off | Print each vCard payload as it's generated |

## CSV

See [`example.csv`](example.csv).

| Column | vCard property | Required |
|---|---|---|
| `First name` | `N`, `FN` | yes |
| `Last name` | `N`, `FN` | yes |
| `Company` | `ORG` | no, falls back to `--company` |
| `Job title` | `TITLE` | no |
| `Email Address` | `EMAIL` | no |
| `Phone Number` | `TEL;TYPE=WORK` | no |
| `Mobile` | `TEL;TYPE=CELL` | no |

Extra columns are ignored, so you can point this at a fuller spreadsheet. Rows
missing a first or last name are skipped. Empty optional fields are left out of
the vCard rather than written blank.

## Sizing

`QR_VERSION = 11` is pinned in the source. Without it a short vCard would produce
a smaller symbol than a long one, and they couldn't share a fixed position in a
template.

At v11 and error correction M the payload limit is 321 bytes. With `--module-px 4`
at 300dpi that's 260x260px, or 22.01mm, about 41% of a CR80 card's short edge.
Modules come out at 0.339mm. Below roughly 0.33mm, printed codes get unreliable
on handheld scanners.

Payloads over 321 bytes are not silently shrunk. The tool reports the overflow,
skips the row, and exits 1. Either shorten the data or raise `QR_VERSION`, which
resizes every code. `ADR` and `URL` are omitted to stay under the limit.

## Licence

MIT. See [LICENSE](LICENSE).
