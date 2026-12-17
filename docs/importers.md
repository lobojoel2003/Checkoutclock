# Importer reference

The importers live in the [`checkoutclock-importers`](../importers) package
(Apache-2.0). Each vendor importer is a list of header spellings on top of the
shared aliases below; matching ignores case, spacing and punctuation
(`Purchase Date (UTC)` matches `purchase date utc`). The first alias found in a
file wins, vendor-specific aliases first.

## How a file is read

1. **Format.** XLSX (first sheet with a table), or CSV/TSV/semicolon/pipe text in
   UTF-8, UTF-16 or Windows-1252.
2. **Header row.** The first 25 rows are searched for the row that maps the most
   columns and includes ISBN and title, so title blocks above the table are skipped.
3. **Vendor.** Each importer scores the header row: 75% for the share of its
   signature columns present, 25% for coverage of the shared columns. Without any
   signature column the template importer reads the file.
4. **Rows.** Blank rows and totals rows are skipped. A row without a valid ISBN or
   title is rejected (error); an unreadable date, number or price is left blank
   (warning). Every problem carries the spreadsheet row number.
5. **Derived values.** Lending-terms text sets the model, term and checkout limit;
   without it the model follows the columns present (end date or term → by time,
   checkout limit → by checkouts, both → both, neither → perpetual). Expiry is
   purchase date + term when missing, and the term is derived from the two dates.

## Vendor signatures

| Importer | Signature columns |
| --- | --- |
| `overdrive` (OverDrive) | `checkouts remaining`, `creator`, `lending model`, `owned`, `reserve id` |
| `cloudlibrary` (cloudLibrary) | `item id`, `license type`, `loan limit`, `loans remaining`, `loans used` |
| `boundless` (Boundless) | `bt key`, `btkey`, `circs allowed`, `circs remaining`, `circs used` |
| `generic` (Checkoutclock template) | `checkouts allowed`, `expires on`, `license id`, `license model`, `purchased on` |

## Fields and accepted headers

| Field | Meaning | Headers (shared aliases) |
| --- | --- | --- |
| `vendor` | Vendor name, one per row (template only). | vendor-specific |
| `isbn` | ISBN-10 or ISBN-13, any spelling. **Required.** | `isbn`, `isbn 13`, `isbn13`, `eisbn`, `e isbn`, `ean`, `isbn ean`, `product isbn`, `digital isbn` |
| `title` | Title. **Required.** | `title`, `title name`, `book title`, `product title` |
| `subtitle` | Appended to the title as `Title: Subtitle`. | `subtitle`, `sub title` |
| `author` | Author or creator. | `author`, `creator`, `authors`, `primary author`, `author name`, `contributor`, `creators` |
| `publisher` | Publisher or imprint. | `publisher`, `imprint`, `publisher name` |
| `format` | eBook, audiobook or other. | `format`, `media type`, `product format`, `content type`, `medium`, `media format` |
| `license_id` | The vendor's ID for this purchase. Without it, a key is built from the title ID or ISBN and the purchase date. | `license id`, `licence id`, `license number`, `licence number`, `order line id`, `transaction id` |
| `vendor_title_id` | The vendor's ID for the title (Reserve ID, cloudLibrary item ID, BTKey). Exported in the cart. | vendor-specific |
| `lending_model` | Lending terms as text, e.g. `Metered by time (24 months)`, `26 checkouts`, `24 months or 36 circs`, `One copy/One user`, `Cost per circ`. | `lending model`, `license type`, `licence type`, `license model`, `licence model`, `license terms`, `licence terms`, `lending terms`, `access model`, `terms` |
| `purchased_on` | Purchase or activation date. | `purchase date`, `date purchased`, `purchased on`, `purchased`, `order date`, `acquisition date`, `acquired`, `activation date`, `license start date`, `start date` |
| `expires_on` | Date the license ends by time. | `expiration date`, `expiry date`, `license expiration date`, `license expiration`, `licence expiry date`, `license expires`, `expires on`, `expires`, `expiration`, `expiry`, `end date`, `license end date` |
| `term_months` | License term in months (a number, or text such as `2 years`). | `term months`, `license term months`, `license length months`, `term in months`, `license term` |
| `checkouts_allowed` | Checkout limit of a checkout-metered license. | `checkouts allowed`, `checkout limit`, `max checkouts`, `total checkouts allowed`, `circulation limit`, `circs allowed`, `loan limit`, `lends allowed` |
| `checkouts_used` | Checkouts so far. | `checkouts used`, `checkouts to date`, `lifetime checkouts`, `total checkouts`, `checkouts`, `circs used`, `circulations`, `loans used`, `lends used` |
| `checkouts_remaining` | Checkouts left; used is derived from allowed − remaining when needed. | `checkouts remaining`, `remaining checkouts`, `circs remaining`, `remaining circs`, `loans remaining`, `remaining loans`, `lends remaining` |
| `copies` | Concurrent copies in this license. | `copies`, `copies owned`, `owned copies`, `quantity`, `qty`, `units`, `number of copies` |
| `price` | Price per copy. | `price`, `unit price`, `purchase price`, `price paid`, `license price`, `licence price`, `cost`, `amount`, `list price` |
| `currency` | ISO currency code; otherwise taken from the price symbol or the import option. | `currency`, `currency code` |
| `ppu_price` | Pay-per-use price per checkout. | `cost per circ`, `cpc price`, `ppu price`, `pay per use price`, `price per circ`, `price per checkout`, `cost per checkout` |
| `holds` | Current holds on the title at this vendor. | `holds`, `current holds`, `active holds`, `holds count`, `hold count`, `patron holds`, `number of holds` |
| `status` | Active/expired; `expired`, `exhausted`, `inactive` mark a license ended. | `status`, `license status`, `licence status` |

## Vendor-specific headers

**OverDrive** (`overdrive`)

- `vendor_title_id`: `reserve id`, `reserveid`, `overdrive id`, `title id`
- `lending_model`: `lending model`, `lending models`, `license model`
- `checkouts_remaining`: `checkouts remaining`, `checkouts left`
- `checkouts_used`: `checkouts used`, `total checkouts`, `circulation`
- `copies`: `owned`, `owned copies`, `copies owned`
- `purchased_on`: `purchase date`, `date purchased`, `order date`
- `expires_on`: `expires`, `expiration date`, `license expiration`
- `license_id`: `license id`, `order id`
- `ppu_price`: `cpc price`, `cost per circ`

**cloudLibrary** (`cloudlibrary`)

- `vendor_title_id`: `item id`, `cloudlibrary id`, `document id`, `content id`
- `checkouts_allowed`: `loan limit`, `loans allowed`, `max loans`
- `checkouts_used`: `loans used`, `loans`, `total loans`
- `checkouts_remaining`: `loans remaining`, `remaining loans`
- `expires_on`: `expiration date`, `license expiration date`, `expires`
- `lending_model`: `license type`, `license model`, `loan model`
- `copies`: `copies`, `quantity`, `licenses`

**Boundless** (`boundless`)

- `vendor_title_id`: `btkey`, `bt key`, `b and t key`, `item id`
- `checkouts_allowed`: `circs allowed`, `circ limit`, `circulation limit`
- `checkouts_used`: `circs used`, `circs`, `total circs`, `circulations`
- `checkouts_remaining`: `circs remaining`, `remaining circs`
- `expires_on`: `license expiration`, `license expiration date`, `expiration date`
- `lending_model`: `license type`, `license model`
- `copies`: `qty`, `quantity`, `copies`
- `price`: `unit price`, `price`

**Checkoutclock template** (`generic`)

- `vendor`: `vendor`, `vendor name`, `platform`, `supplier`
- `lending_model`: `license model`, `license_model`
- `purchased_on`: `purchased on`
- `expires_on`: `expires on`
- `ppu_price`: `ppu price`

## The template

For any other vendor, fill the template (`checkoutclock-import template`, or *Download the template* on the Imports page):

```
vendor,license_id,isbn,title,author,publisher,format,license_model,purchased_on,expires_on,term_months,checkouts_allowed,checkouts_used,copies,price,currency,ppu_price,holds,status
```

Only `isbn` and `title` are required. Use one row per license and the
`vendor` column to mix vendors in one file.

## When a column is not recognized

Map it yourself: `--map expires_on="Valid Until"` on the command line, or
`column_map={"expires_on": "Valid Until"}` in Python. Then please open an issue
with the header row so the alias can be added for everyone.

## Adding a vendor

```python
from checkoutclock_importers import Importer


class PalaceImporter(Importer):
    slug = "palace"
    vendor = "palace"
    name = "Palace"
    extra_columns = {"vendor_title_id": ("palace id",), "checkouts_used": ("loans",)}
    signature = frozenset({"palace id"})
```

Register it under the `checkoutclock.importers` entry-point group of your package
and it appears in the CLI and the upload form.
