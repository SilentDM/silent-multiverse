"""
Criaturas do SRD 5.2 e o Nível de Desafio de cada uma, para conferir os capangas que a IA cita.

This work includes material from the System Reference Document 5.2 ("SRD 5.2") by Wizards of the Coast LLC, available at
https://www.dndbeyond.com/srd. The SRD 5.2 is licensed under the Creative Commons Attribution 4.0 International License,
available at https://creativecommons.org/licenses/by/4.0/legalcode.

Só nomes (em inglês, como no SRD) e ND. Lista lida da Open5e (331 criaturas) e conferida com outra cópia do SRD.
"""
import difflib
import re
from functools import lru_cache

_NOMES_POR_ND = {
    "0": (
        "Awakened Shrub; Baboon; Badger; Bat; Cat; Commoner; Crab; Deer; Eagle; Frog; Giant Fire Beetle; "
        "Giant Fly; Goat; Hawk; Homunculus; Hyena; Jackal; Lemure; Lizard; Octopus; Owl; Piranha; Rat; Raven; "
        "Scorpion; Seahorse; Shrieker Fungus; Spider; Vulture; Weasel"),
    "1/8": (
        "Bandit; Blood Hawk; Camel; Cultist; Flying Snake; Giant Crab; Giant Rat; Giant Weasel; Goblin "
        "Minion; Guard; Kobold Warrior; Mastiff; Merfolk Skirmisher; Mule; Noble; Pony; Stirge; Venomous "
        "Snake; Warrior Infantry"),
    "1/4": (
        "Animated Flying Sword; Axe Beak; Blink Dog; Boar; Constrictor Snake; Draft Horse; Dretch; Elk; Giant "
        "Badger; Giant Bat; Giant Centipede; Giant Frog; Giant Lizard; Giant Owl; Giant Venomous Snake; Giant "
        "Wolf Spider; Goblin Warrior; Grimlock; Panther; Priest Acolyte; Pseudodragon; Pteranodon; Riding "
        "Horse; Skeleton; Sprite; Steam Mephit; Swarm of Bats; Swarm of Rats; Swarm of Ravens; Violet Fungus; "
        "Wolf; Zombie"),
    "1/2": (
        "Ape; Black Bear; Cockatrice; Crocodile; Darkmantle; Dust Mephit; Giant Goat; Giant Seahorse; Giant "
        "Wasp; Gnoll Warrior; Gray Ooze; Hobgoblin Warrior; Ice Mephit; Magma Mephit; Magmin; Reef Shark; "
        "Rust Monster; Sahuagin Warrior; Satyr; Scout; Shadow; Swarm of Insects; Tough; Troll Limb; Warhorse; "
        "Warhorse Skeleton; Worg"),
    "1": (
        "Animated Armor; Brass Dragon Wyrmling; Brown Bear; Bugbear Warrior; Copper Dragon Wyrmling; Death "
        "Dog; Dire Wolf; Dryad; Ghoul; Giant Eagle; Giant Hyena; Giant Octopus; Giant Spider; Giant Toad; "
        "Giant Vulture; Goblin Boss; Harpy; Hippogriff; Imp; Lion; Pirate; Quasit; Specter; Sphinx of Wonder; "
        "Spy; Swarm of Piranhas; Tiger"),
    "2": (
        "Allosaurus; Animated Rug of Smothering; Ankheg; Awakened Tree; Azer Sentinel; Bandit Captain; "
        "Berserker; Black Dragon Wyrmling; Bronze Dragon Wyrmling; Centaur Trooper; Cultist Fanatic; Druid; "
        "Ettercap; Gargoyle; Gelatinous Cube; Ghast; Giant Boar; Giant Constrictor Snake; Giant Elk; "
        "Gibbering Mouther; Green Dragon Wyrmling; Grick; Griffon; Hunter Shark; Merrow; Mimic; Minotaur "
        "Skeleton; Ochre Jelly; Ogre; Ogre Zombie; Pegasus; Plesiosaurus; Polar Bear; Priest; Rhinoceros; "
        "Saber-Toothed Tiger; Sea Hag; Silver Dragon Wyrmling; Swarm of Venomous Snakes; Wererat; White "
        "Dragon Wyrmling; Will-o'-Wisp"),
    "3": (
        "Ankylosaurus; Basilisk; Bearded Devil; Blue Dragon Wyrmling; Bugbear Stalker; Doppelganger; Giant "
        "Scorpion; Gold Dragon Wyrmling; Green Hag; Hell Hound; Hobgoblin Captain; Killer Whale; Knight; "
        "Manticore; Minotaur of Baphomet; Mummy; Nightmare; Owlbear; Phase Spider; Swarm of Crawling Claws; "
        "Vampire Familiar; Warrior Veteran; Werewolf; Wight; Winter Wolf"),
    "4": (
        "Archelon; Black Pudding; Chuul; Couatl; Elephant; Ettin; Ghost; Guard Captain; Hippopotamus; "
        "Incubus; Lamia; Red Dragon Wyrmling; Succubus; Tough Boss; Wereboar; Weretiger"),
    "5": (
        "Air Elemental; Barbed Devil; Bulette; Earth Elemental; Fire Elemental; Flesh Golem; Giant Crocodile; "
        "Giant Shark; Gladiator; Gorgon; Half-Dragon; Hill Giant; Night Hag; Otyugh; Roper; Salamander; "
        "Shambling Mound; Triceratops; Troll; Unicorn; Vampire Spawn; Water Elemental; Werebear; Wraith; Xorn"),
    "6": (
        "Chimera; Drider; Invisible Stalker; Mage; Mammoth; Medusa; Pirate Captain; Vrock; Wyvern; Young "
        "Brass Dragon; Young White Dragon"),
    "7": (
        "Giant Ape; Oni; Shield Guardian; Stone Giant; Young Black Dragon; Young Copper Dragon"),
    "8": (
        "Assassin; Chain Devil; Cloaker; Frost Giant; Hezrou; Hydra; Spirit Naga; Tyrannosaurus Rex; Young "
        "Bronze Dragon; Young Green Dragon"),
    "9": (
        "Bone Devil; Clay Golem; Cloud Giant; Fire Giant; Glabrezu; Treant; Young Blue Dragon; Young Silver "
        "Dragon"),
    "10": (
        "Aboleth; Deva; Guardian Naga; Stone Golem; Young Gold Dragon; Young Red Dragon"),
    "11": (
        "Behir; Djinni; Efreeti; Horned Devil; Remorhaz; Roc; Sphinx of Lore"),
    "12": (
        "Archmage; Erinyes"),
    "13": (
        "Adult Brass Dragon; Adult White Dragon; Nalfeshnee; Rakshasa; Storm Giant; Vampire"),
    "14": (
        "Adult Black Dragon; Adult Copper Dragon; Ice Devil"),
    "15": (
        "Adult Bronze Dragon; Adult Green Dragon; Mummy Lord; Purple Worm"),
    "16": (
        "Adult Blue Dragon; Adult Silver Dragon; Iron Golem; Marilith; Planetar"),
    "17": (
        "Adult Gold Dragon; Adult Red Dragon; Dragon Turtle; Sphinx of Valor"),
    "19": (
        "Balor"),
    "20": (
        "Ancient Brass Dragon; Ancient White Dragon; Pit Fiend"),
    "21": (
        "Ancient Black Dragon; Ancient Copper Dragon; Lich; Solar"),
    "22": (
        "Ancient Bronze Dragon; Ancient Green Dragon"),
    "23": (
        "Ancient Blue Dragon; Ancient Silver Dragon; Kraken"),
    "24": (
        "Ancient Gold Dragon; Ancient Red Dragon"),
    "30": (
        "Tarrasque"),
}

# Nomes do SRD de 2014 (que a IA ainda usa) -> nome da mesma criatura no SRD 5.2
_NOMES_ANTIGOS = {
    "Acolyte": "Priest Acolyte",
    "Veteran": "Warrior Veteran",
    "Thug": "Tough",
    "Cult Fanatic": "Cultist Fanatic",
    "Tribal Warrior": "Warrior Infantry",
    "Goblin": "Goblin Warrior",
    "Hobgoblin": "Hobgoblin Warrior",
    "Gnoll": "Gnoll Warrior",
    "Kobold": "Kobold Warrior",
    "Bugbear": "Bugbear Warrior",
    "Sahuagin": "Sahuagin Warrior",
    "Merfolk": "Merfolk Skirmisher",
    "Giant Poisonous Snake": "Giant Venomous Snake",
    "Poisonous Snake": "Venomous Snake",
    "Swarm of Poisonous Snakes": "Swarm of Venomous Snakes",
    "Centaur": "Centaur Trooper",
    "Minotaur": "Minotaur of Baphomet",
}


def _chave(nome: str) -> str:
    return re.sub(r"[^a-z]", "", str(nome or "").lower())


@lru_cache(maxsize=1)
def criaturas() -> dict:
    """{nome: ND} de todas as criaturas."""
    return {nome.strip(): nd for nd, nomes in _NOMES_POR_ND.items() for nome in nomes.split(";")}


@lru_cache(maxsize=1)
def _indice() -> dict:
    indice = {_chave(nome): nome for nome in criaturas()}
    indice.update({_chave(antigo): novo for antigo, novo in _NOMES_ANTIGOS.items()})
    return indice


def buscar(nome: str):
    """(nome no SRD 5.2, ND) da criatura, aceitando plural, nome de 2014 e erro pequeno de digitação; None se não existe."""
    indice = _indice()
    chave = _chave(re.sub(r"\(.*?\)|\bSRD\b.*", "", str(nome or ""), flags=re.IGNORECASE))
    if not chave:
        return None
    achado = next((c for c in (chave, chave[:-1] if chave.endswith("s") else "", re.sub("ves$", "f", chave)) if c in indice), None)
    if not achado:
        achado = next(iter(difflib.get_close_matches(chave, indice, n=1, cutoff=0.9)), None)
    return (indice[achado], criaturas()[indice[achado]]) if achado else None
