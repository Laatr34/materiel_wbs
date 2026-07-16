# -*- coding: utf-8 -*-
"""
Application de gestion d'inventaire de matériel robotique.

Stack: Flask + SQLite (sqlite3) + Vanilla JS.
Fonctionnalités : CRUD complet, upload/archivage d'images,
export PDF (reportlab) et export Excel .xls (xlwt).

Auteur : généré avec Claude
"""

import os
import re
import shutil
import sqlite3
import uuid
from datetime import datetime
from io import BytesIO
from urllib.parse import urlparse
import requests

from flask import (
    Flask, request, jsonify, send_from_directory, render_template,
    send_file, abort, g
)
from werkzeug.utils import secure_filename
from PIL import Image

# ReportLab (export PDF)
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image as RLImage,
    PageBreak, HRFlowable
)
from reportlab.lib.enums import TA_LEFT, TA_CENTER

# xlwt (export Excel .xls)
import xlwt

# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE = os.path.join(BASE_DIR, "inventaire.db")
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
DELETED_FOLDER = os.path.join(UPLOAD_FOLDER, "deleted")
THUMB_FOLDER = os.path.join(UPLOAD_FOLDER, "thumbnails")
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp", "bmp"}
MAX_CONTENT_LENGTH = None  # aucune limite de taille (cf. cahier des charges)
THUMB_SIZE = (300, 300)

app = Flask(__name__)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["JSON_AS_ASCII"] = False  # accents corrects dans les réponses JSON

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(DELETED_FOLDER, exist_ok=True)
os.makedirs(THUMB_FOLDER, exist_ok=True)


# --------------------------------------------------------------------------
# Base de données
# --------------------------------------------------------------------------

def get_db():
    """Retourne une connexion SQLite par requête (pattern Flask 'g')."""
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(exception=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """Crée la table unique 'materiel' si elle n'existe pas déjà."""
    conn = sqlite3.connect(DATABASE)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS materiel (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            reference TEXT NOT NULL UNIQUE,
            description TEXT,
            type TEXT NOT NULL,
            image TEXT,
            quantite INTEGER DEFAULT 0,
            date_creation TEXT DEFAULT (datetime('now')),
            date_modification TEXT DEFAULT (datetime('now'))
        )
    """)
    # If upgrading an existing database without 'quantite', try adding the column.
    try:
        conn.execute("ALTER TABLE materiel ADD COLUMN quantite INTEGER DEFAULT 0")
    except sqlite3.OperationalError:
        # colonne déjà présente ou autre erreur non critique
        pass
    conn.commit()
    conn.close()


def generate_reference(conn):
    """
    Génère une référence par défaut du type REF-2026-0001.
    Cette valeur sert de suggestion initiale pour le champ référence.
    L'utilisateur peut la modifier librement dans le formulaire.
    """
    year = datetime.now().year
    prefix = f"REF-{year}-"
    row = conn.execute(
        "SELECT reference FROM materiel WHERE reference LIKE ? ORDER BY id DESC LIMIT 1",
        (prefix + "%",)
    ).fetchone()
    if row:
        try:
            last_num = int(row["reference"].split("-")[-1])
        except ValueError:
            last_num = 0
    else:
        last_num = 0
    return f"{prefix}{last_num + 1:04d}"


# --------------------------------------------------------------------------
# Utilitaires
# --------------------------------------------------------------------------

def allowed_file(filename):
    return "." in filename and \
        filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def is_external_image_url(value):
    if not value:
        return False
    url = value.strip()
    if not re.match(r"^https?://", url, re.IGNORECASE):
        return False
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    ext = os.path.splitext(parsed.path)[1].lower().lstrip(".")
    return ext in ALLOWED_EXTENSIONS


def verify_external_image_url(url):
    """
    Vérifie qu'une URL externe est joignable et que la ressource renvoyée
    a un Content-Type commençant par 'image/'. Retourne (True, None) si ok,
    sinon (False, message) avec une explication concise.
    """
    try:
        # Essayer un HEAD d'abord pour économiser la bande passante
        resp = requests.head(url, allow_redirects=True, timeout=5)
        if resp.status_code >= 400:
            # Certains serveurs n'acceptent pas HEAD correctement -> essayer GET léger
            resp = requests.get(url, stream=True, allow_redirects=True, timeout=5)
        if resp.status_code >= 400:
            return False, f"URL inaccessible (statut {resp.status_code})."
        ctype = resp.headers.get("Content-Type", "").lower()
        if not ctype.startswith("image/"):
            return False, "La ressource n'est pas une image (Content-Type non image)."
        return True, None
    except requests.exceptions.RequestException as e:
        return False, f"Impossible de joindre l'URL ({e})."


def save_image(file_storage):
    """
    Sauvegarde une image uploadée sur le disque avec un nom unique,
    génère une thumbnail associée, et retourne le nom de fichier stocké.
    """
    original_name = secure_filename(file_storage.filename or "")
    if "." not in original_name:
        raise ValueError("Nom de fichier image invalide ou sans extension.")
    ext = original_name.rsplit(".", 1)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError("Format d'image non supporté.")
    unique_name = f"{uuid.uuid4().hex}.{ext}"
    full_path = os.path.join(UPLOAD_FOLDER, unique_name)
    file_storage.save(full_path)

    # Génération de la thumbnail pour un affichage rapide dans la liste
    try:
        with Image.open(full_path) as img:
            img = img.convert("RGB") if img.mode in ("P", "RGBA") else img.copy()
            img.thumbnail(THUMB_SIZE)
            thumb_path = os.path.join(THUMB_FOLDER, unique_name)
            img.save(thumb_path, quality=85)
    except Exception as e:
        app.logger.warning(f"Impossible de générer la thumbnail : {e}")

    return unique_name


def archive_image(filename):
    """
    Déplace le fichier image (et sa thumbnail) vers le dossier 'deleted'
    au lieu de le supprimer définitivement, avec horodatage pour éviter
    les collisions de noms en cas de suppressions multiples.
    """
    if not filename:
        return
    src = os.path.join(UPLOAD_FOLDER, filename)
    if os.path.exists(src):
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        archived_name = f"{timestamp}_{filename}"
        dst = os.path.join(DELETED_FOLDER, archived_name)
        try:
            shutil.move(src, dst)
        except Exception as e:
            app.logger.warning(f"Erreur lors de l'archivage de l'image : {e}")

    thumb_src = os.path.join(THUMB_FOLDER, filename)
    if os.path.exists(thumb_src):
        try:
            os.remove(thumb_src)
        except Exception:
            pass


def validate_materiel_data(data, is_update=False):
    """
    Valide les champs obligatoires du matériel.
    Retourne une liste de messages d'erreur (vide si tout est valide).
    """
    errors = []

    reference = (data.get("reference") or "").strip()
    nom = (data.get("nom") or "").strip()
    type_ = (data.get("type") or "").strip()
    description = (data.get("description") or "").strip()

    if not reference:
        errors.append("La référence est obligatoire.")
    elif len(reference) > 120:
        errors.append("La référence ne doit pas dépasser 120 caractères.")

    if not nom:
        errors.append("Le nom est obligatoire.")
    elif len(nom) > 150:
        errors.append("Le nom ne doit pas dépasser 150 caractères.")

    if not type_:
        errors.append("Le type est obligatoire.")
    elif len(type_) > 100:
        errors.append("Le type ne doit pas dépasser 100 caractères.")

    if description and len(description) > 5000:
        errors.append("La description ne doit pas dépasser 5000 caractères.")

    # Quantité (optionnelle) : entier >= 0
    quantite_val = data.get("quantite")
    if quantite_val is not None and str(quantite_val).strip() != "":
        try:
            q = int(float(str(quantite_val).strip()))
            if q < 0:
                errors.append("La quantité doit être un entier positif ou nul.")
        except (ValueError, TypeError):
            errors.append("La quantité doit être un entier valide.")

    return errors


def row_to_dict(row):
    d = dict(row)
    # ensure quantite is an int and present
    try:
        d["quantite"] = int(d.get("quantite") or 0)
    except Exception:
        d["quantite"] = 0
    if d.get("image"):
        if is_external_image_url(d["image"]):
            d["image_url"] = d["image"]
            d["thumbnail_url"] = d["image"]
        else:
            d["image_url"] = f"/static/uploads/{d['image']}"
            d["thumbnail_url"] = f"/static/uploads/thumbnails/{d['image']}"
    else:
        d["image_url"] = None
        d["thumbnail_url"] = None
    return d


# --------------------------------------------------------------------------
# Routes - Pages
# --------------------------------------------------------------------------

@app.route("/")
def index():
    return render_template("index.html")


# --------------------------------------------------------------------------
# Routes - API CRUD
# --------------------------------------------------------------------------

@app.route("/api/materiel", methods=["GET"])
def list_materiel():
    """Retourne la liste complète du matériel, avec recherche optionnelle."""
    conn = get_db()
    search = request.args.get("q", "").strip()
    type_filter = request.args.get("type", "").strip()

    query = "SELECT * FROM materiel WHERE 1=1"
    params = []

    if search:
        query += " AND (nom LIKE ? OR reference LIKE ? OR description LIKE ? OR type LIKE ?)"
        like = f"%{search}%"
        params += [like, like, like, like]

    if type_filter:
        query += " AND type = ?"
        params.append(type_filter)

    query += " ORDER BY id DESC"

    rows = conn.execute(query, params).fetchall()
    items = [row_to_dict(r) for r in rows]

    types = conn.execute("SELECT DISTINCT type FROM materiel ORDER BY type").fetchall()
    types_list = [t["type"] for t in types]

    return jsonify({"success": True, "data": items, "types": types_list, "count": len(items)})


@app.route("/api/materiel/next-reference", methods=["GET"])
def next_reference():
    """Renvoie la prochaine référence auto-générée (pour préremplir le formulaire)."""
    conn = get_db()
    return jsonify({"success": True, "reference": generate_reference(conn)})


@app.route("/api/materiel/<int:materiel_id>", methods=["GET"])
def get_materiel(materiel_id):
    conn = get_db()
    row = conn.execute("SELECT * FROM materiel WHERE id = ?", (materiel_id,)).fetchone()
    if row is None:
        return jsonify({"success": False, "error": "Matériel introuvable."}), 404
    return jsonify({"success": True, "data": row_to_dict(row)})


@app.route("/api/materiel", methods=["POST"])
def create_materiel():
    conn = get_db()
    data = request.form.to_dict()

    errors = validate_materiel_data(data)
    if errors:
        return jsonify({"success": False, "errors": errors}), 400

    reference = data.get("reference", "").strip() or generate_reference(conn)

    image_filename = None
    file = request.files.get("image")
    image_url = data.get("image_url", "").strip()

    if file and file.filename:
        if not allowed_file(file.filename):
            return jsonify({
                "success": False,
                "errors": ["Format d'image non supporté (formats acceptés : png, jpg, jpeg, gif, webp, bmp)."]
            }), 400
        try:
            image_filename = save_image(file)
        except ValueError as e:
            return jsonify({"success": False, "errors": [str(e)]}), 400
    elif image_url:
        if not is_external_image_url(image_url):
            return jsonify({"success": False, "errors": ["URL d'image externe invalide ou format non supporté."]}), 400
        ok, reason = verify_external_image_url(image_url)
        if not ok:
            return jsonify({"success": False, "errors": [f"URL d'image invalide : {reason}"]}), 400
        image_filename = image_url

    try:
        # quantite may be provided; coerce to int with fallback 0
        try:
            quantite_val = int(float(data.get("quantite", "0") or 0))
        except Exception:
            quantite_val = 0

        cur = conn.execute(
            """INSERT INTO materiel (nom, reference, description, type, image, quantite)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (data["nom"].strip(), reference, data.get("description", "").strip(),
             data["type"].strip(), image_filename, quantite_val)
        )
        conn.commit()
        new_row = conn.execute("SELECT * FROM materiel WHERE id = ?", (cur.lastrowid,)).fetchone()
        return jsonify({"success": True, "data": row_to_dict(new_row)}), 201
    except sqlite3.IntegrityError as e:
        conn.rollback()
        return jsonify({"success": False, "errors": [f"Erreur d'intégrité des données : {e}"]}), 400
    except sqlite3.Error as e:
        conn.rollback()
        return jsonify({"success": False, "errors": [f"Erreur base de données : {e}"]}), 500


@app.route("/api/materiel/<int:materiel_id>", methods=["PUT", "POST"])
def update_materiel(materiel_id):
    """
    Accepte POST (avec _method=PUT depuis le formulaire multipart) ou PUT direct.
    """
    conn = get_db()
    existing = conn.execute("SELECT * FROM materiel WHERE id = ?", (materiel_id,)).fetchone()
    if existing is None:
        return jsonify({"success": False, "error": "Matériel introuvable."}), 404

    data = request.form.to_dict()
    errors = validate_materiel_data(data, is_update=True)
    if errors:
        return jsonify({"success": False, "errors": errors}), 400

    image_filename = existing["image"]

    remove_image = data.get("remove_image") == "1"
    file = request.files.get("image")
    image_url = data.get("image_url", "").strip()

    if file and file.filename:
        if not allowed_file(file.filename):
            return jsonify({
                "success": False,
                "errors": ["Format d'image non supporté (formats acceptés : png, jpg, jpeg, gif, webp, bmp)."]
            }), 400
        if existing["image"] and not is_external_image_url(existing["image"]):
            archive_image(existing["image"])
        image_filename = save_image(file)
    elif image_url:
        if not is_external_image_url(image_url):
            return jsonify({"success": False, "errors": ["URL d'image externe invalide ou format non supporté."]}), 400
        ok, reason = verify_external_image_url(image_url)
        if not ok:
            return jsonify({"success": False, "errors": [f"URL d'image invalide : {reason}"]}), 400
        if existing["image"] and not is_external_image_url(existing["image"]):
            archive_image(existing["image"])
        image_filename = image_url
    elif remove_image:
        if existing["image"] and not is_external_image_url(existing["image"]):
            archive_image(existing["image"])
        image_filename = None

    try:
        # quantite may be provided; coerce to int with fallback to existing value
        try:
            quantite_val = int(float(data.get("quantite", ""))) if data.get("quantite", "") != "" else existing.get("quantite", 0)
        except Exception:
            quantite_val = existing.get("quantite", 0)

        conn.execute(
            """UPDATE materiel
               SET reference = ?, nom = ?, description = ?, type = ?, image = ?, quantite = ?,
                   date_modification = datetime('now')
               WHERE id = ?""",
            (data.get("reference", "").strip(), data["nom"].strip(),
             data.get("description", "").strip(), data["type"].strip(), image_filename, quantite_val, materiel_id)
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM materiel WHERE id = ?", (materiel_id,)).fetchone()
        return jsonify({"success": True, "data": row_to_dict(updated)})
    except sqlite3.Error as e:
        conn.rollback()
        return jsonify({"success": False, "errors": [f"Erreur base de données : {e}"]}), 500


@app.route("/api/materiel/<int:materiel_id>", methods=["DELETE"])
def delete_materiel(materiel_id):
    conn = get_db()
    existing = conn.execute("SELECT * FROM materiel WHERE id = ?", (materiel_id,)).fetchone()
    if existing is None:
        return jsonify({"success": False, "error": "Matériel introuvable."}), 404

    # Archivage du fichier image plutôt que suppression définitive
    archive_image(existing["image"])

    try:
        conn.execute("DELETE FROM materiel WHERE id = ?", (materiel_id,))
        conn.commit()
        return jsonify({"success": True, "message": "Matériel supprimé et image archivée."})
    except sqlite3.Error as e:
        conn.rollback()
        return jsonify({"success": False, "errors": [f"Erreur base de données : {e}"]}), 500


# --------------------------------------------------------------------------
# Routes - Export PDF
# --------------------------------------------------------------------------

BRAND_NAVY = colors.HexColor("#141B2D")
BRAND_BLUE = colors.HexColor("#4F6BFF")
BRAND_LIGHT = colors.HexColor("#EAF1FD")
BRAND_GRAY = colors.HexColor("#8792A2")


def build_pdf_styles():
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="BrandTitle", fontSize=22, leading=26, textColor=colors.white,
        fontName="Helvetica-Bold"
    ))
    styles.add(ParagraphStyle(
        name="BrandSubtitle", fontSize=10, leading=14, textColor=colors.HexColor("#C7D2E8"),
        fontName="Helvetica"
    ))
    styles.add(ParagraphStyle(
        name="CardTitle", fontSize=13, leading=16, textColor=BRAND_NAVY,
        fontName="Helvetica-Bold"
    ))
    styles.add(ParagraphStyle(
        name="Label", fontSize=8, leading=10, textColor=BRAND_GRAY,
        fontName="Helvetica-Bold"
    ))
    styles.add(ParagraphStyle(
        name="Value", fontSize=10, leading=13, textColor=BRAND_NAVY,
        fontName="Helvetica"
    ))
    styles.add(ParagraphStyle(
        name="Ref", fontSize=9, leading=12, textColor=BRAND_BLUE,
        fontName="Helvetica-Bold"
    ))
    return styles


def header_footer(canvas, doc):
    canvas.saveState()
    canvas.setFillColor(BRAND_NAVY)
    canvas.rect(0, A4[1] - 25 * mm, A4[0], 25 * mm, fill=1, stroke=0)
    canvas.setFillColor(colors.white)
    canvas.setFont("Helvetica-Bold", 16)
    canvas.drawString(20 * mm, A4[1] - 15 * mm, "Inventaire — Matériel Robotique")
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.HexColor("#C7D2E8"))
    canvas.drawString(20 * mm, A4[1] - 20 * mm,
                       f"Généré le {datetime.now().strftime('%d/%m/%Y à %H:%M')}")
    canvas.setFillColor(BRAND_GRAY)
    canvas.setFont("Helvetica", 8)
    canvas.drawRightString(A4[0] - 20 * mm, 12 * mm, f"Page {doc.page}")
    canvas.setStrokeColor(colors.HexColor("#E2E8F0"))
    canvas.line(20 * mm, 16 * mm, A4[0] - 20 * mm, 16 * mm)
    canvas.restoreState()


@app.route("/api/export/pdf", methods=["GET"])
def export_pdf():
    """Exporte l'ensemble de l'inventaire dans un PDF professionnel avec images."""
    conn = get_db()
    rows = conn.execute("SELECT * FROM materiel ORDER BY id ASC").fetchall()

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4,
        topMargin=32 * mm, bottomMargin=20 * mm,
        leftMargin=20 * mm, rightMargin=20 * mm
    )
    styles = build_pdf_styles()
    elements = []

    elements.append(Paragraph(f"{len(rows)} élément(s) au total", styles["BrandSubtitle"]))
    elements.append(Spacer(1, 8))

    if not rows:
        elements.append(Paragraph("Aucun matériel enregistré dans l'inventaire.", styles["Value"]))

    for row in rows:
        d = row_to_dict(row)

        # Image ou placeholder
        img_flowable = None
        if d["image"] and not is_external_image_url(d["image"]):
            img_path = os.path.join(UPLOAD_FOLDER, d["image"])
            if os.path.exists(img_path):
                try:
                    img_flowable = RLImage(img_path, width=35 * mm, height=35 * mm)
                except Exception:
                    img_flowable = None
        if img_flowable is None:
            img_flowable = Paragraph("Pas d'image", styles["Label"])

        info_block = [
            Paragraph(d["nom"] or "-", styles["CardTitle"]),
            Paragraph(d["reference"] or "-", styles["Ref"]),
            Spacer(1, 4),
            Paragraph("TYPE", styles["Label"]),
            Paragraph(d["type"] or "-", styles["Value"]),
            Spacer(1, 4),
            Paragraph("DESCRIPTION", styles["Label"]),
            Paragraph((d["description"] or "-").replace("\n", "<br/>"), styles["Value"]),
        ]

        card_table = Table(
            [[img_flowable, info_block]],
            colWidths=[40 * mm, 125 * mm]
        )
        card_table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("BACKGROUND", (0, 0), (-1, -1), BRAND_LIGHT),
            ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#D6E3FA")),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ("TOPPADDING", (0, 0), (-1, -1), 10),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ]))

        elements.append(card_table)
        elements.append(Spacer(1, 10))

    doc.build(elements, onFirstPage=header_footer, onLaterPages=header_footer)
    buffer.seek(0)

    filename = f"inventaire_robotique_{datetime.now().strftime('%Y%m%d_%H%M')}.pdf"
    return send_file(buffer, as_attachment=True, download_name=filename, mimetype="application/pdf")


@app.route("/api/materiel/<int:materiel_id>/pdf", methods=["GET"])
def export_single_pdf(materiel_id):
    """Exporte une fiche PDF détaillée pour un seul matériel."""
    conn = get_db()
    row = conn.execute("SELECT * FROM materiel WHERE id = ?", (materiel_id,)).fetchone()
    if row is None:
        abort(404)
    d = row_to_dict(row)

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4,
        topMargin=32 * mm, bottomMargin=20 * mm,
        leftMargin=20 * mm, rightMargin=20 * mm
    )
    styles = build_pdf_styles()
    elements = []

    if d["image"] and not is_external_image_url(d["image"]) and os.path.exists(os.path.join(UPLOAD_FOLDER, d["image"])):
        try:
            elements.append(RLImage(os.path.join(UPLOAD_FOLDER, d["image"]), width=80 * mm, height=80 * mm))
            elements.append(Spacer(1, 10))
        except Exception:
            pass

    elements.append(Paragraph(d["nom"], styles["BrandTitle"].clone("T2", textColor=BRAND_NAVY)))
    elements.append(Paragraph(d["reference"], styles["Ref"]))
    elements.append(Spacer(1, 12))
    elements.append(HRFlowable(width="100%", color=colors.HexColor("#E2E8F0")))
    elements.append(Spacer(1, 12))

    data_table = Table([
        [Paragraph("TYPE", styles["Label"]), Paragraph(d["type"], styles["Value"])],
        [Paragraph("DESCRIPTION", styles["Label"]), Paragraph((d["description"] or "-").replace("\n", "<br/>"), styles["Value"])],
        [Paragraph("CRÉÉ LE", styles["Label"]), Paragraph(d.get("date_creation", "-"), styles["Value"])],
    ], colWidths=[35 * mm, 130 * mm])
    data_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]))
    elements.append(data_table)

    doc.build(elements, onFirstPage=header_footer, onLaterPages=header_footer)
    buffer.seek(0)
    filename = f"fiche_{d['reference']}.pdf"
    return send_file(buffer, as_attachment=True, download_name=filename, mimetype="application/pdf")


# --------------------------------------------------------------------------
# Routes - Export Excel (.xls)
# --------------------------------------------------------------------------

@app.route("/api/export/excel", methods=["GET"])
def export_excel():
    """Exporte la liste complète du matériel au format .xls (xlwt)."""
    conn = get_db()
    rows = conn.execute("SELECT id, nom, reference, description, type FROM materiel ORDER BY id ASC").fetchall()

    workbook = xlwt.Workbook(encoding="utf-8")
    sheet = workbook.add_sheet("Inventaire")

    header_style = xlwt.easyxf(
        "font: bold on, color white; "
        "align: horiz center, vert center; "
        "pattern: pattern solid, fore_colour ocean_blue; "
        "borders: bottom thin"
    )
    cell_style = xlwt.easyxf("align: vert center, wrap on; borders: bottom hair")
    title_style = xlwt.easyxf("font: bold on, height 300; align: horiz left")

    sheet.write_merge(0, 0, 0, 4, "Inventaire — Matériel Robotique", title_style)
    sheet.write(1, 0, f"Généré le {datetime.now().strftime('%d/%m/%Y à %H:%M')}")

    headers = ["ID", "Nom", "Référence", "Description", "Type"]
    header_row = 3
    for col, h in enumerate(headers):
        sheet.write(header_row, col, h, header_style)

    for i, row in enumerate(rows, start=header_row + 1):
        sheet.write(i, 0, row["id"], cell_style)
        sheet.write(i, 1, row["nom"], cell_style)
        sheet.write(i, 2, row["reference"], cell_style)
        sheet.write(i, 3, row["description"] or "", cell_style)
        sheet.write(i, 4, row["type"], cell_style)

    sheet.col(0).width = 2000
    sheet.col(1).width = 7000
    sheet.col(2).width = 5000
    sheet.col(3).width = 12000
    sheet.col(4).width = 5000

    buffer = BytesIO()
    workbook.save(buffer)
    buffer.seek(0)

    filename = f"inventaire_robotique_{datetime.now().strftime('%Y%m%d_%H%M')}.xls"
    return send_file(
        buffer, as_attachment=True, download_name=filename,
        mimetype="application/vnd.ms-excel"
    )


# --------------------------------------------------------------------------
# Gestion des erreurs génériques
# --------------------------------------------------------------------------

@app.errorhandler(404)
def not_found(e):
    if request.path.startswith("/api/"):
        return jsonify({"success": False, "error": "Ressource introuvable."}), 404
    return render_template("index.html"), 200


@app.errorhandler(500)
def server_error(e):
    app.logger.exception(e)
    if request.path.startswith("/api/"):
        return jsonify({"success": False, "error": "Erreur interne du serveur."}), 500
    return "Erreur interne du serveur", 500


# --------------------------------------------------------------------------
# Entrée principale
# --------------------------------------------------------------------------

if __name__ == "__main__":
    init_db()
    app.run(debug=True, host="0.0.0.0", port=5000)
else:
    init_db()
