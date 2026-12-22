# Asempa Desktop - configuration
# The desktop app ALWAYS talks to the online server, which uses the online
# PostgreSQL database on Render. Nothing is stored in a local database.

API_URL = "https://renderdemo-pnzm.onrender.com"
# Website address (used by Live Chat to open voice/video calls in the browser). Put it in when known.
WEBSITE_URL = "https://app.assempahfiegraphics.com/"

# Render free servers "sleep" and can take up to ~60s to wake up.
REQUEST_TIMEOUT = 90          # seconds
HEALTH_CHECK_EVERY = 30       # seconds between online checks
QUEUE_REFRESH_EVERY = 30      # seconds - production queues auto refresh
PROCESSED_REFRESH_EVERY = 300  # seconds - the processed jobs list is large, so it refreshes every 5 minutes

COMPANY_NAME = "AssempaFie Graphics"
DEVELOPER = "Kevin"
COMPANY_TAGLINE = "Premium Printing & Graphics Services"
COMPANY_CONTACT = "Kokomlemle, Accra  |  0243210009  |  asempahfie@gmail.com"
APP_TITLE = COMPANY_NAME + " - Desktop"
CURRENCY = "GH₵"

# Same role groups the website uses when you sign in (sign-in.component.ts)
ADMIN_ROLES = ["admin", "superadmin", "receptionist", "auditor", "hr", "accountant"]
SALES_ROLES = ["waiter", "waitress", "sales", "online", "cashier"]
CUSTOMER_ROLES = ["customer"]
GIVER_ROLES = ["givers", "giver"]
SUPPORT_ROLES = ["support"]          # admin-like menu without sales or money pages

# Every role a user can be given (Users screen)
# Exactly the role choices on the website's Users page (all-users.component.html)
ALL_ROLES = ["online", "digital_printing", "large_format", "label", "dtf", "uvdtf",
             "givers", "customer", "accountant", "hr", "admin", "support"]

DEPARTMENTS = ["digital_printing", "large_format", "dtf", "uvdtf", "label", "food", "drink"]
# Exactly the payment methods used on the website's POS (checkout.component.html)
PAYMENT_METHODS = ["Cash", "Mobile Money", "Mobile Money & Cash", "Credit Card"]
SALARY_METHODS = ["cash", "momo", "bank"]
TOPUP_METHODS = ["cash", "momo", "bank", "card"]

# Products priced by size (same list as the website's cart.service.ts)
MEASUREMENT_PRODUCTS = [
    "SAV", "SAV WITH LAMINATION", "FLEXY", "ONE WAY", "REFLECTIVE", "TRANSPARENT",
    "SAV PRINT & CUT", "PP LABEL PRINT & CUT", "TRANSPARENT PRINT & CUT",
    "BANNER WITH LAMINATION",
]

# Finishing processes offered when confirming a digital printing job
# Finishing processes offered when confirming a job (view-*-order pages).
# Digital printing also offers soft-touch lamination.
PRINT_PROCESSES = [
    "Cutting", "Trimming", "Creasing",
    "Matte Lamination (1 Side)", "Matte Lamination (Both Sides)",
    "Gloss Lamination (1 Side)", "Gloss Lamination (Both Sides)",
    "Soft Touch Lamination (1 Side)", "Soft Touch Lamination (Both Sides)",
    "Pouch Lamination",
]
PRINT_PROCESSES_BASIC = [p for p in PRINT_PROCESSES if "Soft Touch" not in p]

# Item files (same rules as the website POS): several files per item
ATTACH_MAX_BYTES = 200 * 1024 * 1024    # per file (one file may use the whole order allowance)
ATTACH_MAX_ORDER_BYTES = 200 * 1024 * 1024   # all files of one order together
CHAT_MAX_BYTES = 80 * 1024 * 1024       # one file sent in Live Chat
ATTACH_MAX_FILES = 10                   # per item
ATTACH_TYPES = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif",
    ".webp": "image/webp", ".bmp": "image/bmp", ".tif": "image/tiff", ".tiff": "image/tiff",
    ".svg": "image/svg+xml", ".heic": "image/heic",
    ".zip": "application/zip", ".rar": "application/vnd.rar", ".7z": "application/x-7z-compressed",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".csv": "text/csv", ".txt": "text/plain", ".rtf": "application/rtf",
    ".ppt": "application/vnd.ms-powerpoint",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".ai": "application/postscript", ".eps": "application/postscript", ".psd": "image/vnd.adobe.photoshop",
    ".cdr": "application/vnd.corel-draw", ".indd": "application/x-indesign", ".pub": "application/x-mspublisher",
}
# Where the printing computers keep every order's files (opened from here)
# Files bigger than this are not saved in the background (they download when opened), so the
# app never stalls on a huge file while staff work.
AUTO_SAVE_MAX_BYTES = 30 * 1024 * 1024
JOB_FILES_FOLDER = "AssempaFie Jobs"   # inside the user's Documents folder
DEPARTMENT_LABELS = ["Digital Printing", "Large Format", "Finishing Department", "Labels", "DTF"]
