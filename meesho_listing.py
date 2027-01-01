from io import BytesIO
from datetime import datetime
from flask import Blueprint, render_template, request, redirect, url_for, flash, send_file
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from database import get_db

listing_bp = Blueprint("listing", __name__)

def init_listing_db():
    with get_db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS meesho_listing_drafts (
                product_id BIGINT PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
                listing_category TEXT,
                product_title TEXT,
                product_id_external TEXT,
                fabric TEXT,
                size_chart TEXT,
                color TEXT,
                variation TEXT,
                hsn_code TEXT,
                gst_rate TEXT,
                mrp DOUBLE PRECISION NOT NULL DEFAULT 0,
                meesho_price DOUBLE PRECISION NOT NULL DEFAULT 0,
                listing_stock INTEGER NOT NULL DEFAULT 0,
                catalog_description TEXT,
                catalog_starting_price DOUBLE PRECISION NOT NULL DEFAULT 0,
                image_1 TEXT, image_2 TEXT, image_3 TEXT, image_4 TEXT, image_5 TEXT,
                updated_at TEXT NOT NULL
            )
        """)

init_listing_db()

FIELDS = [
    "SKU ID", "Product ID", "Product Category", "Product Name", "Fabric",
    "Size Chart", "Color", "Variation", "Final Selling Price (₹)",
    "MRP (₹)", "HSN Code", "GST Rate", "Stock Count",
    "Catalog/Product Description", "Catalog Starting Price (₹)",
    "Image 1 URL", "Image 2 URL", "Image 3 URL", "Image 4 URL", "Image 5 URL"
]

@listing_bp.route("/meesho-listing")
def listing_page():
    with get_db() as con:
        rows = con.execute("""
            SELECT p.id, p.sku, p.name, p.category, p.stock,
                   d.listing_category, d.product_title, d.hsn_code,
                   d.meesho_price, d.updated_at
            FROM products p
            LEFT JOIN meesho_listing_drafts d ON d.product_id=p.id
            ORDER BY p.name
        """).fetchall()
    ready = sum(1 for row in rows if row["listing_category"] and row["product_title"] and row["hsn_code"] and row["meesho_price"] and row["meesho_price"] > 0)
    return render_template("meesho_listing.html", products=rows, ready=ready, total=len(rows))

@listing_bp.route("/meesho-listing/<int:product_id>", methods=["GET", "POST"])
def edit_listing(product_id):
    with get_db() as con:
        product = con.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
        draft = con.execute("SELECT * FROM meesho_listing_drafts WHERE product_id=?", (product_id,)).fetchone()
    if not product:
        flash("Product not found.", "error")
        return redirect(url_for("listing.listing_page"))
    if request.method == "POST":
        def val(key):
            return request.form.get(key, "").strip()
        try:
            mrp = float(val("mrp") or 0)
            price = float(val("meesho_price") or 0)
            stock = int(val("listing_stock") or 0)
            start_price = float(val("catalog_starting_price") or 0)
            if min(mrp, price, stock, start_price) < 0:
                raise ValueError("Price and stock values cannot be negative.")
            if price and mrp and price > mrp:
                raise ValueError("Meesho selling price should not be higher than MRP.")
            if val("hsn_code") and not val("hsn_code").isdigit():
                raise ValueError("HSN code should contain digits only.")
            now = datetime.now().isoformat(timespec="seconds")
            with get_db() as con:
                con.execute("""
                    INSERT INTO meesho_listing_drafts
                    (product_id,listing_category,product_title,product_id_external,fabric,size_chart,color,variation,
                     hsn_code,gst_rate,mrp,meesho_price,listing_stock,catalog_description,catalog_starting_price,
                     image_1,image_2,image_3,image_4,image_5,updated_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(product_id) DO UPDATE SET
                    listing_category=EXCLUDED.listing_category, product_title=EXCLUDED.product_title,
                    product_id_external=EXCLUDED.product_id_external, fabric=EXCLUDED.fabric,
                    size_chart=EXCLUDED.size_chart, color=EXCLUDED.color, variation=EXCLUDED.variation,
                    hsn_code=EXCLUDED.hsn_code, gst_rate=EXCLUDED.gst_rate, mrp=EXCLUDED.mrp,
                    meesho_price=EXCLUDED.meesho_price, listing_stock=EXCLUDED.listing_stock,
                    catalog_description=EXCLUDED.catalog_description,
                    catalog_starting_price=EXCLUDED.catalog_starting_price,
                    image_1=EXCLUDED.image_1, image_2=EXCLUDED.image_2, image_3=EXCLUDED.image_3,
                    image_4=EXCLUDED.image_4, image_5=EXCLUDED.image_5, updated_at=EXCLUDED.updated_at
                """, (
                    product_id,val("listing_category"),val("product_title") or product["name"],
                    val("product_id_external"),val("fabric"),val("size_chart"),val("color"),val("variation"),
                    val("hsn_code"),val("gst_rate"),mrp,price,stock,val("catalog_description"),
                    start_price,val("image_1"),val("image_2"),val("image_3"),val("image_4"),val("image_5"),now
                ))
            flash("Meesho listing details saved.", "success")
            return redirect(url_for("listing.listing_page"))
        except ValueError as exc:
            flash(str(exc), "error")
    return render_template("meesho_listing_form.html", product=product, draft=draft)

@listing_bp.route("/meesho-listing/export")
def export_listing():
    with get_db() as con:
        rows = con.execute("""
            SELECT p.sku, d.product_id_external, d.listing_category, d.product_title,
                   d.fabric, d.size_chart, d.color, d.variation, d.meesho_price,
                   d.mrp, d.hsn_code, d.gst_rate, d.listing_stock, d.catalog_description,
                   d.catalog_starting_price, d.image_1, d.image_2, d.image_3, d.image_4, d.image_5
            FROM meesho_listing_drafts d
            JOIN products p ON p.id=d.product_id
            ORDER BY d.listing_category, p.sku
        """).fetchall()
    if not rows:
        flash("Save at least one product's Meesho listing details before exporting.", "warning")
        return redirect(url_for("listing.listing_page"))
    wb = Workbook()
    ws = wb.active
    ws.title = "Listing Data"
    ws.append(FIELDS)
    for row in rows:
        ws.append([row["sku"],row["product_id_external"],row["listing_category"],row["product_title"],
                   row["fabric"],row["size_chart"],row["color"],row["variation"],row["meesho_price"],
                   row["mrp"],row["hsn_code"],row["gst_rate"],row["listing_stock"],row["catalog_description"],
                   row["catalog_starting_price"],row["image_1"],row["image_2"],row["image_3"],row["image_4"],row["image_5"]])
    header_fill = PatternFill("solid", fgColor="5636A5")
    for cell in ws[1]:
        cell.font = Font(color="FFFFFF", bold=True)
        cell.fill = header_fill
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    ws.row_dimensions[1].height = 34
    for col in range(1, ws.max_column + 1):
        ws.column_dimensions[get_column_letter(col)].width = min(32, max(15, max(len(str(ws.cell(row, col).value or "")) for row in range(1, ws.max_row + 1)) + 2))
    guide = wb.create_sheet("Read Me")
    guide.append(["Meesho Listing Manager - Working Export"])
    guide.append(["This workbook is a preparation sheet, not Meesho's official category template."])
    guide.append(["In Supplier Panel, open Catalog Upload / Add Bulk Catalog, choose the exact category and download its latest Excel template."])
    guide.append(["Read the template's Instructions tab and use its category-specific fields and allowed dropdown values."])
    guide.append(["Copy matching values from Listing Data into the official template without changing its headers, validations or sheet structure."])
    guide.append(["Upload product images in Meesho's Images Bulk Upload area and use the image links accepted by the current template."])
    guide.append(["Check the latest required HSN/GST and category attributes in your Supplier Panel before submitting."])
    guide.column_dimensions["A"].width = 115
    for cell in guide["A"]:
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    guide.freeze_panes = "A2"
    output = BytesIO()
    wb.save(output)
    output.seek(0)
    return send_file(output, as_attachment=True, download_name="meesho_listing_working_export.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
