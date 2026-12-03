#!/usr/bin/env python3
"""GUI Windows portable — RI Gardes.

Une seule action : choisir le classeur Excel de la secrétaire. Le programme
écrit une copie remplie à côté de l'original, avec le suffixe ``_completed``,
et un classeur propre ``_NEW-ROUND`` (crédits conservés, semaines et
attributions vidées) à utiliser comme entrée du round suivant.

Second bouton : après modification manuelle des noms de garde dans un
``_completed`` (swap), recalcule les crédits et écrit ``_swap_completed`` et
``_swap_NEW-ROUND``.
"""

from __future__ import annotations

import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from gardes.excel_pipeline import looks_like_output, process
from gardes.swap import recalculate

APP_TITLE = "RI Gardes"


def _desktop_dir() -> Path:
    home = Path.home()
    for candidate in (home / "Desktop", home / "OneDrive" / "Desktop"):
        if candidate.is_dir():
            return candidate
    return home


class App:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        root.title("RI Gardes — répartition")
        root.resizable(False, False)

        frame = ttk.Frame(root, padding=24)
        frame.pack(fill="both", expand=True)

        ttk.Label(
            frame,
            text="Répartition des gardes RI",
            font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w")

        ttk.Label(
            frame,
            text=(
                "Choisis le classeur Excel de la secrétaire. Le fichier rempli sera "
                "enregistré à côté de l'original, avec le suffixe _completed, "
                "ainsi qu'un fichier _NEW-ROUND (crédits conservés, semaines vidées) "
                "à utiliser comme point de départ du prochain round."
            ),
            wraplength=520,
            justify="left",
        ).pack(anchor="w", pady=(8, 18))

        buttons = ttk.Frame(frame)
        buttons.pack(anchor="w")
        self.button = ttk.Button(
            buttons,
            text="Ouvrir un fichier Excel…",
            command=self.choose,
        )
        self.button.pack(side="left", ipadx=8, ipady=4)
        self.swap_button = ttk.Button(
            buttons,
            text="Recalculer après modifications…",
            command=self.choose_swap,
        )
        self.swap_button.pack(side="left", padx=(12, 0), ipadx=8, ipady=4)

        ttk.Label(
            frame,
            text=(
                "Modifications manuelles : dans le fichier _completed, changer "
                "uniquement les noms des colonnes « Première ligne » et « Deuxième "
                "ligne » du planning, enregistrer, puis « Recalculer après "
                "modifications… ». Les crédits sont mis à jour dans _swap_completed "
                "et _swap_NEW-ROUND."
            ),
            wraplength=520,
            justify="left",
            foreground="#555555",
        ).pack(anchor="w", pady=(10, 0))

        self.status = tk.Label(
            frame,
            text="Prêt.",
            fg="#555555",
            anchor="w",
            justify="left",
            wraplength=520,
        )
        self.status.pack(anchor="w", fill="x", pady=(18, 0))

        self._center(640, 400)

    def _center(self, width: int, height: int) -> None:
        self.root.update_idletasks()
        x = max(0, (self.root.winfo_screenwidth() - width) // 2)
        y = max(0, (self.root.winfo_screenheight() - height) // 2)
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    def _set_status(self, text: str, color: str) -> None:
        self.status.config(text=text, fg=color)

    def choose(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Choisir le classeur Excel",
            initialdir=str(_desktop_dir()),
            filetypes=[("Classeur Excel", "*.xlsx"), ("Tous les fichiers", "*.*")],
        )
        if not path:
            return
        if looks_like_output(path) and not messagebox.askyesno(
            APP_TITLE,
            f"Le fichier choisi contient le mot « completed » :\n{Path(path).name}\n\n"
            "C'est normalement un fichier de sortie. Êtes-vous sûr d'utiliser "
            "le bon fichier source ?\n\n"
            "(Pour le round suivant, utilisez plutôt le fichier _NEW-ROUND.)\n\n"
            "Continuer quand même ?",
            icon="warning",
            default="no",
            parent=self.root,
        ):
            self._set_status("Annulé.", "#555555")
            return
        self._start(process, path)

    def choose_swap(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Choisir le fichier _completed modifié",
            initialdir=str(_desktop_dir()),
            filetypes=[("Classeur Excel", "*.xlsx"), ("Tous les fichiers", "*.*")],
        )
        if not path:
            return
        self._start(recalculate, path)

    def _set_buttons(self, state: str) -> None:
        self.button.config(state=state)
        self.swap_button.config(state=state)

    def _start(self, func, path: str) -> None:
        self._set_buttons("disabled")
        self._set_status("Traitement en cours…", "#555555")
        threading.Thread(target=self._worker, args=(func, path), daemon=True).start()

    def _worker(self, func, path: str) -> None:
        try:
            result = func(path)
        except PermissionError as exc:
            name = Path(exc.filename).name if exc.filename else "le fichier"
            message = (
                f"Impossible d'écrire {name} : il est probablement ouvert dans Excel. "
                "Fermez-le puis recommencez."
            )
            self.root.after(0, lambda m=message: self._failed(m))
            return
        except Exception as exc:  # message lisible pour l'utilisateur
            message = str(exc).strip() or type(exc).__name__
            self.root.after(0, lambda m=message: self._failed(m))
            return
        self.root.after(0, lambda r=result: self._succeeded(r))

    def _succeeded(self, result: dict) -> None:
        self._set_buttons("normal")
        warnings = result.get("warnings") or []
        if "changes" in result:  # recalcul après swap : on montre les avertissements
            shown = "\n".join(f"• {w}" for w in warnings[:15])
            if len(warnings) > 15:
                shown += f"\n… et {len(warnings) - 15} autre(s)."
            text = f"{result['changes']} case(s) de garde modifiée(s). Crédits recalculés."
            if warnings:
                text += f"\n\nÀ vérifier :\n{shown}"
            messagebox.showinfo(APP_TITLE, text, parent=self.root)
        files = f"{result['output']}\nProchain round : {result['new_round']}"
        if warnings:
            self._set_status(
                f"Terminé ({len(warnings)} avertissement(s)) :\n{files}",
                "#8a5a00",
            )
        else:
            self._set_status(f"Terminé :\n{files}", "#1a7f37")

    def _failed(self, message: str) -> None:
        self._set_buttons("normal")
        self._set_status("Échec. Voir le message d'erreur.", "#b42318")
        messagebox.showerror(APP_TITLE, message, parent=self.root)


def main() -> None:
    try:  # texte net sur les écrans Windows haute densité
        from ctypes import windll

        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
