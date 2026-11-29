"""
Étude de détection d'anomalies sur données RÉELLES : jeu public SKAB
(Skoltech Anomaly Benchmark, banc d'essai pompe + vannes, 8 capteurs, 1 mesure/s).

Objectif : vérifier qu'une méthode statistique simple détecte de vraies défaillances
de pompe et de vannes, avant de l'utiliser dans l'usine virtuelle.

Protocole (classique sur SKAB) :
  - chaque expérience commence par une période normale : les 400 premières secondes
    servent à apprendre le "comportement normal" de cette expérience ;
  - on détecte ensuite les anomalies sur le reste de l'expérience ;
  - on compare aux étiquettes réelles (colonne "anomaly").

Méthodes comparées :
  - T² de Hotelling (distance de Mahalanobis) : écart au comportement normal en tenant
    compte des corrélations entre capteurs ;
  - Isolation Forest : méthode d'apprentissage automatique non supervisée ;
  - référence naïve : "toujours anomalie" (pour juger si les scores ont un sens).

Usage :
    git clone --depth 1 https://github.com/waico/SKAB.git data/SKAB
    python ml/etude_skab.py
"""
import glob
import warnings
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import f1_score, matthews_corrcoef, precision_score, recall_score
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore")

DOSSIER_SKAB = Path("data/SKAB/data")
DOSSIER_SORTIE = Path("ml/resultats")
CAPTEURS = ["Accelerometer1RMS", "Accelerometer2RMS", "Current", "Pressure",
            "Temperature", "Thermocouple", "Voltage", "Volume Flow RateRMS"]
N_APPRENTISSAGE = 400     # secondes de fonctionnement normal au début de chaque expérience
QUANTILE_SEUIL = 0.99     # seuil = 99e centile du score sur la période normale...
MARGE_T2 = 1.5            # ... multiplié par une marge (T² : score sans borne, marge large)
MARGE_IF = 1.0            # (Isolation Forest : score borné entre 0 et 1, pas de marge)
FENETRE_LISSAGE = 5       # médiane glissante sur 5 s pour ignorer les pics isolés


def charger_experiences():
    fichiers = sorted(glob.glob(str(DOSSIER_SKAB / "valve1" / "*.csv"))
                      + glob.glob(str(DOSSIER_SKAB / "valve2" / "*.csv"))
                      + glob.glob(str(DOSSIER_SKAB / "other" / "*.csv")))
    if not fichiers:
        raise SystemExit("SKAB introuvable. Lancer : "
                         "git clone --depth 1 https://github.com/waico/SKAB.git data/SKAB")
    return [(Path(f).parent.name, Path(f).stem,
             pd.read_csv(f, sep=";", index_col="datetime", parse_dates=True))
            for f in fichiers]


def score_hotelling(X_normal, X):
    """Distance de Mahalanobis au comportement normal (statistique T² de Hotelling)."""
    moyenne = X_normal.mean(axis=0)
    inverse_cov = np.linalg.pinv(np.cov(X_normal.T))
    ecart = X - moyenne
    return np.einsum("ij,jk,ik->i", ecart, inverse_cov, ecart)


def score_isolation_forest(X_normal, X):
    modele = IsolationForest(n_estimators=200, random_state=0).fit(X_normal)
    return -modele.score_samples(X)


def detecter(df, methode):
    """Renvoie (score lissé, seuil, prédictions 0/1) pour une expérience."""
    marge = MARGE_T2 if methode is score_hotelling else MARGE_IF
    X = StandardScaler().fit(df[CAPTEURS].values[:N_APPRENTISSAGE]).transform(df[CAPTEURS].values)
    score = methode(X[:N_APPRENTISSAGE], X)
    score = pd.Series(score).rolling(FENETRE_LISSAGE, min_periods=1).median().values
    seuil = np.quantile(score[:N_APPRENTISSAGE], QUANTILE_SEUIL) * marge
    return score, seuil, (score > seuil).astype(int)


def delai_detection(y_vrai, y_pred):
    """Secondes entre le début réel de la première anomalie et sa première détection."""
    debuts = np.flatnonzero(y_vrai == 1)
    if len(debuts) == 0:
        return None
    detections = np.flatnonzero((y_pred == 1) & (np.arange(len(y_pred)) >= debuts[0]))
    return int(detections[0] - debuts[0]) if len(detections) else None


def evaluer(experiences, methode):
    lignes, tout_vrai, tout_pred = [], [], []
    for groupe, nom, df in experiences:
        _, _, pred = detecter(df, methode)
        y = df["anomaly"].values.astype(int)
        y, pred = y[N_APPRENTISSAGE:], pred[N_APPRENTISSAGE:]
        tout_vrai.append(y)
        tout_pred.append(pred)
        lignes.append({"groupe": groupe, "experience": nom,
                       "delai_s": delai_detection(y, pred),
                       "fausses_alarmes_%": round(100 * pred[y == 0].mean(), 1) if (y == 0).any() else None})
    y, p = np.concatenate(tout_vrai), np.concatenate(tout_pred)
    global_ = {"F1": f1_score(y, p), "MCC": matthews_corrcoef(y, p),
               "precision": precision_score(y, p), "rappel": recall_score(y, p)}
    return global_, pd.DataFrame(lignes)


def figure_exemple(experiences, chemin, groupe="valve1", nom="15"):
    """Trace une expérience : capteurs, score, seuil et zone anormale réelle."""
    df = next(d for g, n, d in experiences if g == groupe and n == nom)
    score, seuil, _ = detecter(df, score_hotelling)
    t = np.arange(len(df))
    fig, axes = plt.subplots(2, 1, figsize=(11, 6), sharex=True)
    for capteur, libelle in [("Pressure", "Pression"), ("Volume Flow RateRMS", "Débit"),
                             ("Accelerometer1RMS", "Vibration")]:
        x = df[capteur].values
        normal = x[:N_APPRENTISSAGE]
        axes[0].plot(t, (x - normal.mean()) / (normal.std() + 1e-9), label=libelle, linewidth=1)
    axes[0].set_ylabel("Écart au normal (σ)")
    axes[0].set_title(f"SKAB {groupe}/{nom} : fermeture de vanne sur un banc pompe réel")
    axes[0].legend(loc="upper left")
    axes[1].plot(t, score, color="black", label="Score T² de Hotelling (lissé)")
    axes[1].axhline(seuil, color="red", linestyle="--", label="Seuil de détection")
    axes[1].set_yscale("log")
    axes[1].set_xlabel("Temps (s) — la ligne pointillée grise marque la fin de l'apprentissage")
    axes[1].legend(loc="upper left")
    for ax in axes:
        ax.fill_between(t, 0, 1, where=df["anomaly"].values == 1, color="orange", alpha=0.2,
                        transform=ax.get_xaxis_transform())
        ax.axvline(N_APPRENTISSAGE, color="grey", linestyle=":")
    axes[0].text(0.99, 0.95, "zone orange = anomalie réelle (étiquette SKAB)", ha="right", va="top",
                 transform=axes[0].transAxes, fontsize=9)
    fig.tight_layout()
    fig.savefig(chemin, dpi=120)
    plt.close(fig)


def main():
    experiences = charger_experiences()
    DOSSIER_SORTIE.mkdir(parents=True, exist_ok=True)
    print(f"{len(experiences)} expériences SKAB chargées "
          f"({sum(len(d) for _, _, d in experiences)} mesures).\n")

    resultats = {}
    for nom, methode in [("T² de Hotelling", score_hotelling), ("Isolation Forest", score_isolation_forest)]:
        resultats[nom] = evaluer(experiences, methode)

    y = np.concatenate([d["anomaly"].values[N_APPRENTISSAGE:] for _, _, d in experiences]).astype(int)
    naif = {"F1": f1_score(y, np.ones_like(y)), "MCC": 0.0, "precision": y.mean(), "rappel": 1.0}

    tableau = pd.DataFrame({nom: r[0] for nom, r in resultats.items()} | {"Référence « toujours anomalie »": naif}).T
    print("Résultats globaux (toutes expériences) :")
    print(tableau.round(3).to_string(), "\n")

    detail = resultats["T² de Hotelling"][1]
    par_groupe = detail.groupby("groupe").agg(
        experiences=("experience", "count"),
        delai_median_s=("delai_s", "median"),
        detectees=("delai_s", lambda s: f"{s.notna().sum()}/{len(s)}"),
        fausses_alarmes_moy_pct=("fausses_alarmes_%", "mean"))
    print("T² de Hotelling — détail par type de défaut (other = fuites, balourd, cavitation...) :")
    print(par_groupe.round(1).to_string(), "\n")

    figure_exemple(experiences, DOSSIER_SORTIE / "skab_exemple_vanne.png")
    tableau.round(3).to_csv(DOSSIER_SORTIE / "resultats_globaux.csv")
    par_groupe.round(1).to_csv(DOSSIER_SORTIE / "resultats_par_groupe.csv")
    print(f"Figure et tableaux enregistrés dans {DOSSIER_SORTIE}/")


if __name__ == "__main__":
    main()