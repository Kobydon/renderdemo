"""
AFG Assistant - the AssempaFie Graphics help assistant (shown in Live Chat).

This file is used in two places (keep both copies the same):
  - the server:      application/chat/kevin_guide.py  (the built-in guide, and the AI's reference notes)
  - the desktop app: desktop_app/kevin_guide.py       (answers from the guide when the computer is offline)

The assistant only helps people use the system. Each topic says who it is for:
  "staff"     every signed-in staff member      "customer"  customers only
  "admin"     admin / superadmin / auditor / hr / accountant / receptionist (and support where noted)
  "sales"     POS users (sales, online, cashier, waiter)   "production"  printing departments
  "givers"    dispatch & delivery                          "all"         everyone
Python 3.7, standard library only.
"""
import re

NAME = "AFG Assistant"
COMPANY = "AssempaFie Graphics"

ADMIN = {"admin", "superadmin", "receptionist", "auditor", "hr", "accountant"}
SUPPORT = {"support"}
SALES = {"waiter", "waitress", "sales", "online", "cashier"}
PRODUCTION = {"digital_printing", "large_format", "bartender", "dtf", "uvdtf", "label"}
GIVERS = {"givers", "giver"}
CUSTOMER = {"customer"}

TOPICS = [
    # ------------------------------------------------------------------ everyone
    dict(id="signin", who="all", title="Signing in and your start page",
         keys=["sign in", "login", "log in", "password", "start page", "home page", "landing", "first page",
               "forgot", "signup", "sign up", "register", "account"],
         answer="Sign in with the username and password your admin gave you (customers can create an account "
                "with Sign up on the sign-in page).\n"
                "After signing in, the system opens the page for your role automatically: sales staff go to the "
                "POS, each printing department goes to its own jobs, givers go to Dispatch & Delivery, support "
                "goes to Customers and admins go to the Dashboard.\n"
                "If you forgot your password, ask an admin or support to reset it on the Users page."),
    dict(id="track", who="all", title="Tracking an order",
         keys=["track", "tracking", "order status", "where is my order", "progress", "order id", "receipt number",
               "how far"],
         answer="1. Open Track Order (on the website it is also on the main page; on the desktop it is in the menu).\n"
                "2. Type the Order ID printed on the receipt and press Track My Order.\n"
                "3. You will see each item's stage (Processing, Printed, Cutting, In Delivery, Ready for Pickup, "
                "Delivered), the progress bar and the payment summary (total, paid and balance)."),
    dict(id="chat", who="all", title="Live chat",
         keys=["chat", "message", "messages", "send message", "talk to", "conversation", "unread"],
         answer="Click the round 💬 button at the bottom right of any page to open Live Chat.\n"
                "• Staff can pick a person from the Staff or Customers tab (filter by department), or a group "
                "from the Groups tab.\n"
                "• Type in the box at the bottom and press Enter (Shift+Enter for a new line). Use 📎 to send a "
                "file (up to 80 MB) and 😊 for emojis.\n"
                "• The red number on the 💬 button shows unread messages."),
    dict(id="chat_actions", who="all", title="Reply, copy, edit, forward and delete chat messages",
         keys=["reply", "quote", "edit message", "delete message", "forward", "copy text", "select messages",
               "delete for me", "delete for everyone", "unsend", "clear chat", "remove message", "delete",
               "everyone", "edit", "forwarded"],
         answer="On the website click the small ⌄ on a message; on the desktop right-click it (or click ⋯).\n"
                "• Reply: quotes the message above yours.\n"
                "• Copy text: copies it.\n"
                "• Forward: pick one or more people or groups; files are forwarded too.\n"
                "• Select: tick several messages, then Copy, Forward or Delete them together.\n"
                "• Edit: only your own messages; it shows \"edited\".\n"
                "• Delete: \"Delete for me\" removes it only on your side; \"Delete for everyone\" works on your "
                "own messages.\n"
                "• Clear chat: the 🧹 / eraser button at the top of a conversation empties it for you only."),
    dict(id="groups", who="staff", title="Group chats",
         keys=["group", "groups", "group chat", "new group", "add member", "team chat"],
         answer="1. Open Live Chat and go to the Groups tab.\n"
                "2. Press New group, give it a name and tick the staff to add (you can filter by department).\n"
                "3. Open the group to chat. Group members can add or remove people with the group settings.\n"
                "Only staff can be in groups."),
    dict(id="calls", who="all", title="Voice and video calls",
         keys=["call", "calls", "video", "voice", "phone", "ring", "group call", "camera", "microphone"],
         answer="Open a chat and press 📞 for a voice call or 🎥 for a video call. In a group chat the 👥 call "
                "button starts a group call (up to 10 people).\n"
                "The other person must be online. Allow the browser (or the desktop call window) to use your "
                "microphone and camera when asked."),
    dict(id="calculator", who="all", title="The calculator",
         keys=["calculator", "calculate", "calc", "sum", "percent", "percentage", "discount"],
         answer="Click the 🧮 Calculator button next to the chat button. Type or click the numbers; Enter shows the "
                "answer and Esc closes it.\n"
                "Percent works like a shop calculator: 200 - 10% = 180. Use 📋 Copy answer to paste the result "
                "into a price box."),
    dict(id="kevin_data", who="all", title="Asking AFG Assistant for figures",
         keys=["assistant", "figures", "look up", "lookup", "what can you do", "help me with"],
         answer="Besides explaining the system, I can look things up (I can't change anything):\n"
                "• Order status: type the order number from the receipt, e.g. \"DP46278\" or \"where is DT1245\".\n"
                "• Sales: \"how much did I sell today\", \"sales this week\" (sales staff see their own; managers "
                "see everyone, by attendant).\n"
                "• Balances: \"which orders still have a balance\".\n"
                "• Customers (staff): \"customer Kofi Mensah\" or a phone number."),
    dict(id="profile", who="all", title="Your profile",
         keys=["profile", "my account", "change name", "my details", "phone number"],
         answer="Open Profile (website: top-right menu or sidebar; desktop: Account > My Profile) to see and update "
                "your details. Password resets are done by an admin or support on the Users page."),

    # ------------------------------------------------------------------ sales / POS
    dict(id="pos", who="sales", title="Selling on the POS",
         keys=["pos", "sell", "sale", "new order", "cart", "add item", "checkout", "point of sale", "make order",
               "create order", "order for customer"],
         answer="1. Open the POS (POS / Sell on the desktop).\n"
                "2. Pick or search for the customer.\n"
                "3. Click items to add them to the cart. For items sold by size, enter the measurements "
                "(width x height) and the price is worked out. You can also type the quantity and price.\n"
                "4. Add a Note and a Description of the job, and attach the customer's files if needed.\n"
                "5. Press Hold / Pay to save the order (full or part payment). The receipt prints with the order "
                "number, barcode and QR code, and the job goes to the printing department."),
    dict(id="hold", who="sales", title="Holding an order and part payment",
         keys=["hold", "held", "part pay", "part payment", "deposit", "balance", "pending", "pending orders",
               "pay later", "credit", "remaining"],
         answer="Use Hold / Pay on the POS: enter what the customer pays now (it can be part of the total).\n"
                "The order is saved with its balance. To take the rest later, open Pending Orders (held orders), "
                "find the order and record the payment. The customer's receipt shows the total, paid and balance."),
    dict(id="files", who="sales", title="Attaching the customer's files",
         keys=["file", "files", "upload", "attach", "attachment", "design", "artwork", "zip", "pdf", "image",
               "too big", "size limit"],
         answer="On the POS use the file box to attach the customer's design files (images, PDF or ZIP). You can add "
                "several files. An order's files can be up to 200 MB in total (one file can be the full 200 MB).\n"
                "The printing department downloads them from the job. If a file is too big, zip it or send it in "
                "a separate order."),
    dict(id="measure", who="sales", title="Items priced by size",
         keys=["measurement", "measure", "size", "width", "height", "square", "sqft", "banner", "per foot"],
         answer="Some items (for example banners and large format prints) are priced by size. When you add one to "
                "the cart, enter the width and height; the price is calculated from the size and quantity."),
    dict(id="receipt", who="sales", title="Printing or reprinting a receipt",
         keys=["receipt", "reprint", "print receipt", "invoice", "printer"],
         answer="The receipt prints when you press Hold / Pay. To print it again, open the order from Pending "
                "Orders (or the sales report) and use the print button.\n"
                "The company name, address, phones and receipt messages come from Company / Receipt Setup."),
    dict(id="customers", who="staff", title="Customers",
         keys=["customer", "customers", "add customer", "new customer", "customer list", "client"],
         answer="Open Customers to see, add or edit customers (name, phone, email). On the POS you can search for a "
                "customer by name or phone, or add a new one."),
    dict(id="sessions", who="sales", title="Sessions",
         keys=["session", "sessions", "open session", "close session", "shift"],
         answer="Sessions group the sales made during a shift. Opening and closing sessions is done by an admin; you "
                "can see sessions under Sessions."),

    # ------------------------------------------------------------------ production
    dict(id="jobs", who="production", title="Your department's jobs",
         keys=["job", "jobs", "incoming", "incoming orders", "new jobs", "orders not showing", "queue", "work"],
         answer="Your department's jobs open when you sign in (desktop: Production > your department).\n"
                "• Incoming: new jobs sent from the POS.\n"
                "• Processed: jobs already confirmed.\n"
                "Pick the dates at the top to see other days. If the list is empty, there may simply be no jobs for "
                "your department on those dates."),
    dict(id="accept", who="production", title="Accepting and confirming a job",
         keys=["accept", "accept job", "confirm", "confirm job", "start job", "done", "finished", "sticker",
               "job ticket"],
         answer="1. Accept job: tells everyone you have started it (it shows as accepted / struck through).\n"
                "2. Download the attached files and print the job.\n"
                "3. Confirm job: marks it printed; the job ticket and the sticker print for the package.\n"
                "The customer can then follow it on Track Order."),
    dict(id="download", who="production", title="Downloading a job's files",
         keys=["download", "files", "open file", "artwork", "design", "attachment"],
         answer="Open the job and click the file names (or Download) to save the customer's files. ZIP files open "
                "with your computer's unzip tool."),
    dict(id="ready", who="production", title="Ready for delivery / pickup",
         keys=["ready", "ready for delivery", "pickup", "sms", "notify customer", "text customer"],
         answer="When a job is finished, mark it Ready for delivery / pickup. The customer gets an SMS telling them "
                "the order is ready, and the givers see it on Dispatch & Delivery."),

    # ------------------------------------------------------------------ givers
    dict(id="dispatch", who="givers", title="Dispatch & Delivery",
         keys=["dispatch", "delivery", "deliver", "delivered", "giver", "givers", "handover", "collect"],
         answer="Open Dispatch & Delivery to see orders that are ready. When you hand an order over (or it is "
                "delivered), mark it Delivered. Who delivered it and the contact are optional. Track Order then "
                "shows Delivered."),

    # ------------------------------------------------------------------ admin / support
    dict(id="users", who="admin+support", title="Users and roles",
         keys=["user", "users", "add user", "new user", "role", "roles", "staff account", "permission",
               "reset password", "change role", "department"],
         answer="Open Users (User > Users).\n"
                "• Add a user with a username, password and role. The role decides what they see: sales/online, "
                "digital_printing, large_format, dtf, uvdtf, label, givers, accountant, hr, support, admin or "
                "customer.\n"
                "• Use the Role filter to list people with one role.\n"
                "• Edit a user to change their role or reset their password."),
    dict(id="impersonate", who="admin+support", title="Logging in as another user (desktop)",
         keys=["impersonate", "log in as", "login as", "act as", "see what they see"],
         answer="On the desktop app open Users, pick the person and press 🔑 Log in as this user. An orange bar shows "
                "you are using their account; press Return to my account to go back. Admin accounts cannot be "
                "used this way, and every use is recorded."),
    dict(id="company", who="admin+support", title="Company / Receipt Setup",
         keys=["company", "receipt setup", "printer setup", "company name", "address", "receipt footer",
               "thank you message", "sticker line", "phone on receipt"],
         answer="Open Settings > Company / Receipt Setup. Enter the company name, address, phones, email, website, "
                "the receipt thank-you line, the footer and the sticker line, then Save.\n"
                "Empty boxes use the built-in details. The website and desktop receipts and stickers use them "
                "straight away."),
    dict(id="audit", who="admin+support", title="Audit Logs",
         keys=["audit", "audit log", "logs", "history", "who did", "activity", "track staff"],
         answer="Open User > Audit Logs. It lists every change and sign-in on the website, Android app and desktop "
                "(chat not included): who, when, what, which app and whether it worked.\n"
                "Filter by date, user, role, app and result, or search. Click a row to see the details."),
    dict(id="sms", who="admin+support", title="Bulk SMS",
         keys=["sms", "bulk", "bulk message", "text message", "send sms", "sms report"],
         answer="Open SMS Center > Bulk Message, choose the customers (or a group of them), type the message and "
                "send. SMS Report shows what was sent."),
    dict(id="reports", who="admin", title="Sales reports",
         keys=["report", "reports", "sales report", "daily sales", "attendant", "held cart report", "summary",
               "income report", "print out report", "print log"],
         answer="Open Reports > Sales (website: Sales under Reports). Pick the dates; you can filter by attendant "
                "and department. The dashboard also shows today's sales by attendant.\n"
                "Other reports: Detailed Summary, Print Out Report and Print Log."),
    dict(id="employees", who="admin+support", title="Employees and attendance",
         keys=["employee", "employees", "attendance", "staff list", "department list"],
         answer="Employee > All Employees lists staff records; Attendance shows attendance; Departments lists the "
                "departments."),
    dict(id="finance", who="admin", title="Finance, payroll and accounts",
         keys=["budget", "expense", "expenses", "income", "salary", "payroll", "ledger", "balance sheet",
               "accounts receivable", "tax", "gop"],
         answer="Finance: Budget, Expenses and Income. Payroll: Salary Templates, Make Payment, GOP Deductions and "
                "Balance Sheet. General Ledger: Financial Overview, General Ledger and Accounts Receivable. Tax is "
                "under Settings > Tax Dashboard / Tax Settings."),
    dict(id="stock", who="admin", title="Items, stock and purchasing",
         keys=["item", "items", "price", "stock", "inventory", "transfer", "purchase", "vendor", "store",
               "category", "unit", "family"],
         answer="Items and prices: Settings > Items (with Item Categories, Units, Families and Stores).\n"
                "Stock: Manage Stock, Transfer Stock, Transfer Out and Stock Usage.\n"
                "Buying: Inventory > Purchase Request, Purchase Order, Received Items and Return Request; "
                "Vendors are under Settings."),

    # ------------------------------------------------------------------ customers
    dict(id="shop", who="customer", title="Placing an order",
         keys=["order", "buy", "shop", "place order", "make order", "print", "price", "cost"],
         answer="Open Shop, add the items you want (enter sizes where asked), attach your design files and place "
                "the order. You will get an order number; you can follow it on Track Order and see it under "
                "My Orders."),
    dict(id="myorders", who="customer", title="My orders and payments",
         keys=["my orders", "my payments", "paid", "balance", "history", "invoice"],
         answer="My Orders lists your orders with their status and balance. My Payments lists what you have paid."),

    # ------------------------------------------------------------------ desktop
    dict(id="offline", who="staff", title="Working offline on the desktop app",
         keys=["offline", "no internet", "internet", "sync", "offline sync", "queued", "waiting", "duplicate",
               "network"],
         answer="The desktop app keeps working without internet. Lists you opened before are shown from the "
                "computer, and new changes wait in Account > Offline Sync.\n"
                "When the internet is back they are sent automatically (no duplicates). You can press Sync now on "
                "the Offline Sync page."),
    dict(id="desktop", who="staff", title="Installing the desktop app",
         keys=["install", "installer", "setup", "desktop app", "windows", "update app", "new version"],
         answer="Run the AssempaFie Graphics setup file on the Windows computer and open the app from the Start menu "
                "or desktop icon. Ask your admin for the latest setup file when there is an update."),
    dict(id="decorations", who="all", title="Holiday decorations",
         keys=["christmas", "tree", "santa", "easter", "eid", "ramadan", "decoration", "ghana month",
               "hide decoration", "remove decoration", "remove the tree", "hide the tree"],
         answer="The app shows a small celebration on special days (Christmas, Easter, Ramadan and Eid, Ghana Month "
                "and national days, Farmers' Day, New Year). It changes by itself and does not affect your work. "
                "To remove it, press the small ✕ on it: it stays hidden on that computer or phone until the "
                "celebration ends."),
]

GREETINGS = {"hi", "hello", "hey", "hy", "good morning", "good afternoon", "good evening", "morning", "yo",
             "assistant", "hi assistant", "hello assistant", "afg assistant", "hi afg assistant", "hello afg assistant"}
THANKS = {"thanks", "thank you", "thank", "ok thanks", "okay thanks", "great", "nice", "cool", "ok", "okay"}
STOP = {"the", "a", "an", "to", "i", "how", "do", "does", "can", "what", "is", "are", "my", "me", "in", "on", "of",
        "for", "it", "where", "when", "why", "you", "please", "and", "or", "with", "this", "that", "be", "should",
        "afg", "assistant", "there", "get", "will", "would", "could", "want", "need", "about", "system", "app", "use", "using"}


def role_group(role):
    """Which topic groups a role may see."""
    r = (role or "").lower()
    if r in CUSTOMER:
        return {"all", "customer"}
    g = {"all", "staff"}
    if r in ADMIN:
        g |= {"admin", "admin+support", "sales", "production", "givers"}
    elif r in SUPPORT:
        g |= {"admin+support"}
    elif r in GIVERS:
        g |= {"givers"}
    elif r in PRODUCTION:
        g |= {"production"}
    else:
        g |= {"sales"}
    return g


def topics_for(role):
    groups = role_group(role)
    return [t for t in TOPICS if t["who"] in groups]


def _words(text):
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    out = []
    for w in words:
        for suffix in ("ing", "ed", "es", "s"):
            if len(w) > 4 and w.endswith(suffix):
                w = w[: -len(suffix)]
                break
        out.append(w)
    return out


def suggestions(role):
    r = (role or "").lower()
    if r in CUSTOMER:
        return ["How do I place an order?", "How do I track my order?", "Where do I see my payments?"]
    if r in PRODUCTION:
        return ["How do I accept and confirm a job?", "How do I use the production board?",
                "How do I download a job's files?"]
    if r in GIVERS:
        return ["How do I mark an order delivered?", "How do I track an order?", "How do I use live chat?"]
    if r in SUPPORT:
        return ["Which orders still have a balance?", "How do I add a user?", "How do I change what prints on receipts?"]
    if r in ADMIN:
        return ["Today's sales", "Who sold the most this week?", "Which orders still have a balance today?"]
    return ["How much did I sell today?", "Which of my orders still have a balance?", "How do I take a part payment?"]


def answer(question, role=None, name=None):
    """Answer from the built-in guide. Returns (text, matched_topic_id or None)."""
    q = (question or "").strip()
    ql = " ".join(_words(q))
    first = (name or "").split(" ")[0] if name else ""
    if not q:
        return "Ask me anything about using the %s system." % COMPANY, None
    if ql in GREETINGS or (len(ql.split()) <= 3 and any(ql.startswith(g) for g in ("hi", "hello", "hey", "good"))):
        return ("Hello%s! I'm %s, your %s system assistant. Ask me how to do something in the system, for "
                "example: \"%s\"" % (" " + first if first else "", NAME, COMPANY, suggestions(role)[0])), None
    if ql in THANKS:
        return "You're welcome! Ask me anytime you need help with the system. 🙂", None
    qwords = set(w for w in ql.split() if w not in STOP)
    best, best_score = None, 0
    for t in topics_for(role):
        score = 0
        for k in t["keys"]:
            kw = " ".join(_words(k))
            if " " in kw:
                if kw in ql:
                    score += 3
            elif kw in qwords:
                score += 2
        score += sum(1 for w in _words(t["title"]) if w in qwords and w not in STOP)
        if score > best_score:
            best, best_score = t, score
    if best is not None and best_score >= 2:
        return "%s\n\n%s" % (best["title"], best["answer"]), best["id"]
    return ("I can only help with how the %s system works, and I didn't find that in my guide.\n"
            "Try asking about one of these:\n• %s\n\nFor anything else, please contact your admin or support."
            % (COMPANY, "\n• ".join(suggestions(role)))), None


def reference_notes(role):
    """The guide as plain notes (given to the AI so its answers match how the system really works)."""
    return "\n\n".join("## %s\n%s" % (t["title"], t["answer"]) for t in topics_for(role))
