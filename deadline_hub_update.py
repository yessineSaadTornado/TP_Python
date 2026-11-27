
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import date, datetime, timedelta
import json
import os

FICHIER = "taches.json"

if os.path.exists(FICHIER):
    with open(FICHIER, "r", encoding="utf-8") as f:
        taches = json.load(f)
else:
    taches = []


def sauver():
    with open(FICHIER, "w", encoding="utf-8") as f:
        json.dump(taches, f, ensure_ascii=False, indent=2)


def jours(t):
    return (
        datetime.strptime(t["date"], "%Y-%m-%d").date()
        - date.today()
    ).days


def score(t):
    return t["diff"] * 2 + max(0, 15 - jours(t)) + (
        10 if jours(t) < 0 else 0
    )


def priorite(t):
    s = score(t)
    if s >= 20:
        return "Haute"
    elif s >= 12:
        return "Moyenne"
    else:
        return "Basse"


def rafraichir():
    tree.delete(*tree.get_children())

    for i, t in sorted(
        enumerate(taches),
        key=lambda x: (x[1]["fait"], -score(x[1]))
    ):
        tree.insert(
            "",
            "end",
            iid=str(i),
            tags=("fait" if t["fait"] else priorite(t),),
            values=(
                t["titre"],
                t["type"],
                t["date"],
                f"{jours(t)} j",
                t["diff"],
                priorite(t),
                "Terminée" if t["fait"] else "À faire"
            )
        )

    faites = sum(t["fait"] for t in taches)

    stats.config(
        text=f"À faire : {len(taches) - faites} | "
             f"Terminées : {faites} | Total : {len(taches)}"
    )

    barre["value"] = faites / len(taches) * 100 if taches else 0


def ajouter():
    try:
        datetime.strptime(e_date.get(), "%Y-%m-%d")

        t = {
            "titre": e_titre.get().strip(),
            "type": c_type.get(),
            "date": e_date.get(),
            "diff": int(s_diff.get()),
            "fait": False
        }

        if not t["titre"]:
            raise ValueError

    except ValueError:
        messagebox.showwarning(
            "Erreur",
            "Vérifiez le titre, la date (AAAA-MM-JJ) "
            "et la difficulté."
        )
        return

    taches.append(t)
    sauver()
    e_titre.delete(0, "end")
    rafraichir()


def selection():
    return int(tree.selection()[0]) if tree.selection() else None


def supprimer():
    i = selection()

    if i is not None:
        taches.pop(i)
        sauver()
        rafraichir()


def terminer():
    i = selection()

    if i is not None:
        taches[i]["fait"] = not taches[i]["fait"]
        sauver()
        rafraichir()


def rappels():
    urgentes = [
        f"• {t['titre']} ({jours(t)} j)"
        for t in taches
        if not t["fait"] and jours(t) <= 2
    ]

    if urgentes:
        messagebox.showwarning(
            "Rappel des échéances",
            "\n".join(urgentes)
        )


# Interface
app = tk.Tk()
app.title("Deadline Hub - Intelligent Student Task Manager")
app.geometry("850x500")

tk.Label(
    app,
    text="Deadline Hub",
    font=("Segoe UI", 20, "bold"),
    fg="#00a8cc"
).pack(pady=5)

form = tk.Frame(app)
form.pack(pady=5)

e_titre = tk.Entry(form, width=25)
e_titre.grid(row=0, column=0, padx=4)

c_type = ttk.Combobox(
    form,
    values=["Devoir", "Projet", "Examen"],
    state="readonly",
    width=8
)
c_type.current(0)
c_type.grid(row=0, column=1, padx=4)

e_date = tk.Entry(form, width=11)
e_date.insert(
    0,
    (date.today() + timedelta(days=7)).isoformat()
)
e_date.grid(row=0, column=2, padx=4)

s_diff = tk.Spinbox(form, from_=1, to=5, width=3)
s_diff.grid(row=0, column=3, padx=4)

tk.Button(
    form,
    text="Ajouter",
    command=ajouter,
    bg="#00a8cc",
    fg="white"
).grid(row=0, column=4, padx=4)

tk.Label(
    form,
    text="Titre | Type | Date (AAAA-MM-JJ) | Difficulté (1-5)",
    fg="gray"
).grid(row=1, columnspan=5)

cols = (
    "Titre", "Type", "Date limite", "Délai",
    "Difficulté", "Priorité", "Statut"
)

tree = ttk.Treeview(
    app,
    columns=cols,
    show="headings",
    height=14
)

for c in cols:
    tree.heading(c, text=c)
    tree.column(c, width=110)

tree.tag_configure("Haute", foreground="red")
tree.tag_configure("Moyenne", foreground="orange")
tree.tag_configure("Basse", foreground="green")
tree.tag_configure("fait", foreground="gray")

tree.pack(fill="both", expand=True, padx=10)

bas = tk.Frame(app)
bas.pack(pady=5)

tk.Button(
    bas,
    text="Terminer / Rouvrir",
    command=terminer
).pack(side="left", padx=5)

tk.Button(
    bas,
    text="Supprimer",
    command=supprimer
).pack(side="left", padx=5)

stats = tk.Label(app, font=("Segoe UI", 10, "bold"))
stats.pack()

barre = ttk.Progressbar(app, length=400)
barre.pack(pady=5)

rafraichir()
app.after(500, rappels)
app.mainloop()

