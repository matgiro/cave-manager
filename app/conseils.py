"""Description et plats conseillés par défaut, quand la fiche n'a pas encore son propre texte.

Le premier cas qui convient gagne : cépage écrit sur la fiche, appellation, région, puis type de vin."""

from __future__ import annotations

import re
import unicodedata

BULLES = ("champagne", "petillant")

# (types, cépages, description, plats)
CEPAGES = [
    ("blanc", "gewurztraminer", "Blanc très parfumé, sur la rose, le litchi et les épices. Il est ample, souvent avec un peu de douceur.",
     "Munster, foie gras, canard à l’orange, cuisine thaïe ou indienne, tarte aux fruits."),
    ("blanc", "riesling", "Blanc sec et droit, aux arômes d’agrumes et de fleurs, avec une belle fraîcheur.",
     "Choucroute, poisson, fruits de mer, volaille à la crème, fromage de chèvre."),
    ("blanc", "pinot gris", "Blanc ample et rond, aux arômes de fruits jaunes, de miel et de sous-bois.",
     "Volaille rôtie, veau aux champignons, terrine, risotto, fromages à pâte cuite."),
    ("blanc", "sylvaner|pinot blanc|auxerrois|chasselas", "Blanc sec, léger et désaltérant, au fruit simple et net.",
     "Charcuterie, quiche, asperges, poisson grillé, apéritif."),
    ("blanc", "muscat", "Blanc très aromatique, qui rappelle le raisin frais qu’on croque.",
     "Asperges, apéritif, cuisine asiatique douce, tarte aux fruits."),
]

# (types, appellations, description, plats)
APPELLATIONS = [
    # Beaujolais
    ("rouge", "Morgon|Moulin-à-Vent|Chénas|Juliénas|Côte de Brouilly",
     "Un des crus du Beaujolais les plus solides, issu du gamay. Fruits noirs, cerise et épices, avec assez de matière pour bien vieillir.",
     "Bœuf bourguignon, coq au vin, entrecôte, pigeon, fromages affinés comme l’époisses."),
    ("rouge", "Brouilly|Régnié|Chiroubles|Fleurie|Saint-Amour",
     "Cru du Beaujolais issu du gamay. Un rouge souple et fruité, sur la cerise, la framboise et parfois la violette. À servir un peu frais.",
     "Charcuterie, volaille rôtie, saucisson chaud, petit salé, saint-marcellin."),
    ("blanc", "Beaujolais|Beaujolais-Villages", "Blanc de chardonnay, rond et frais, aux arômes de fruits blancs et de fleurs.",
     "Volaille à la crème, quenelles, poisson, gougères, fromage de chèvre."),
    # Bordeaux
    ("blanc", "Sauternes|Barsac|Sainte-Croix-du-Mont|Loupiac|Monbazillac",
     "Grand blanc liquoreux, tiré de raisins très mûrs ou touchés par la pourriture noble. Miel, abricot confit et fruits exotiques.",
     "Foie gras, roquefort, volaille à la crème, tarte aux abricots, ananas rôti."),
    ("rouge", "Pauillac|Saint-Julien|Saint-Estèphe|Margaux|Haut-Médoc|Médoc|Moulis-en-Médoc|Listrac-Médoc",
     "Rouge du Médoc où le cabernet sauvignon tient une grande place. Cassis, cèdre et tabac, avec des tanins fermes qui s’assouplissent en vieillissant.",
     "Côte de bœuf, gigot d’agneau, canard, gibier, saint-nectaire."),
    ("rouge", "Pomerol|Lalande-de-Pomerol|Saint-Émilion|Saint-Émilion Grand Cru|Montagne-Saint-Émilion|Lussac-Saint-Émilion|Puisseguin-Saint-Émilion|Fronsac|Castillon Côtes de Bordeaux",
     "Rouge de la rive droite, où domine le merlot. Il est rond et charnu, sur la prune, les fruits noirs et le sous-bois.",
     "Entrecôte, magret, rôti de veau, cèpes, agneau de lait."),
    ("rouge", "Graves|Pessac-Léognan", "Rouge équilibré de cabernet et de merlot, aux notes de fruits noirs et souvent de fumé.",
     "Bœuf grillé, agneau, canard, champignons, fromages à pâte pressée."),
    ("blanc", "Graves|Pessac-Léognan|Entre-deux-Mers", "Blanc sec de sauvignon et de sémillon, vif, sur les agrumes et les fleurs blanches.",
     "Huîtres, poisson grillé, crustacés, fromage de chèvre."),
    # Bourgogne
    ("blanc", "Chablis|Petit Chablis", "Chardonnay droit et frais, aux notes de citron et de pierre à fusil.",
     "Huîtres, fruits de mer, poisson au beurre blanc, escargots, comté."),
    ("blanc", "Bourgogne Aligoté|Saint-Bris", "Blanc vif et léger, sur le citron et la pomme verte.",
     "Huîtres, jambon persillé, gougères, escargots."),
    # Rhône
    ("rouge", "Cornas|Côte-Rôtie|Hermitage", "Grande syrah du nord du Rhône. Fruits noirs, olive, poivre et violette, avec une structure faite pour la garde.",
     "Gibier, agneau, daube, bœuf en croûte, fromages affinés."),
    ("rouge", "Crozes-Hermitage|Saint-Joseph", "Syrah du nord du Rhône. Fruits noirs, violette et poivre, avec des tanins assez fins.",
     "Agneau rôti, grillades, canard, caillettes, picodon."),
    ("blanc", "Crozes-Hermitage|Saint-Joseph|Hermitage|Saint-Péray", "Blanc de marsanne et de roussanne, ample et peu acide, sur les fruits jaunes, l’amande et le miel.",
     "Volaille à la crème, poisson en sauce, ris de veau, saint-marcellin."),
    ("blanc", "Condrieu", "Blanc de viognier, opulent et parfumé, sur l’abricot, la pêche et la violette.",
     "Homard, volaille aux morilles, foie gras, cuisine épicée, rigotte de Condrieu."),
    ("rouge", "Châteauneuf-du-Pape|Gigondas|Vacqueyras|Beaumes-de-Venise|Rasteau|Cairanne|Vinsobres|Lirac",
     "Rouge chaleureux du sud du Rhône, à base de grenache souvent complété de syrah et de mourvèdre. Fruits mûrs, garrigue et épices.",
     "Agneau aux herbes, daube, gibier, ratatouille, fromages de caractère."),
    ("blanc", "Muscat de Beaumes-de-Venise|Muscat de Rivesaltes|Muscat de Frontignan|Muscat de Saint-Jean-de-Minervois|Muscat du Cap Corse",
     "Vin doux naturel de muscat, très parfumé, sur le raisin frais, l’abricot et la fleur d’oranger.",
     "Melon, foie gras, roquefort, tarte au citron, salade de fruits."),
    ("petillant", "Clairette de Die|Asti", "Bulle légère et douce à base de muscat, peu alcoolisée, au goût de raisin frais.",
     "Apéritif, tarte aux fruits, salade de fruits, brioche, galette des rois."),
    # Provence, Languedoc, Roussillon
    ("rouge", "Bandol", "Rouge puissant où domine le mourvèdre. Fruits noirs, cuir et garrigue, avec une grande capacité de garde.",
     "Gigot d’agneau, daube provençale, côte de bœuf, gibier."),
    ("rouge", "Banyuls|Maury|Rivesaltes", "Vin doux naturel de grenache, sur les fruits confits, le cacao et les épices.",
     "Dessert au chocolat, forêt-noire, fromage bleu, canard aux cerises."),
    ("blanc", "Picpoul de Pinet", "Blanc vif des bords de l’étang de Thau, citronné, avec une pointe saline.",
     "Huîtres, moules, tielle sétoise, poisson grillé."),
    # Loire
    ("blanc", "Muscadet|Muscadet Sèvre et Maine|Muscadet Sèvre et Maine sur lie",
     "Blanc sec de melon de Bourgogne, léger et vif, sur le citron et une touche iodée. L’élevage sur lie lui donne un peu de rondeur.",
     "Huîtres, moules, crevettes, poisson au beurre blanc, sardines grillées."),
    ("blanc", "Sancerre|Pouilly-Fumé|Menetou-Salon|Quincy|Reuilly|Touraine|Cheverny",
     "Blanc sec où domine le sauvignon, frais et net, sur les agrumes et le buis.",
     "Crottin de Chavignol, asperges, poisson, fruits de mer."),
    ("blanc", "Coteaux du Layon|Bonnezeaux|Quarts de Chaume",
     "Chenin liquoreux, sur le coing, l’abricot et le miel, gardé frais par une belle acidité.",
     "Foie gras, fromage bleu, tarte Tatin, crème brûlée, volaille à la crème."),
    ("blanc", "Vouvray|Montlouis-sur-Loire|Savennières|Jasnières|Anjou|Saumur", "Blanc de chenin, sur le coing, la pomme et le miel, avec une acidité qui le porte.",
     "Poisson de rivière, volaille, rillettes, sainte-maure."),
    ("rouge", "Chinon|Bourgueil|Saint-Nicolas-de-Bourgueil|Saumur-Champigny|Saumur|Anjou|Touraine",
     "Rouge où domine le plus souvent le cabernet franc, frais et souple, sur la framboise, la violette et le poivron.",
     "Rillons, volaille rôtie, porc aux pruneaux, fromage de chèvre."),
    # Jura, Sud-Ouest, Corse
    ("blanc", "Vin jaune|Château-Chalon", "Savagnin vieilli plus de six ans sous voile. Noix, curry et pomme sèche, avec une longueur exceptionnelle.",
     "Coq au vin jaune et aux morilles, comté vieux, curry doux, noix."),
    ("rouge", "Cahors|Madiran", "Rouge charpenté et foncé, sur les fruits noirs et la réglisse, qui gagne à attendre.",
     "Cassoulet, confit de canard, magret, daube, gibier."),
    ("blanc", "Jurançon|Pacherenc du Vic-Bilh", "Blanc du Béarn vif et parfumé, sur l’ananas et les agrumes. Il existe en sec et en doux.",
     "Foie gras et fromage de brebis pour le doux, poisson et volaille pour le sec."),
    ("rouge", "Patrimonio", "Rouge corse où domine le niellucciu. Fruits noirs, maquis et épices, avec des tanins présents.",
     "Agneau de lait, sanglier, figatellu, tomme de brebis."),
    ("rouge", "Ajaccio", "Rouge corse où domine le sciaccarellu, clair et fin, poivré, sur les petits fruits rouges.",
     "Veau aux olives, charcuterie corse, volaille, fromage de brebis."),
    # Italie
    ("rouge", "Barolo|Barbaresco", "Grand nebbiolo du Piémont, clair mais très tannique, sur la rose, la cerise et le goudron.",
     "Bœuf braisé, truffe, risotto, gibier, parmesan."),
    ("rouge", "Langhe|Barbera d'Alba", "Rouge du Piémont, vif et fruité, sur la cerise et les épices.",
     "Pâtes à la viande, pizza, vitello tonnato, charcuterie italienne."),
]

# (types, région, description, plats)
REGIONS = [
    ("blanc", "Alsace", "Blanc d’Alsace, net et parfumé, avec une belle fraîcheur.", "Choucroute, tarte flambée, poisson, volaille à la crème, munster."),
    ("rouge", "Beaujolais", "Gamay souple et gourmand, sur les fruits rouges frais. À servir un peu frais.", "Charcuterie, volaille rôtie, quiche, grillades, fromages doux."),
    ("rouge", "Bordeaux", "Rouge de merlot et de cabernet, aux arômes de fruits rouges et noirs, avec des tanins qui s’assouplissent en vieillissant.",
     "Entrecôte, rôti de bœuf, agneau, canard, fromages à pâte pressée."),
    ("blanc", "Bordeaux", "Blanc sec de sauvignon et de sémillon, frais, sur les agrumes et les fleurs blanches.", "Fruits de mer, poisson grillé, salade composée, fromage de chèvre."),
    ("rouge", "Bourgogne", "Pinot noir fin et délicat, sur la cerise et la framboise, puis le sous-bois en vieillissant.", "Bœuf bourguignon, volaille rôtie, œufs en meurette, canard, époisses."),
    ("blanc", "Bourgogne", "Chardonnay ample et équilibré, sur les fruits blancs, le beurre et la noisette.", "Volaille à la crème, poisson en sauce, coquilles Saint-Jacques, comté."),
    ("rouge", "Corse", "Rouge corse, souvent de niellucciu et de sciaccarellu. Fruits rouges, poivre et parfums de maquis.", "Agneau grillé, veau aux olives, charcuterie corse, fromage de brebis."),
    ("blanc", "Corse", "Blanc corse, le plus souvent de vermentinu. Frais et fleuri, sur les agrumes et l’amande, avec une finale un peu saline.", "Poisson grillé, crustacés, beignets de brocciu, fromage de chèvre frais."),
    ("rose", "Corse", "Rosé corse sec et frais, sur les petits fruits rouges et une touche poivrée.", "Grillades, tomates farcies, poisson au four, charcuterie, pizza."),
    ("blanc", "Jura", "Blanc du Jura, de chardonnay ou de savagnin, parfois avec des notes de noix.", "Comté, volaille à la crème, morilles, truite."),
    ("rouge", "Languedoc", "Rouge généreux du Languedoc, souvent de syrah et de grenache. Fruits noirs, garrigue et épices.", "Agneau grillé, daube, grillades aux herbes, cassoulet, fromages affinés."),
    ("rouge", "Roussillon", "Rouge ensoleillé et généreux, sur les fruits mûrs et les épices.", "Grillades, agneau, plats catalans, fromages de brebis."),
    ("rouge", "Loire", "Rouge frais et léger, sur les petits fruits rouges.", "Charcuterie, volaille, grillades, fromage de chèvre."),
    ("blanc", "Loire", "Blanc de Loire frais et net, sur les agrumes et les fleurs blanches.", "Poisson, fruits de mer, fromage de chèvre, volaille."),
    ("rouge", "Provence", "Rouge de Provence, souvent de grenache, syrah et mourvèdre. Fruits mûrs, garrigue et épices douces.", "Agneau aux herbes, daube, ratatouille, grillades."),
    ("blanc", "Provence", "Blanc de Provence sec et souple, sur les agrumes, la poire et le fenouil.", "Poisson grillé, bouillabaisse, légumes farcis, fromage de chèvre."),
    ("rouge", "Rhône", "Rouge du Rhône à base de grenache et de syrah. Fruits mûrs, poivre et épices.", "Grillades, agneau, daube, couscous, fromages à pâte pressée."),
    ("blanc", "Rhône", "Blanc du Rhône ample et rond, sur la pêche, les fleurs et l’amande.", "Volaille, poisson en sauce, risotto, fromage de chèvre."),
    ("blanc", "Savoie", "Blanc de Savoie léger et vif, sur la pomme et les fleurs blanches.", "Fondue, raclette, truite, charcuterie."),
    ("rouge", "Sud-Ouest", "Rouge franc du Sud-Ouest, sur les fruits noirs et les épices.", "Confit de canard, cassoulet, magret, grillades."),
    ("rouge", "Italie", "Rouge italien fait pour la table, avec du fruit et une bonne fraîcheur.", "Pâtes à la viande, pizza, osso buco, parmesan."),
]

DOUX = ("Vin doux, sur les fruits mûrs, le miel et les fleurs. À servir bien frais.",
        "Foie gras, fromage bleu, tarte aux fruits, dessert peu sucré.")
BULLES_DOUCES = ("Bulles douces et fruitées, à servir bien fraîches.",
                 "Apéritif, tarte aux fruits, salade de fruits, galette des rois, fromage bleu.")
BULLES_ROSEES = ("Bulles rosées, sur les petits fruits rouges, fraîches et gourmandes.",
                 "Apéritif, saumon, volaille, charcuterie fine, dessert aux fruits rouges.")
BLANC_DE_BLANCS = ("Champagne issu seulement de raisins blancs, le plus souvent du chardonnay. Il est fin et vif, sur les agrumes et les fleurs blanches.",
                   "Apéritif, huîtres, coquilles Saint-Jacques, poisson fin, chaource.")
BLANC_DE_NOIRS = ("Champagne issu seulement de raisins noirs. Il a du corps, sur les fruits rouges et la brioche.",
                  "Volaille, foie gras, veau, champignons, fromages à croûte fleurie.")
TYPES = {
    "rouge": ("Rouge à servir autour de 16 °C. Précise l’appellation pour avoir une description plus fine.", "Viande grillée ou rôtie, plats mijotés, fromages."),
    "blanc": ("Blanc à servir frais, autour de 10 °C. Précise l’appellation pour avoir une description plus fine.", "Poisson, fruits de mer, volaille, fromage de chèvre."),
    "rose": ("Rosé frais et fruité, à boire plutôt jeune.", "Grillades, salades, cuisine méditerranéenne, charcuterie, pizza."),
    "champagne": ("Champagne frais, sur les fruits blancs, les agrumes et la brioche.", "Apéritif, fruits de mer, poisson fin, volaille, chaource."),
    "petillant": ("Bulles fraîches et fruitées, à servir bien froides.", "Apéritif, gougères, poisson, dessert aux fruits."),
}


def net(t: str) -> str:
    t = unicodedata.normalize("NFD", t.lower().replace("’", "'"))
    return "".join(c for c in t if not unicodedata.combining(c))


def _contient(texte: str, mots: str) -> int:
    """Longueur de la plus longue des expressions « a|b|c » présente en mots entiers, sinon 0."""
    return max((len(m) for m in net(mots).split("|") if re.search(rf"(?<![\w-]){re.escape(m)}(?![\w-])", texte)), default=0)


def _choix(vin: dict) -> tuple[str, str] | None:
    typ, style = vin["type"], net(vin.get("style", ""))
    if typ == "hors-vin":
        return None
    nom, app = net(vin["nom"]), net(vin.get("appellation", ""))
    doux = _contient(style, "doux|douce|moelleux|liquoreux|demi-sec")
    trouve = max((r for r in APPELLATIONS if r[0] == typ), key=lambda r: _contient(app, r[1]), default=None)
    if trouve and _contient(app, trouve[1]):
        sec = "sec" in trouve[2] and "doux" not in trouve[2]
        if not (doux and sec):
            return trouve[2:]
    if typ in BULLES:
        if doux:
            return BULLES_DOUCES
        if _contient(f"{style} {nom}", "rosé|rosée"):
            return BULLES_ROSEES
        if typ == "champagne":
            for mots, texte in (("blanc de blancs", BLANC_DE_BLANCS), ("blanc de noirs", BLANC_DE_NOIRS)):
                if _contient(f"{style} {nom}", mots):
                    return texte
        return TYPES[typ]
    if doux and typ == "blanc":
        return DOUX
    for t, mots, *texte in CEPAGES:
        if t == typ and _contient(f"{nom} {app}", mots):
            return tuple(texte)
    region = vin["lieu"]["region"]
    return next((tuple(texte) for t, r, *texte in REGIONS if t == typ and r == region), TYPES[typ])


def conseil(vin: dict) -> dict[str, str]:
    description, accords = _choix(vin) or ("", "")
    return {"description": description, "accords": accords}
