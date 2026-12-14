import sqlite3
import tkinter as tk
from contextlib import contextmanager
from datetime import datetime
from math import isfinite
from pathlib import Path
from tkinter import messagebox, ttk


DB_PATH = Path(__file__).with_name("services.db")
STATUSES = ("Новая", "В работе", "Выполнена", "Отменена")


class Database:
    def __init__(self, path=DB_PATH):
        self.path = path
        self.initialize()

    def connect(self):
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @contextmanager
    def connection(self):
        connection = self.connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def initialize(self):
        with self.connection() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS categories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    description TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS specialists (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    specialization TEXT NOT NULL,
                    category_id INTEGER NOT NULL REFERENCES categories(id),
                    rating REAL NOT NULL DEFAULT 0 CHECK(rating BETWEEN 0 AND 5),
                    experience INTEGER NOT NULL DEFAULT 0 CHECK(experience >= 0),
                    price REAL NOT NULL DEFAULT 0 CHECK(price >= 0),
                    contacts TEXT NOT NULL,
                    available INTEGER NOT NULL DEFAULT 1 CHECK(available IN (0, 1))
                );
                CREATE TABLE IF NOT EXISTS orders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    client TEXT NOT NULL,
                    specialist_id INTEGER REFERENCES specialists(id) ON DELETE SET NULL,
                    category_id INTEGER NOT NULL REFERENCES categories(id),
                    description TEXT NOT NULL,
                    address TEXT NOT NULL,
                    date_time TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'Новая'
                        CHECK(status IN ('Новая', 'В работе', 'Выполнена', 'Отменена')),
                    price REAL NOT NULL DEFAULT 0 CHECK(price >= 0)
                );
                """
            )
            db.executemany(
                "INSERT OR IGNORE INTO categories(name, description) VALUES (?, ?)",
                [
                    ("Сантехника", "Ремонт и установка сантехнического оборудования"),
                    ("Электрика", "Монтаж и ремонт электропроводки и приборов"),
                    ("Уборка", "Уборка квартир и домов"),
                ],
            )

            specialist_count = db.execute(
                "SELECT COUNT(*) FROM specialists"
            ).fetchone()[0]
            if specialist_count == 0:
                categories = {
                    row["name"]: row["id"]
                    for row in db.execute("SELECT id, name FROM categories")
                }
                db.executemany(
                    """
                    INSERT INTO specialists
                        (name, specialization, category_id, rating, experience,
                         price, contacts, available)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        ("Иван Петров", "Установка смесителей", categories["Сантехника"], 4.9, 8, 1800, "+7 900 111-22-33", 1),
                        ("Анна Смирнова", "Ремонт электропроводки", categories["Электрика"], 4.8, 6, 2200, "+7 900 444-55-66", 1),
                        ("Сергей Волков", "Уборка квартир", categories["Уборка"], 4.7, 5, 1500, "+7 900 777-88-99", 0),
                    ],
                )

            order_count = db.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
            if order_count == 0:
                specialists = {
                    row["name"]: (row["id"], row["category_id"])
                    for row in db.execute(
                        "SELECT id, name, category_id FROM specialists"
                    )
                }
                db.executemany(
                    """
                    INSERT INTO orders
                        (client, specialist_id, category_id, description, address,
                         date_time, status, price)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            "Мария Иванова",
                            specialists["Иван Петров"][0],
                            specialists["Иван Петров"][1],
                            "Заменить смеситель на кухне",
                            "ул. Лесная, 10",
                            datetime.now().strftime("%Y-%m-%d %H:%M"),
                            "Новая",
                            1800,
                        ),
                        (
                            "Олег Сидоров",
                            None,
                            specialists["Анна Смирнова"][1],
                            "Проверить розетку в комнате",
                            "пр-т Мира, 25",
                            datetime.now().strftime("%Y-%m-%d %H:%M"),
                            "В работе",
                            2200,
                        ),
                    ],
                )

    def categories(self):
        with self.connection() as db:
            return db.execute(
                "SELECT id, name, description FROM categories ORDER BY name"
            ).fetchall()

    def specialists(self, category_id=None):
        sql = """
            SELECT s.*, c.name AS category_name
            FROM specialists s JOIN categories c ON c.id = s.category_id
        """
        params = ()
        if category_id is not None:
            sql += " WHERE s.category_id = ?"
            params = (category_id,)
        with self.connection() as db:
            return db.execute(sql + " ORDER BY s.name", params).fetchall()

    def orders(self, status=None):
        sql = """
            SELECT o.*, s.name AS specialist_name, c.name AS category_name
            FROM orders o
            LEFT JOIN specialists s ON s.id = o.specialist_id
            JOIN categories c ON c.id = o.category_id
        """
        params = ()
        if status and status != "Все":
            sql += " WHERE o.status = ?"
            params = (status,)
        with self.connection() as db:
            return db.execute(sql + " ORDER BY o.id DESC", params).fetchall()


class FormDialog(tk.Toplevel):
    def __init__(self, parent, title, fields, initial, on_save):
        super().__init__(parent)
        self.title(title)
        self.transient(parent)
        self.resizable(False, False)
        self.fields = {field[0]: field for field in fields}
        self.variables = {}
        self.widgets = {}
        self.choice_maps = {}
        self.on_save = on_save

        body = ttk.Frame(self, padding=12)
        body.grid(sticky="nsew")
        for row, (key, label, kind, choices) in enumerate(fields):
            ttk.Label(body, text=label).grid(
                row=row, column=0, sticky="nw", padx=(0, 10), pady=5
            )
            value = initial.get(key, "")
            if kind == "textarea":
                widget = tk.Text(body, width=38, height=3, wrap="word")
                widget.insert("1.0", str(value))
                widget.grid(row=row, column=1, sticky="ew", pady=5)
                self.widgets[key] = widget
            elif kind == "combo":
                variable = tk.StringVar()
                widget = ttk.Combobox(
                    body, textvariable=variable, state="readonly", width=35
                )
                self.variables[key] = variable
                self.widgets[key] = widget
                self.set_choices(key, choices, value)
                widget.grid(row=row, column=1, sticky="ew", pady=5)
            else:
                variable = tk.StringVar(value=str(value))
                widget = ttk.Entry(body, textvariable=variable, width=38)
                self.variables[key] = variable
                self.widgets[key] = widget
                widget.grid(row=row, column=1, sticky="ew", pady=5)

        buttons = ttk.Frame(body)
        buttons.grid(row=len(fields), column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(buttons, text="Сохранить", command=self.save).pack(side="left", padx=4)
        ttk.Button(buttons, text="Отмена", command=self.destroy).pack(side="left", padx=4)
        self.bind("<Escape>", lambda _event: self.destroy())
        self.grab_set()
        self.focus_set()

    def set_choices(self, key, choices, selected=""):
        widget = self.widgets.get(key)
        if widget is None:
            return
        labels = [label for _value, label in choices]
        self.choice_maps[key] = {label: value for value, label in choices}
        widget["values"] = labels
        selected_label = next(
            (label for value, label in choices if str(value) == str(selected)), ""
        )
        self.variables[key].set(selected_label)

    def get_values(self):
        values = {}
        for key, (_key, _label, kind, _choices) in self.fields.items():
            if kind == "textarea":
                values[key] = self.widgets[key].get("1.0", "end-1c").strip()
            elif kind == "combo":
                label = self.variables[key].get()
                values[key] = self.choice_maps[key].get(label)
            else:
                values[key] = self.variables[key].get().strip()
        return values

    def save(self):
        try:
            if self.on_save(self.get_values()):
                self.destroy()
        except (ValueError, sqlite3.IntegrityError) as error:
            messagebox.showerror("Ошибка", str(error), parent=self)


class DispatcherApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Диспетчер бытовых услуг")
        self.geometry("1180x620")
        self.minsize(900, 480)
        self.db = Database()
        self.order_filter = tk.StringVar(value="Все")
        self.specialist_filter = tk.StringVar(value="Все категории")

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=10)
        self.build_orders_tab()
        self.build_specialists_tab()
        self.build_categories_tab()
        self.refresh_all()

    def make_table(self, parent, columns, headings, widths):
        table_frame = ttk.Frame(parent)
        table_frame.pack(fill="both", expand=True, pady=(8, 0))
        tree = ttk.Treeview(table_frame, columns=columns, show="headings")
        for column, heading, width in zip(columns, headings, widths):
            tree.heading(column, text=heading)
            tree.column(column, width=width, minwidth=60, anchor="w")
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        return tree

    def build_orders_tab(self):
        tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(tab, text="Заказы")
        toolbar = ttk.Frame(tab)
        toolbar.pack(fill="x")
        ttk.Button(toolbar, text="Добавить", command=self.add_order).pack(side="left", padx=3)
        ttk.Button(toolbar, text="Изменить / назначить", command=self.edit_order).pack(side="left", padx=3)
        ttk.Button(toolbar, text="Удалить", command=self.delete_order).pack(side="left", padx=3)
        ttk.Label(toolbar, text="Статус:").pack(side="left", padx=(18, 5))
        status_filter = ttk.Combobox(
            toolbar,
            textvariable=self.order_filter,
            values=("Все",) + STATUSES,
            state="readonly",
            width=14,
        )
        status_filter.pack(side="left")
        status_filter.bind("<<ComboboxSelected>>", lambda _event: self.refresh_orders())
        self.orders_tree = self.make_table(
            tab,
            ("id", "client", "specialist", "category", "description", "address", "date_time", "status", "price"),
            ("ID", "Клиент", "Специалист", "Категория", "Описание", "Адрес", "Дата и время", "Статус", "Цена"),
            (50, 130, 130, 110, 190, 140, 135, 95, 75),
        )

    def build_specialists_tab(self):
        tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(tab, text="Специалисты")
        toolbar = ttk.Frame(tab)
        toolbar.pack(fill="x")
        ttk.Button(toolbar, text="Добавить", command=self.add_specialist).pack(side="left", padx=3)
        ttk.Button(toolbar, text="Изменить", command=self.edit_specialist).pack(side="left", padx=3)
        ttk.Button(toolbar, text="Удалить", command=self.delete_specialist).pack(side="left", padx=3)
        ttk.Label(toolbar, text="Категория:").pack(side="left", padx=(18, 5))
        self.specialist_filter_box = ttk.Combobox(
            toolbar, textvariable=self.specialist_filter, state="readonly", width=22
        )
        self.specialist_filter_box.pack(side="left")
        self.specialist_filter_box.bind(
            "<<ComboboxSelected>>", lambda _event: self.refresh_specialists()
        )
        self.specialists_tree = self.make_table(
            tab,
            ("id", "name", "specialization", "category", "rating", "experience", "price", "contacts", "available"),
            ("ID", "Имя", "Специализация", "Категория", "Рейтинг", "Опыт, лет", "Цена", "Контакты", "Доступен"),
            (45, 130, 170, 110, 70, 75, 75, 145, 75),
        )

    def build_categories_tab(self):
        tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(tab, text="Категории")
        toolbar = ttk.Frame(tab)
        toolbar.pack(fill="x")
        ttk.Button(toolbar, text="Добавить", command=self.add_category).pack(side="left", padx=3)
        ttk.Button(toolbar, text="Изменить", command=self.edit_category).pack(side="left", padx=3)
        ttk.Button(toolbar, text="Удалить", command=self.delete_category).pack(side="left", padx=3)
        self.categories_tree = self.make_table(
            tab,
            ("id", "name", "description"),
            ("ID", "Название", "Описание"),
            (60, 220, 700),
        )

    def refresh_all(self):
        self.refresh_orders()
        self.refresh_specialists()
        self.refresh_categories()
        categories = self.db.categories()
        current = self.specialist_filter.get()
        filter_values = ["Все категории"] + [row["name"] for row in categories]
        self.specialist_filter_box["values"] = filter_values
        if current not in filter_values:
            self.specialist_filter.set("Все категории")

    @staticmethod
    def fill_tree(tree, rows, value_builder):
        tree.delete(*tree.get_children())
        for row in rows:
            tree.insert("", "end", iid=str(row["id"]), values=value_builder(row))

    def refresh_orders(self):
        rows = self.db.orders(self.order_filter.get())
        self.fill_tree(
            self.orders_tree,
            rows,
            lambda row: (
                row["id"], row["client"], row["specialist_name"] or "Не назначен",
                row["category_name"], row["description"], row["address"],
                row["date_time"], row["status"], f'{row["price"]:g}',
            ),
        )

    def refresh_specialists(self):
        categories = {row["name"]: row["id"] for row in self.db.categories()}
        selected_category = self.specialist_filter.get()
        category_id = categories.get(selected_category)
        rows = self.db.specialists(category_id)
        self.fill_tree(
            self.specialists_tree,
            rows,
            lambda row: (
                row["id"], row["name"], row["specialization"], row["category_name"],
                f'{row["rating"]:g}', row["experience"], f'{row["price"]:g}',
                row["contacts"], "Да" if row["available"] else "Нет",
            ),
        )

    def refresh_categories(self):
        self.fill_tree(
            self.categories_tree,
            self.db.categories(),
            lambda row: (row["id"], row["name"], row["description"]),
        )

    @staticmethod
    def selected_id(tree):
        selection = tree.selection()
        if not selection:
            messagebox.showinfo("Выбор записи", "Сначала выберите запись в таблице.")
            return None
        return int(selection[0])

    def record(self, table, record_id):
        with self.db.connection() as db:
            return db.execute(
                f"SELECT * FROM {table} WHERE id = ?", (record_id,)
            ).fetchone()

    def category_choices(self):
        return [(str(row["id"]), row["name"]) for row in self.db.categories()]

    def specialist_choices(self, category_id):
        return [("", "Не назначен")] + [
            (str(row["id"]), f'{row["name"]} — {row["specialization"]}')
            for row in self.db.specialists(category_id)
        ]

    @staticmethod
    def required(values, keys):
        for key, label in keys:
            if not values.get(key):
                raise ValueError(f"Заполните поле «{label}».")

    @staticmethod
    def number(value, label, minimum=0, maximum=None):
        try:
            result = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"Поле «{label}» должно быть числом.")
        if not isfinite(result):
            raise ValueError(f"Поле «{label}» должно быть конечным числом.")
        if result < minimum or (maximum is not None and result > maximum):
            range_text = f" от {minimum:g}" + (f" до {maximum:g}" if maximum is not None else "")
            raise ValueError(f"Поле «{label}» должно быть{range_text}.")
        return result

    def add_order(self):
        self.open_order_dialog()

    def edit_order(self):
        order_id = self.selected_id(self.orders_tree)
        if order_id is not None:
            self.open_order_dialog(order_id)

    def open_order_dialog(self, order_id=None):
        initial = dict(self.record("orders", order_id)) if order_id else {
            "date_time": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "status": "Новая",
            "price": "0",
        }
        categories = self.category_choices()
        if not categories:
            messagebox.showerror("Нет категорий", "Сначала добавьте категорию услуги.")
            return
        selected_category = str(initial.get("category_id") or categories[0][0])
        initial.setdefault("category_id", selected_category)
        fields = [
            ("client", "Клиент", "entry", []),
            ("category_id", "Категория", "combo", categories),
            ("specialist_id", "Специалист", "combo", self.specialist_choices(selected_category)),
            ("description", "Описание", "textarea", []),
            ("address", "Адрес", "entry", []),
            ("date_time", "Дата и время (ГГГГ-ММ-ДД ЧЧ:ММ)", "entry", []),
            ("status", "Статус", "combo", [(value, value) for value in STATUSES]),
            ("price", "Цена", "entry", []),
        ]

        def category_changed(_event):
            category_id = dialog.get_values().get("category_id")
            choices = self.specialist_choices(category_id)
            dialog.set_choices("specialist_id", choices, "")

        def save(values):
            self.required(
                values,
                (("client", "Клиент"), ("category_id", "Категория"),
                 ("description", "Описание"), ("address", "Адрес"),
                 ("date_time", "Дата и время"), ("status", "Статус")),
            )
            try:
                datetime.strptime(values["date_time"], "%Y-%m-%d %H:%M")
            except ValueError:
                raise ValueError("Дата и время должны быть в формате ГГГГ-ММ-ДД ЧЧ:ММ.")
            price = self.number(values["price"], "Цена")
            with self.db.connection() as db:
                if order_id:
                    db.execute(
                        """
                        UPDATE orders SET client=?, specialist_id=?, category_id=?,
                            description=?, address=?, date_time=?, status=?, price=?
                        WHERE id=?
                        """,
                        (values["client"], values["specialist_id"] or None,
                         values["category_id"], values["description"], values["address"],
                         values["date_time"], values["status"], price, order_id),
                    )
                else:
                    db.execute(
                        """
                        INSERT INTO orders
                            (client, specialist_id, category_id, description, address,
                             date_time, status, price)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (values["client"], values["specialist_id"] or None,
                         values["category_id"], values["description"], values["address"],
                         values["date_time"], values["status"], price),
                    )
            self.refresh_orders()
            return True

        dialog = FormDialog(
            self, "Изменить заказ" if order_id else "Новый заказ", fields, initial, save
        )
        dialog.widgets["category_id"].bind("<<ComboboxSelected>>", category_changed)

    def delete_order(self):
        order_id = self.selected_id(self.orders_tree)
        if order_id is not None and messagebox.askyesno(
            "Удаление заказа", "Удалить выбранный заказ?"
        ):
            with self.db.connection() as db:
                db.execute("DELETE FROM orders WHERE id = ?", (order_id,))
            self.refresh_orders()

    def add_specialist(self):
        self.open_specialist_dialog()

    def edit_specialist(self):
        specialist_id = self.selected_id(self.specialists_tree)
        if specialist_id is not None:
            self.open_specialist_dialog(specialist_id)

    def open_specialist_dialog(self, specialist_id=None):
        initial = dict(self.record("specialists", specialist_id)) if specialist_id else {
            "rating": "0", "experience": "0", "price": "0", "available": "1"
        }
        categories = self.category_choices()
        if not categories:
            messagebox.showerror("Нет категорий", "Сначала добавьте категорию услуги.")
            return
        fields = [
            ("name", "Имя", "entry", []),
            ("specialization", "Специализация", "entry", []),
            ("category_id", "Категория", "combo", categories),
            ("rating", "Рейтинг (0–5)", "entry", []),
            ("experience", "Опыт, лет", "entry", []),
            ("price", "Цена", "entry", []),
            ("contacts", "Контакты", "entry", []),
            ("available", "Доступен", "combo", [("1", "Да"), ("0", "Нет")]),
        ]

        def save(values):
            self.required(
                values,
                (("name", "Имя"), ("specialization", "Специализация"),
                 ("category_id", "Категория"), ("contacts", "Контакты"),
                 ("available", "Доступен")),
            )
            rating = self.number(values["rating"], "Рейтинг", 0, 5)
            experience_value = self.number(values["experience"], "Опыт")
            if not experience_value.is_integer():
                raise ValueError("Опыт должен быть целым числом лет.")
            experience = int(experience_value)
            price = self.number(values["price"], "Цена")
            with self.db.connection() as db:
                params = (
                    values["name"], values["specialization"], values["category_id"],
                    rating, experience, price, values["contacts"], values["available"],
                )
                if specialist_id:
                    db.execute(
                        """
                        UPDATE specialists SET name=?, specialization=?, category_id=?,
                            rating=?, experience=?, price=?, contacts=?, available=?
                        WHERE id=?
                        """,
                        params + (specialist_id,),
                    )
                else:
                    db.execute(
                        """
                        INSERT INTO specialists
                            (name, specialization, category_id, rating, experience,
                             price, contacts, available)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        params,
                    )
            self.refresh_all()
            return True

        FormDialog(
            self, "Изменить специалиста" if specialist_id else "Новый специалист",
            fields, initial, save,
        )

    def delete_specialist(self):
        specialist_id = self.selected_id(self.specialists_tree)
        if specialist_id is not None and messagebox.askyesno(
            "Удаление специалиста",
            "Удалить выбранного специалиста? В заказах он станет неназначенным.",
        ):
            with self.db.connection() as db:
                db.execute("DELETE FROM specialists WHERE id = ?", (specialist_id,))
            self.refresh_all()

    def add_category(self):
        self.open_category_dialog()

    def edit_category(self):
        category_id = self.selected_id(self.categories_tree)
        if category_id is not None:
            self.open_category_dialog(category_id)

    def open_category_dialog(self, category_id=None):
        initial = dict(self.record("categories", category_id)) if category_id else {}
        fields = [
            ("name", "Название", "entry", []),
            ("description", "Описание", "textarea", []),
        ]

        def save(values):
            self.required(values, (("name", "Название"),))
            with self.db.connection() as db:
                if category_id:
                    db.execute(
                        "UPDATE categories SET name=?, description=? WHERE id=?",
                        (values["name"], values["description"], category_id),
                    )
                else:
                    db.execute(
                        "INSERT INTO categories(name, description) VALUES (?, ?)",
                        (values["name"], values["description"]),
                    )
            self.refresh_all()
            return True

        FormDialog(
            self, "Изменить категорию" if category_id else "Новая категория",
            fields, initial, save,
        )

    def delete_category(self):
        category_id = self.selected_id(self.categories_tree)
        if category_id is not None and messagebox.askyesno(
            "Удаление категории",
            "Удалить категорию? Это невозможно, пока к ней привязаны специалисты или заказы.",
        ):
            try:
                with self.db.connection() as db:
                    db.execute("DELETE FROM categories WHERE id = ?", (category_id,))
            except sqlite3.IntegrityError:
                messagebox.showerror(
                    "Нельзя удалить категорию",
                    "Сначала переназначьте или удалите связанных специалистов и заказы.",
                )
                return
            self.refresh_all()


if __name__ == "__main__":
    DispatcherApp().mainloop()
