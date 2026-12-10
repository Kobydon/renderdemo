# AssempaFie Graphics - Desktop (Tkinter)

The desktop version of the AssempaFie Graphics web app (`asempa-front` + the Flask server in
`renderdemo`). It talks to the same online server (`https://renderdemo-pnzm.onrender.com`).
That server saves to the online PostgreSQL database, so the desktop app, the website and the
phone app all share the same data.

## Requirements
- Python 3.7 or newer (written for 3.7.8)
- No extra packages: only Tkinter and the Python standard library

## Run
Double-click `run.bat`, or in this folder run:

    python main.py

Sign in with the same username and password you use on the website.

## Works without internet
| Situation | What happens |
|---|---|
| Internet on | Everything is read from and saved to the online database straight away. A copy of each list is kept on this computer. |
| Internet off | Lists and reports open from the copy saved on this computer (the status bar shows when it was saved). Sales, payments, customers, expenses, stock and other changes are kept on this computer. |
| Internet back | Waiting changes are sent automatically, in the order they were made (checked every 30 seconds). |
| Sign-in offline | Works for anyone who has signed in online on this computer before. |

**No duplicates**
1. A change is only kept for later when the server could not be reached at all, so it never arrived there.
2. Each waiting change has a unique ID and is removed only after the server confirms it saved it.
3. If the internet drops in the middle of saving, the server may or may not have it. That change is
   **not** resent automatically. It shows as "check needed" in **Account > Offline Sync**. Check online,
   then Resend it (if it's missing) or Discard it (if it's already there).
4. Pressing Save twice by accident within 10 seconds only saves once.
5. Only one sync runs at a time.
6. A customer created offline gets a temporary number. When it syncs, any sale for that customer is
   automatically switched to the real customer number.

Click the yellow "changes waiting to sync" text in the status bar to open the Sync screen.
Offline data is stored in `%APPDATA%\AssempaFieGraphicsDesktop\offline.db`.

## Screens (same as the website)
Built by going through every page in `asempa-front` (code and HTML) and every route in `renderdemo`.

**Menu pages (same as the website sidebar):** Dashboard, Users, Sessions, Bulk Message, SMS Report,
Customers (with coupon), Employees (photo and ID upload), Attendance, Departments, Budget, Expenses,
Income, Salary Template, Make Payment, GOP Deductions, Balance Sheet, General Ledger, Financial Overview,
Budget report, Detailed Summary, Sales (full report: Daily/Weekly/Monthly/Yearly, attendant,
department and status filters, attendant performance, category breakdown, Excel / Print / PDF), Print Out Report, Print Log, Purchase Request (single or
several items), Purchase Order, Received Items, Return Request, Purchase Voucher, Manage Stock,
Transfer Stock, Transfer Out, Account Groups, Accounts, Tax Dashboard, Tax Settings, Item (with VIP /
wholesale), Item Categories, Item Unit, Item Family, Store, Vendors, Accounts Receivable, Profile.

**POS (checkout page):**
- Selling: normal or VIP / wholesale prices, size pricing (inches by default, live price), edit price,
  discount, customer, and new customers.
- Paying: Hold / part pay or PAY with Full / Half buttons. The website's four payment methods (Cash,
  Mobile Money, Mobile Money & Cash, Credit Card). Receipts.
- Orders: load an order by number, held orders (load, print bill, merge with manager approval), a
  payment cart to pay several orders at once, and saved carts.
- Sales report, and open / close session.

**Production (view-*-order pages):** Digital Printing, Large Format, DTF, UV DTF and Label jobs.
Each has: accept, mark item done, confirm with finishing processes (soft-touch lamination for digital
printing only), pick-up notice, open attachment, print job ticket, and a processed-jobs date filter.
**Dispatch (givers page):** scan or type an order ID, assign delivery, mark delivered.

**Customers:** sign up from the login screen, Shop (description and file attachment per item,
checkout with MoMo or card like the website), My Orders (filters, track, re-order), My Payments
(filters), Track Order.

**Other pages the website has (reachable but not in its menu), under "Reports (more)", "Finance
(more)", "Staff (more)" and "Hotel":** Daily Income (day and date range, with staff / cashier /
method / department / category filters), Detailed Report (one day), Today's Orders, Cancelled Orders,
General Ledger and Accounts Receivable (one day), Stock Sheet, Refunds, Event / Hall Payments, To-do
List, Chef List, Cocktail Setup, Room Types, Rooms, Guests, Bookings, hotel Payments (with refunds),
Reservations, Housekeeping.

Every table can be searched, sorted by clicking a column, and exported to CSV (opens in Excel).
Double-click a row to see all its details. Each user sees the menu for their role, as on the website.

Not included: the website's template demo pages (icons, maps, typography, upgrade) and its
"Vendor Tax Code / Staff levels / Staff nights" menu links, which point to a page that doesn't exist.

## Settings
`config.py`: company name, server address, currency, timeouts, roles.

## Make an .exe (optional)
    pip install pyinstaller
    pyinstaller --noconsole --onefile --name AssempaFieDesktop main.py

## Using it on more computers

Nothing to install with pip: the app uses only what comes with Python.

1. Install Python 3.7 or newer on the computer (python.org). In the installer, keep
   **"tcl/tk and IDLE"** ticked (it is by default) and tick **"Add Python to PATH"**.
2. Copy the whole `desktop_app` folder to the computer (USB stick, network share, etc.).
   The `__pycache__` folder can be left out.
3. Double-click `run.bat`.

Each computer keeps its own offline copy and waiting changes in
`%APPDATA%\AssempaFieGraphicsDesktop`. All of them send their changes to the same online
database, so they stay in step. Each user must sign in once while online on a computer
before they can sign in on it offline.
