"""Tkinter GUI for the Taxi Booking System.

Screens
-------
login        : sign in for customers, drivers and administrators
register     : customer self-registration
admin_setup  : first-run creation of the single administrator account
customer     : book / edit / cancel trips, see own bookings
driver       : see assigned trips, mark a trip completed
admin        : see all bookings, assign drivers, add drivers

The GUI never touches the data files directly; it only calls TaxiService and
reports the errors it raises.
"""

from __future__ import annotations

import tkinter as tk
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import messagebox, ttk

from . import config
from .errors import TaxiError
from .models import ASSIGNED, CANCELLED, COMPLETED, PENDING
from .services import TaxiService
from .storage import FileManager, RecordStore

BG = "#f4f5f6"
CARD = "#ffffff"
ACCENT = "#344054"
ACCENT_DARK = "#202938"
ACCENT_SOFT = "#eef1f4"
TEXT = "#20252b"
MUTED = "#68717d"
DANGER = "#b54747"
DANGER_DARK = "#963b3b"
SUCCESS = "#28735b"
BORDER = "#e1e4e8"
FONT = "Helvetica"


# --------------------------------------------------------------------------
# small reusable widgets
# --------------------------------------------------------------------------
class ScrollTree(ttk.Frame):
    """A Treeview with a vertical scrollbar and stable row ids."""

    def __init__(self, parent, columns: list[tuple[str, int]], height: int = 12):
        super().__init__(parent, style="Card.TFrame")
        self.tree = ttk.Treeview(
            self,
            columns=[name for name, _ in columns],
            show="headings",
            height=height,
            selectmode="browse",
        )
        for name, width in columns:
            self.tree.heading(name, text=name)
            self.tree.column(name, width=width, minwidth=max(60, width // 2), anchor="w", stretch=True)
        scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.tree.tag_configure("cancelled", foreground="#98a2b3")
        self.tree.tag_configure("completed", foreground=SUCCESS)
        self.tree.tag_configure("assigned", foreground=ACCENT_DARK)

    def set_rows(self, rows: list[tuple[str, tuple, str]]) -> None:
        """rows: (iid, values tuple, status-tag)."""
        selected = self.selection()
        self.tree.delete(*self.tree.get_children())
        for iid, values, tag in rows:
            self.tree.insert("", "end", iid=iid, values=values, tags=(tag,) if tag else ())
        if selected and self.tree.exists(selected):
            self.tree.selection_set(selected)

    def selection(self) -> str | None:
        chosen = self.tree.selection()
        return chosen[0] if chosen else None


def add_field(
    parent,
    row: int,
    label: str,
    variable: tk.StringVar,
    *,
    show: str | None = None,
    width: int = 28,
) -> ttk.Entry:
    ttk.Label(parent, text=label, style="Field.TLabel").grid(
        row=row, column=0, sticky="w", pady=(0, 2)
    )
    entry = ttk.Entry(parent, textvariable=variable, width=width, show=show or "")
    entry.grid(row=row, column=1, sticky="we", pady=(0, 9), padx=(10, 0))
    return entry


def status_tag(status: str) -> str:
    return {
        CANCELLED: "cancelled",
        COMPLETED: "completed",
        ASSIGNED: "assigned",
    }.get(status, "")


def choose_from_list(parent, title: str, prompt: str, options: list[tuple[str, str]]) -> str | None:
    """Modal chooser. options: [(value, label)] -> chosen value or None."""
    result: dict[str, str | None] = {"value": None}
    dialog = tk.Toplevel(parent)
    dialog.title(title)
    dialog.configure(background=BG)
    dialog.transient(parent.winfo_toplevel())
    dialog.resizable(False, False)

    body = ttk.Frame(dialog, style="Card.TFrame", padding=20)
    body.pack(fill="both", expand=True, padx=12, pady=12)
    ttk.Label(body, text=prompt, style="H2.TLabel", wraplength=420).pack(anchor="w", pady=(0, 10))

    listbox = tk.Listbox(
        body,
        height=min(10, max(3, len(options) + 1)),
        width=52,
        activestyle="none",
        exportselection=False,
        borderwidth=1,
        relief="solid",
        highlightthickness=0,
    )
    for _, label in options:
        listbox.insert("end", label)
    if options:
        listbox.selection_set(0)
    listbox.pack(fill="both", expand=True, pady=(0, 12))

    buttons = ttk.Frame(body, style="Card.TFrame")
    buttons.pack(fill="x")

    def accept() -> None:
        chosen = listbox.curselection()
        if not chosen:
            return
        result["value"] = options[chosen[0]][0]
        dialog.destroy()

    ttk.Button(buttons, text="Assign", style="Accent.TButton", command=accept).pack(side="right")
    ttk.Button(buttons, text="Cancel", style="Ghost.TButton", command=dialog.destroy).pack(
        side="right", padx=(0, 8)
    )
    listbox.bind("<Double-Button-1>", lambda _event: accept())
    dialog.bind("<Return>", lambda _event: accept())
    dialog.bind("<Escape>", lambda _event: dialog.destroy())

    dialog.update_idletasks()
    parent_root = parent.winfo_toplevel()
    x = parent_root.winfo_rootx() + (parent_root.winfo_width() - dialog.winfo_width()) // 2
    y = parent_root.winfo_rooty() + (parent_root.winfo_height() - dialog.winfo_height()) // 3
    dialog.geometry(f"+{max(x, 0)}+{max(y, 0)}")
    dialog.grab_set()
    parent.wait_window(dialog)
    return result["value"]


class BasePage(ttk.Frame):
    """Common page chrome: heading row with a log-out button."""

    def __init__(self, parent, app: "TaxiApp"):
        super().__init__(parent, style="Page.TFrame", padding=(22, 18))
        self.app = app
        self.service: TaxiService = app.service
        self.user = app.current_user
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

    def add_header(self, title: str, subtitle: str = "", *, show_logout: bool = True) -> None:
        bar = ttk.Frame(self, style="Page.TFrame")
        bar.grid(row=0, column=0, sticky="we", pady=(0, 14))
        bar.columnconfigure(0, weight=1)
        ttk.Label(bar, text=title, style="Title.TLabel").grid(row=0, column=0, sticky="w")
        if subtitle:
            ttk.Label(bar, text=subtitle, style="MutedPage.TLabel").grid(
                row=1, column=0, sticky="w", pady=(2, 0)
            )
        if show_logout:
            ttk.Button(
                bar, text="Log out", style="Ghost.TButton", command=self.app.logout
            ).grid(row=0, column=1, rowspan=2, sticky="e", padx=(12, 0))


# --------------------------------------------------------------------------
# authentication pages
# --------------------------------------------------------------------------
class LoginPage(ttk.Frame):
    def __init__(self, parent, app: "TaxiApp"):
        super().__init__(parent, style="Page.TFrame")
        self.app = app
        self.service: TaxiService = app.service
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        card = ttk.Frame(self, style="Card.TFrame", padding=30)
        card.grid(row=0, column=0)
        card.columnconfigure(1, weight=1)

        ttk.Label(card, text="Taxi Booking System", style="Brand.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w"
        )
        ttk.Label(
            card,
            text="Sign in to book a taxi, view your trips or manage assignments.",
            style="Muted.TLabel",
            wraplength=360,
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 18))

        self.email = tk.StringVar()
        self.password = tk.StringVar()

        email_entry = add_field(card, 2, "Email address", self.email, width=30)
        password_entry = add_field(card, 3, "Password", self.password, show="\u2022", width=30)

        self.show_password = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            card,
            text="Show password",
            variable=self.show_password,
            command=lambda: password_entry.configure(
                show="" if self.show_password.get() else "\u2022"
            ),
        ).grid(row=4, column=1, sticky="w", padx=(10, 0))

        buttons = ttk.Frame(card, style="Card.TFrame")
        buttons.grid(row=5, column=0, columnspan=2, sticky="we", pady=(14, 0))
        buttons.columnconfigure(0, weight=1)
        ttk.Button(
            buttons, text="Sign in", style="Accent.TButton", command=self.do_login
        ).grid(row=0, column=0, sticky="we")

        ttk.Button(
            card,
            text="New customer? Create an account",
            style="Link.TButton",
            command=self.app.show_register,
        ).grid(row=6, column=0, columnspan=2, sticky="w", pady=(12, 0))

        if not self.service.has_admin():
            notice = ttk.Frame(card, style="Notice.TFrame", padding=(12, 10))
            notice.grid(row=7, column=0, columnspan=2, sticky="we", pady=(16, 0))
            notice.columnconfigure(0, weight=1)
            ttk.Label(
                notice,
                text="No administrator account exists yet. Create one to manage bookings.",
                style="Notice.TLabel",
                wraplength=300,
            ).grid(row=0, column=0, sticky="w")
            ttk.Button(
                notice,
                text="Set up administrator",
                style="Accent.TButton",
                command=self.app.show_admin_setup,
            ).grid(row=1, column=0, sticky="w", pady=(8, 0))

        email_entry.focus_set()
        for widget in (email_entry, password_entry):
            widget.bind("<Return>", lambda _event: self.do_login())

    def do_login(self) -> None:
        email = self.email.get().strip()
        password = self.password.get()
        try:
            user = self.service.login(email, password)
        except TaxiError as exc:
            messagebox.showerror("Sign in failed", str(exc), parent=self)
            self.password.set("")
            return
        self.password.set("")
        self.app.login_success(user)


class RegisterPage(ttk.Frame):
    def __init__(self, parent, app: "TaxiApp"):
        super().__init__(parent, style="Page.TFrame")
        self.app = app
        self.service: TaxiService = app.service
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        card = ttk.Frame(self, style="Card.TFrame", padding=26)
        card.grid(row=0, column=0)
        card.columnconfigure(1, weight=1)

        ttk.Label(card, text="Create a customer account", style="Brand.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w"
        )
        ttk.Label(
            card,
            text="Your details are stored on this computer only.",
            style="Muted.TLabel",
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 16))

        self.vars = {
            "name": tk.StringVar(),
            "address": tk.StringVar(),
            "phone": tk.StringVar(),
            "email": tk.StringVar(),
            "password": tk.StringVar(),
            "confirm": tk.StringVar(),
        }
        entries = [
            add_field(card, 2, "Full name", self.vars["name"]),
            add_field(card, 3, "Address", self.vars["address"]),
            add_field(card, 4, "Phone number", self.vars["phone"]),
            add_field(card, 5, "Email address", self.vars["email"]),
            add_field(card, 6, "Password", self.vars["password"], show="\u2022"),
            add_field(card, 7, "Confirm password", self.vars["confirm"], show="\u2022"),
        ]

        ttk.Label(
            card,
            text=(
                f"At least {config.MIN_PASSWORD_LENGTH} characters with an upper-case letter, "
                "a lower-case letter, a digit and a symbol."
            ),
            style="Hint.TLabel",
            wraplength=380,
        ).grid(row=8, column=0, columnspan=2, sticky="w", pady=(0, 12))

        actions = ttk.Frame(card, style="Card.TFrame")
        actions.grid(row=9, column=0, columnspan=2, sticky="we")
        actions.columnconfigure(0, weight=1)
        ttk.Button(
            actions, text="Create account", style="Accent.TButton", command=self.do_register
        ).grid(row=0, column=0, sticky="we")
        ttk.Button(
            actions, text="Back to sign in", style="Ghost.TButton", command=self.app.show_login
        ).grid(row=0, column=1, padx=(8, 0))

        entries[0].focus_set()
        for entry in entries:
            entry.bind("<Return>", lambda _event: self.do_register())

    def do_register(self) -> None:
        values = {key: var.get() for key, var in self.vars.items()}
        if values["password"] != values["confirm"]:
            messagebox.showerror("Check your details", "The passwords do not match.", parent=self)
            return
        try:
            customer = self.service.register_customer(
                values["name"],
                values["address"],
                values["phone"],
                values["email"],
                values["password"],
            )
        except TaxiError as exc:
            messagebox.showerror("Registration failed", str(exc), parent=self)
            return
        messagebox.showinfo(
            "Account created",
            f"Welcome {customer.name}. You can now sign in with {customer.email}.",
            parent=self,
        )
        self.app.show_login()


class AdminSetupPage(ttk.Frame):
    def __init__(self, parent, app: "TaxiApp"):
        super().__init__(parent, style="Page.TFrame")
        self.app = app
        self.service: TaxiService = app.service
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        card = ttk.Frame(self, style="Card.TFrame", padding=26)
        card.grid(row=0, column=0)
        card.columnconfigure(1, weight=1)

        ttk.Label(card, text="Set up the administrator", style="Brand.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w"
        )
        ttk.Label(
            card,
            text="This account can assign drivers to bookings. It is created once.",
            style="Muted.TLabel",
            wraplength=360,
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 16))

        self.vars = {
            "name": tk.StringVar(),
            "email": tk.StringVar(),
            "phone": tk.StringVar(),
            "password": tk.StringVar(),
            "confirm": tk.StringVar(),
        }
        first = add_field(card, 2, "Full name", self.vars["name"])
        add_field(card, 3, "Email address", self.vars["email"])
        add_field(card, 4, "Phone number", self.vars["phone"])
        add_field(card, 5, "Password", self.vars["password"], show="\u2022")
        add_field(card, 6, "Confirm password", self.vars["confirm"], show="\u2022")

        ttk.Label(
            card,
            text=(
                f"At least {config.MIN_PASSWORD_LENGTH} characters with an upper-case letter, "
                "a lower-case letter, a digit and a symbol."
            ),
            style="Hint.TLabel",
            wraplength=380,
        ).grid(row=7, column=0, columnspan=2, sticky="w", pady=(0, 12))

        actions = ttk.Frame(card, style="Card.TFrame")
        actions.grid(row=8, column=0, columnspan=2, sticky="we")
        actions.columnconfigure(0, weight=1)
        ttk.Button(
            actions, text="Create administrator", style="Accent.TButton", command=self.do_create
        ).grid(row=0, column=0, sticky="we")
        ttk.Button(
            actions, text="Back", style="Ghost.TButton", command=self.app.show_login
        ).grid(row=0, column=1, padx=(8, 0))

        first.focus_set()

    def do_create(self) -> None:
        values = {key: var.get() for key, var in self.vars.items()}
        if values["password"] != values["confirm"]:
            messagebox.showerror("Check your details", "The passwords do not match.", parent=self)
            return
        try:
            admin = self.service.create_admin(
                values["name"], values["email"], values["phone"], values["password"]
            )
        except TaxiError as exc:
            messagebox.showerror("Could not create administrator", str(exc), parent=self)
            return
        messagebox.showinfo(
            "Administrator created",
            f"Sign in as {admin.email} to assign drivers.",
            parent=self,
        )
        self.app.show_login()


# --------------------------------------------------------------------------
# customer dashboard
# --------------------------------------------------------------------------
class CustomerPage(BasePage):
    def __init__(self, parent, app: "TaxiApp"):
        super().__init__(parent, app)
        self.add_header(
            "Customer dashboard",
            f"Signed in as {self.user.name} ({self.user.email})",
        )
        self._editing: str | None = None

        body = ttk.Frame(self, style="Page.TFrame")
        body.grid(row=1, column=0, sticky="nsew")
        body.columnconfigure(0, weight=0, minsize=360)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        form_card = ttk.Frame(body, style="Card.TFrame", padding=18)
        form_card.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        form_card.columnconfigure(1, weight=1)

        self.form_title = ttk.Label(form_card, text="Book a taxi", style="H2.TLabel")
        self.form_title.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 12))

        default_day, default_time = self._default_when()
        self.pickup = tk.StringVar()
        self.dropoff = tk.StringVar()
        self.date = tk.StringVar(value=default_day)
        self.time = tk.StringVar(value=default_time)

        add_field(form_card, 1, "Pickup location", self.pickup, width=26)
        add_field(form_card, 2, "Drop-off location", self.dropoff, width=26)
        add_field(form_card, 3, "Date (YYYY-MM-DD)", self.date, width=26)
        add_field(form_card, 4, "Time (HH:MM)", self.time, width=26)

        ttk.Label(
            form_card,
            text=f"A trip occupies {config.TRIP_DURATION_MINUTES} minutes; the office assigns a driver.",
            style="Hint.TLabel",
            wraplength=310,
        ).grid(row=5, column=0, columnspan=2, sticky="w", pady=(0, 10))

        self.submit_button = ttk.Button(
            form_card, text="Book taxi", style="Accent.TButton", command=self.submit
        )
        self.submit_button.grid(row=6, column=0, columnspan=2, sticky="we")

        self.cancel_edit_button = ttk.Button(
            form_card, text="Cancel edit", style="Ghost.TButton", command=self.reset_form
        )
        self.cancel_edit_button.grid(row=7, column=0, columnspan=2, sticky="we", pady=(6, 0))
        self.cancel_edit_button.grid_remove()

        table_card = ttk.Frame(body, style="Card.TFrame", padding=18)
        table_card.grid(row=0, column=1, sticky="nsew")
        table_card.columnconfigure(0, weight=1)
        table_card.rowconfigure(1, weight=1)

        ttk.Label(table_card, text="My bookings", style="H2.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 10)
        )
        self.tree = ScrollTree(
            table_card,
            [
                ("Booking", 110),
                ("Pickup", 120),
                ("Drop-off", 120),
                ("Date", 90),
                ("Time", 60),
                ("Driver", 120),
                ("Status", 90),
            ],
            height=11,
        )
        self.tree.grid(row=1, column=0, sticky="nsew")

        actions = ttk.Frame(table_card, style="Card.TFrame")
        actions.grid(row=2, column=0, sticky="we", pady=(10, 0))
        ttk.Button(
            actions, text="Edit selected", style="Ghost.TButton", command=self.edit_selected
        ).pack(side="left")
        ttk.Button(
            actions, text="Cancel booking", style="Danger.TButton", command=self.cancel_selected
        ).pack(side="left", padx=(8, 0))
        ttk.Button(actions, text="Refresh", style="Ghost.TButton", command=self.refresh).pack(
            side="left", padx=(8, 0)
        )

        self.refresh()

    @staticmethod
    def _default_when() -> tuple[str, str]:
        moment = (datetime.now() + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
        return moment.strftime(config.DATE_FORMAT), moment.strftime(config.TIME_FORMAT)

    # -- helpers ----------------------------------------------------------
    def _refresh_user(self) -> None:
        self.user = self.app.current_user

    def refresh(self) -> None:
        self._refresh_user()
        try:
            self.service.load()
            bookings = self.service.list_bookings_for_customer(self.user)
        except TaxiError as exc:
            messagebox.showerror("Could not load bookings", str(exc), parent=self)
            return
        rows = []
        for booking in bookings:
            view = self.service.booking_view(booking)
            rows.append(
                (
                    booking.id,
                    (
                        view["id"],
                        view["pickup"],
                        view["dropoff"],
                        view["date"],
                        view["time"],
                        view["driver"],
                        view["status"],
                    ),
                    status_tag(booking.status),
                )
            )
        self.tree.set_rows(rows)

    def reset_form(self) -> None:
        self._editing = None
        self.pickup.set("")
        self.dropoff.set("")
        day, moment = self._default_when()
        self.date.set(day)
        self.time.set(moment)
        self.form_title.configure(text="Book a taxi")
        self.submit_button.configure(text="Book taxi")
        self.cancel_edit_button.grid_remove()

    def edit_selected(self) -> None:
        booking_id = self.tree.selection()
        if booking_id is None:
            messagebox.showinfo("Select a booking", "Choose a booking in the table first.", parent=self)
            return
        bookings = {b.id: b for b in self.service.list_bookings_for_customer(self.user)}
        booking = bookings.get(booking_id)
        if booking is None:
            messagebox.showerror("Not found", "That booking no longer exists.", parent=self)
            self.refresh()
            return
        if booking.status in (CANCELLED, COMPLETED):
            messagebox.showinfo(
                "Cannot edit", f"This booking is {booking.status.lower()} and cannot be changed.",
                parent=self,
            )
            return
        self._editing = booking.id
        self.pickup.set(booking.pickup)
        self.dropoff.set(booking.dropoff)
        self.date.set(booking.date)
        self.time.set(booking.time)
        self.form_title.configure(text=f"Edit booking {booking.id}")
        self.submit_button.configure(text="Save changes")
        self.cancel_edit_button.grid()

    def submit(self) -> None:
        if self._editing:
            try:
                self.service.update_booking(
                    self.user,
                    self._editing,
                    self.pickup.get(),
                    self.dropoff.get(),
                    self.date.get(),
                    self.time.get(),
                )
            except TaxiError as exc:
                messagebox.showerror("Could not update booking", str(exc), parent=self)
                return
            messagebox.showinfo("Booking updated", "Your trip details were saved.", parent=self)
        else:
            try:
                booking = self.service.book_taxi(
                    self.user,
                    self.pickup.get(),
                    self.dropoff.get(),
                    self.date.get(),
                    self.time.get(),
                )
            except TaxiError as exc:
                messagebox.showerror("Could not book taxi", str(exc), parent=self)
                return
            messagebox.showinfo(
                "Booking confirmed",
                f"Booking {booking.id} saved.\n"
                f"{booking.pickup} to {booking.dropoff}\n"
                f"{booking.date} at {booking.time}\n"
                "An administrator will assign your driver.",
                parent=self,
            )
        self.reset_form()
        self.refresh()

    def cancel_selected(self) -> None:
        booking_id = self.tree.selection()
        if booking_id is None:
            messagebox.showinfo("Select a booking", "Choose a booking in the table first.", parent=self)
            return
        if not messagebox.askyesno(
            "Cancel booking",
            f"Cancel booking {booking_id}? This cannot be undone.",
            parent=self,
        ):
            return
        try:
            self.service.cancel_booking(self.user, booking_id)
        except TaxiError as exc:
            messagebox.showerror("Could not cancel booking", str(exc), parent=self)
            return
        if self._editing == booking_id:
            self.reset_form()
        self.refresh()


# --------------------------------------------------------------------------
# driver dashboard
# --------------------------------------------------------------------------
class DriverPage(BasePage):
    def __init__(self, parent, app: "TaxiApp"):
        super().__init__(parent, app)
        self.add_header(
            "Driver dashboard",
            f"Signed in as {self.user.name} - licence {getattr(self.user, 'license_number', '')}",
        )

        card = ttk.Frame(self, style="Card.TFrame", padding=18)
        card.grid(row=1, column=0, sticky="nsew")
        card.columnconfigure(0, weight=1)
        card.rowconfigure(1, weight=1)

        ttk.Label(card, text="My assigned trips", style="H2.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 10)
        )
        self.tree = ScrollTree(
            card,
            [
                ("Booking", 110),
                ("Customer", 130),
                ("Pickup", 130),
                ("Drop-off", 130),
                ("Date", 90),
                ("Time", 60),
                ("Status", 90),
            ],
            height=13,
        )
        self.tree.grid(row=1, column=0, sticky="nsew")

        actions = ttk.Frame(card, style="Card.TFrame")
        actions.grid(row=2, column=0, sticky="we", pady=(10, 0))
        ttk.Button(
            actions, text="Mark completed", style="Accent.TButton", command=self.complete_selected
        ).pack(side="left")
        ttk.Button(actions, text="Refresh", style="Ghost.TButton", command=self.refresh).pack(
            side="left", padx=(8, 0)
        )

        self.refresh()

    def refresh(self) -> None:
        self.user = self.app.current_user
        try:
            self.service.load()
            trips = self.service.list_trips_for_driver(self.user)
        except TaxiError as exc:
            messagebox.showerror("Could not load trips", str(exc), parent=self)
            return
        rows = []
        for booking in trips:
            view = self.service.booking_view(booking)
            rows.append(
                (
                    booking.id,
                    (
                        view["id"],
                        view["customer"],
                        view["pickup"],
                        view["dropoff"],
                        view["date"],
                        view["time"],
                        view["status"],
                    ),
                    status_tag(booking.status),
                )
            )
        self.tree.set_rows(rows)

    def complete_selected(self) -> None:
        booking_id = self.tree.selection()
        if booking_id is None:
            messagebox.showinfo("Select a trip", "Choose a trip in the table first.", parent=self)
            return
        try:
            self.service.set_trip_status(self.user, booking_id, COMPLETED)
        except TaxiError as exc:
            messagebox.showerror("Could not update trip", str(exc), parent=self)
            return
        messagebox.showinfo("Trip completed", f"Trip {booking_id} marked completed.", parent=self)
        self.refresh()


# --------------------------------------------------------------------------
# administrator dashboard
# --------------------------------------------------------------------------
class AdminPage(BasePage):
    def __init__(self, parent, app: "TaxiApp"):
        super().__init__(parent, app)
        self.add_header(
            "Administrator dashboard",
            f"Signed in as {self.user.name} ({self.user.email})",
        )

        notebook = ttk.Notebook(self)
        notebook.grid(row=1, column=0, sticky="nsew")

        bookings_tab = ttk.Frame(notebook, style="Card.TFrame", padding=16)
        drivers_tab = ttk.Frame(notebook, style="Card.TFrame", padding=16)
        notebook.add(bookings_tab, text="All bookings")
        notebook.add(drivers_tab, text="Drivers")
        self.notebook = notebook

        # -- bookings -----------------------------------------------------
        bookings_tab.columnconfigure(0, weight=1)
        bookings_tab.rowconfigure(1, weight=1)
        ttk.Label(
            bookings_tab,
            text="Assign a driver to a booking. Overlapping trips for the same driver are refused.",
            style="Muted.TLabel",
        ).grid(row=0, column=0, sticky="w", pady=(0, 8))
        self.bookings_tree = ScrollTree(
            bookings_tab,
            [
                ("Booking", 100),
                ("Customer", 130),
                ("Pickup", 120),
                ("Drop-off", 120),
                ("Date", 90),
                ("Time", 60),
                ("Driver", 120),
                ("Status", 90),
            ],
            height=11,
        )
        self.bookings_tree.grid(row=1, column=0, sticky="nsew")

        actions = ttk.Frame(bookings_tab, style="Card.TFrame")
        actions.grid(row=2, column=0, sticky="we", pady=(10, 0))
        ttk.Button(
            actions, text="Assign driver", style="Accent.TButton", command=self.assign_selected
        ).pack(side="left")
        ttk.Button(
            actions, text="Cancel booking", style="Danger.TButton", command=self.cancel_selected
        ).pack(side="left", padx=(8, 0))
        ttk.Button(actions, text="Refresh", style="Ghost.TButton", command=self.refresh).pack(
            side="left", padx=(8, 0)
        )

        # -- drivers ------------------------------------------------------
        drivers_tab.columnconfigure(0, weight=1)
        drivers_tab.rowconfigure(2, weight=1)
        ttk.Label(
            drivers_tab,
            text="Add a driver account. The driver signs in with this email and password.",
            style="Muted.TLabel",
        ).grid(row=0, column=0, sticky="w", pady=(0, 8))

        form = ttk.Frame(drivers_tab, style="Card.TFrame")
        form.grid(row=1, column=0, sticky="we", pady=(0, 10))
        self.driver_vars = {
            "name": tk.StringVar(),
            "email": tk.StringVar(),
            "phone": tk.StringVar(),
            "license": tk.StringVar(),
            "password": tk.StringVar(),
        }
        fields = [
            ("Name", "name"),
            ("Email", "email"),
            ("Phone", "phone"),
            ("Licence", "license"),
            ("Password", "password"),
        ]
        for column, (label, key) in enumerate(fields):
            ttk.Label(form, text=label, style="Field.TLabel").grid(
                row=0, column=column, sticky="w", padx=(0 if column == 0 else 8, 0)
            )
            ttk.Entry(
                form,
                textvariable=self.driver_vars[key],
                width=18,
                show="\u2022" if key == "password" else "",
            ).grid(row=1, column=column, sticky="we", padx=(0 if column == 0 else 8, 0), pady=(2, 0))
            form.columnconfigure(column, weight=1)
        ttk.Button(
            form, text="Add driver", style="Accent.TButton", command=self.add_driver
        ).grid(row=1, column=len(fields), sticky="e", padx=(10, 0), pady=(2, 0))

        self.drivers_tree = ScrollTree(
            drivers_tab,
            [
                ("Driver", 120),
                ("Email", 200),
                ("Phone", 120),
                ("Licence", 110),
                ("Status", 90),
            ],
            height=8,
        )
        self.drivers_tree.grid(row=2, column=0, sticky="nsew")

        self.refresh()

    # -- data -------------------------------------------------------------
    def refresh(self) -> None:
        self.user = self.app.current_user
        try:
            self.service.load()
            bookings = self.service.list_all_bookings(self.user)
            drivers = self.service.list_drivers(self.user)
        except TaxiError as exc:
            messagebox.showerror("Could not load data", str(exc), parent=self)
            return
        booking_rows = []
        for booking in bookings:
            view = self.service.booking_view(booking)
            booking_rows.append(
                (
                    booking.id,
                    (
                        view["id"],
                        view["customer"],
                        view["pickup"],
                        view["dropoff"],
                        view["date"],
                        view["time"],
                        view["driver"],
                        view["status"],
                    ),
                    status_tag(booking.status),
                )
            )
        self.bookings_tree.set_rows(booking_rows)
        self.drivers_tree.set_rows(
            [
                (
                    driver.id,
                    (
                        driver.name,
                        driver.email,
                        driver.phone,
                        driver.license_number,
                        driver.status.title(),
                    ),
                    "",
                )
                for driver in drivers
            ]
        )

    # -- actions ----------------------------------------------------------
    def assign_selected(self) -> None:
        booking_id = self.bookings_tree.selection()
        if booking_id is None:
            messagebox.showinfo("Select a booking", "Choose a booking in the table first.", parent=self)
            return
        try:
            drivers = self.service.available_drivers(self.user, booking_id)
        except TaxiError as exc:
            messagebox.showerror("Cannot assign", str(exc), parent=self)
            return
        if not drivers:
            messagebox.showwarning(
                "No driver available",
                "Every driver already has an overlapping trip at that time, "
                "or no drivers have been added yet.",
                parent=self,
            )
            return
        options = [
            (driver.id, f"{driver.name}  -  {driver.license_number}  ({driver.email})")
            for driver in drivers
        ]
        chosen = choose_from_list(
            self, "Assign driver", f"Drivers available for booking {booking_id}:", options
        )
        if chosen is None:
            return
        try:
            booking = self.service.assign_driver(self.user, booking_id, chosen)
        except TaxiError as exc:
            messagebox.showerror("Could not assign driver", str(exc), parent=self)
            return
        messagebox.showinfo(
            "Driver assigned",
            f"{self.service.driver_name(booking.driver_id)} is now assigned to {booking.id}.",
            parent=self,
        )
        self.refresh()

    def cancel_selected(self) -> None:
        booking_id = self.bookings_tree.selection()
        if booking_id is None:
            messagebox.showinfo("Select a booking", "Choose a booking in the table first.", parent=self)
            return
        if not messagebox.askyesno(
            "Cancel booking", f"Cancel booking {booking_id}?", parent=self
        ):
            return
        try:
            self.service.cancel_booking(self.user, booking_id)
        except TaxiError as exc:
            messagebox.showerror("Could not cancel booking", str(exc), parent=self)
            return
        self.refresh()

    def add_driver(self) -> None:
        values = {key: var.get() for key, var in self.driver_vars.items()}
        try:
            driver = self.service.add_driver(
                self.user,
                values["name"],
                values["email"],
                values["phone"],
                values["license"],
                values["password"],
            )
        except TaxiError as exc:
            messagebox.showerror("Could not add driver", str(exc), parent=self)
            return
        messagebox.showinfo(
            "Driver added",
            f"{driver.name} can now sign in with {driver.email}.",
            parent=self,
        )
        for variable in self.driver_vars.values():
            variable.set("")
        self.refresh()


# --------------------------------------------------------------------------
# application shell
# --------------------------------------------------------------------------
class TaxiApp(tk.Tk):
    PAGES = {
        "login": LoginPage,
        "register": RegisterPage,
        "admin_setup": AdminSetupPage,
        "customer": CustomerPage,
        "driver": DriverPage,
        "admin": AdminPage,
    }

    def __init__(self, service: TaxiService):
        super().__init__()
        self.service = service
        self.current_user = None
        self.title("Taxi Booking System")
        self.geometry("1120x700")
        self.minsize(940, 620)
        self.configure(background=BG)
        self._configure_styles()

        self.container = ttk.Frame(self, style="Page.TFrame")
        self.container.pack(fill="both", expand=True)
        self._current: ttk.Frame | None = None
        self.show("login")

    def _configure_styles(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure("Page.TFrame", background=BG)
        style.configure("TFrame", background=CARD)
        style.configure("Card.TFrame", background=CARD)

        style.configure("TLabel", background=CARD, foreground=TEXT, font=(FONT, 10))
        style.configure("Page.TLabel", background=BG, foreground=TEXT, font=(FONT, 10))
        style.configure("Muted.TLabel", background=CARD, foreground=MUTED, font=(FONT, 9))
        style.configure("MutedPage.TLabel", background=BG, foreground=MUTED, font=(FONT, 9))
        style.configure("Hint.TLabel", background=CARD, foreground=MUTED, font=(FONT, 9))
        style.configure("Field.TLabel", background=CARD, foreground=TEXT, font=(FONT, 9))
        style.configure("Title.TLabel", background=BG, foreground=TEXT, font=(FONT, 17, "bold"))
        style.configure("H2.TLabel", background=CARD, foreground=TEXT, font=(FONT, 12, "bold"))
        style.configure("Brand.TLabel", background=CARD, foreground=TEXT, font=(FONT, 19, "bold"))
        style.configure("Notice.TFrame", background=ACCENT_SOFT)
        style.configure("Notice.TLabel", background=ACCENT_SOFT, foreground=TEXT, font=(FONT, 9))

        style.configure(
            "TEntry",
            padding=(8, 6),
            fieldbackground=CARD,
            foreground=TEXT,
            insertcolor=TEXT,
        )
        style.configure("TCheckbutton", background=CARD, foreground=MUTED, font=(FONT, 9))
        style.map("TCheckbutton", background=[("active", CARD)])

        style.configure(
            "Accent.TButton",
            background=ACCENT,
            foreground="white",
            font=(FONT, 10),
            padding=(13, 7),
            borderwidth=0,
        )
        style.map(
            "Accent.TButton",
            background=[("active", ACCENT_DARK), ("pressed", ACCENT_DARK), ("disabled", "#b8bec7")],
            foreground=[("disabled", "#f2f5fb")],
        )
        style.configure(
            "Ghost.TButton",
            background="#eceef1",
            foreground=TEXT,
            font=(FONT, 10),
            padding=(11, 7),
            borderwidth=0,
        )
        style.map("Ghost.TButton", background=[("active", "#dfe3e8")])
        style.configure(
            "Danger.TButton",
            background=DANGER,
            foreground="white",
            font=(FONT, 10),
            padding=(11, 7),
            borderwidth=0,
        )
        style.map("Danger.TButton", background=[("active", DANGER_DARK)])
        style.configure(
            "Link.TButton",
            background=CARD,
            foreground=ACCENT,
            font=(FONT, 9, "underline"),
            borderwidth=0,
            padding=(0, 2),
        )
        style.map("Link.TButton", background=[("active", CARD)], foreground=[("active", ACCENT_DARK)])

        style.configure(
            "Treeview",
            background=CARD,
            fieldbackground=CARD,
            foreground=TEXT,
            rowheight=28,
            font=(FONT, 9),
            borderwidth=0,
        )
        style.configure(
            "Treeview.Heading",
            background="#f0f1f3",
            foreground=MUTED,
            font=(FONT, 9, "bold"),
            padding=(7, 7),
        )
        style.map("Treeview", background=[("selected", ACCENT)], foreground=[("selected", "white")])

        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", background="#eceef1", foreground=MUTED, padding=(14, 8))
        style.map(
            "TNotebook.Tab",
            background=[("selected", CARD), ("active", "#e3e6ea")],
            foreground=[("selected", TEXT), ("active", TEXT)],
        )

    # -- navigation -------------------------------------------------------
    def show(self, name: str) -> None:
        if self._current is not None:
            self._current.destroy()
        page_class = self.PAGES[name]
        self._current = page_class(self.container, self)
        self._current.pack(fill="both", expand=True)

    def show_login(self) -> None:
        self.current_user = None
        self.show("login")

    def show_register(self) -> None:
        self.show("register")

    def show_admin_setup(self) -> None:
        self.show("admin_setup")

    def login_success(self, user) -> None:
        self.current_user = user
        role = getattr(user, "role", "")
        self.show({"customer": "customer", "driver": "driver", "admin": "admin"}.get(role, "login"))

    def logout(self) -> None:
        self.current_user = None
        self.show("login")


def run(data_dir: str | Path | None = None, storage: RecordStore | None = None) -> None:
    """Start the desktop application (text files by default, or *storage*)."""
    service = TaxiService(storage if storage is not None else FileManager(data_dir))
    app = TaxiApp(service)
    app.mainloop()


if __name__ == "__main__":  # pragma: no cover
    run()
