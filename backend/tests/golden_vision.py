"""
What a correct reading of each page looks like, for the three image-only sample documents (Pokemon Trainer CYOA,
Cosmic Warehouse supplement, Body Mod supplement). Prices, discounts and limits were read off the pages.
Descriptions are left out on purpose; these fixtures check structure, not text.

`ScriptedVision` replays these as the replies of a vision model, so the whole image pipeline (page images, prompt,
JSON handling, tier costs, name resolution, rule engine) can be tested without a live model or network.
"""
import json
import re

from app.llm.base import BaseLLM


def E(section, title, cost=None, sub="", **kw):
    d = {"section": section, "subsection": sub, "title": title, "cost": cost}
    d.update(kw)
    return d


def page(entries=(), budget=None, notes=()):
    return {"budget": budget, "notes": [{"section": s, "text": t} for s, t in notes], "entries": list(entries)}


COVER = page()


def pokemon_pages():
    region = [E("Region", r, 100, cost_note="free if rolled") for r in
              ("Kanto", "Johto", "Hoenn", "Sinnoh", "Unova", "Kalos", "Orre")] + [E("Region", "Free Pick", is_free=True)]
    identity = [E("Identity", "Choose Your Own Age", 100), E("Identity", "Swap Gender", 100),
                E("Identity", "Drop In", is_free=True), E("Identity", "Hermit", 50), E("Identity", "Small Town", 50),
                E("Identity", "City Life", 50), E("Identity", "Moneybags", 100)]
    starter = [E("Starter", "Actual Starter", is_free=True), E("Starter", "In Region, Common", 50),
               E("Starter", "In Region, Uncommon", 100), E("Starter", "In Region, Rare", 150),
               E("Starter", "Out of Region", 200), E("Starter", "Shiny", 50), E("Starter", "Egg Move", 50),
               E("Starter", "Advance Move", 100), E("Starter", "Mental Bond", 150)]
    S = "Skills & Abilities"
    skills = [
        E(S, "Physical Fitness", 100, free_for=["Small Town"]), E(S, "Survival Training", 100, free_for=["Hermit"]),
        E(S, "Freerunning", 100, free_for=["City Life"]), E(S, "Combat Training", 100, discount_for=["Drop In"]),
        E(S, "Mechanic", 300, discount_for=["Small Town"]), E(S, "Ranger", 300, discount_for=["Hermit"]),
        E(S, "Technician", 300, discount_for=["City Life"]), E(S, "Blend In", 300, discount_for=["Drop In"]),
        E(S, "Aura", 600, discount_for=["Small Town"]), E(S, "Pokeglot", 600, discount_for=["Hermit"]),
        E(S, "Psionics", 600, discount_for=["City Life"]), E(S, "Savant", 600, discount_for=["Drop In"]),
        E(S, "Champ in the Making", 300),
    ]
    G = "Gear"
    gear = [
        E(G, "3x Master Balls", 100), E(G, "HM Collection", 50, free_for=["Moneybags"]),
        E(G, "50K Pokedollars", 50, cost_note="400K free for Moneybags"), E(G, "Bicycle", 50, free_for=["Moneybags"]),
        E(G, "Motorcycle", 100), E(G, "Helicopter", 400, discount_for=["Moneybags"]), E(G, "Parachute", 50),
        E(G, "Wingsuit", 50), E(G, "Rappelling Rig", 50), E(G, "Rebreather", 50), E(G, "Laptop", 100, free_for=["Moneybags"]),
        E(G, "Thrust Pack", 100), E(G, "Medical Kit", 50, free_for=["Moneybags"]), E(G, "Welding Torch", 50),
        E(G, "Hypervisor", 200), E(G, "Echorecorder", 100), E(G, "Headsets", 100, discount_for=["Moneybags"]),
        E(G, "Capture Styler", 200), E(G, "Collapsible Baton", 50), E(G, "Flak Jacket", 100),
        E(G, "Tranquilizer Gun", 200), E(G, "Handgun", 200), E(G, "Sniper Rifle", 400), E(G, "Snag Machine", 600),
    ]
    F = "Flaws & Future"
    flaws = [E(F, n, c, is_drawback=True) for n, c in
             (("Swarmed", 100), ("Crippled", 100), ("Silenced", 100), ("Scared", 200), ("Cursed", 200),
              ("Marked", 200), ("Wanted", 300), ("Hunted", 300), ("Damned", 300))]
    return [          # 7 pages: the intro and the 1000 CP budget share page 1
        page(budget={"amount": 1000, "currency": "CP"}, notes=[("Introduction", "You get 1000 choice points. Spend them wisely.")]),
        page(region, notes=[("Region", "Roll 1d8 to determine your region, or pay 100CP to choose it yourself.")]),
        page(identity),
        page(starter),
        page(skills, notes=[(S, "Discounts are applied depending on identity. Discounts are 50% off.")]),
        page(gear),
        page(flaws, notes=[(F, "You can take up to two flaws.")]),
    ]


def warehouse_pages():
    def sect(name, items):
        return [E(name, t, c, **kw) for t, c, kw in items]
    util = sect("Utilities", [("Electricity", 10, {}), ("Plumbing", 10, {}), ("Heat / A.C.", 10, {}), ("Local Net", 30, {}),
                              ("ForceWall", 20, {}), ("GravityLink", 10, {})])
    struct = sect("Structures", [("Shelving", None, {"is_free": True}), ("Terminal", 10, {}), ("Robots", 20, {}),
                                 ("Housing", 20, {}), ("Workshop", 10, {}), ("Medbay", 20, {})])
    misc = sect("Miscellaneous", [("Portal", 30, {}), ("Link", 30, {"requirements": ["Portal"]}),
                                  ("Stasis Pod", 20, {"cost_note": "can be purchased multiple times"}),
                                  ("Free Space", 30, {"max_quantity": 1}), ("Food Supply", 10, {}), ("Loft", 10, {}),
                                  ("Hardsuit", 10, {}), ("Return", 20, {})])
    return [COVER, page(budget={"amount": 100, "currency": "CP"}), page(util + struct + misc)]


def bodymod_pages():
    B, T, S, P = "Build", "Body Type", "Stats", "Perks"
    build = [E(B, n, is_free=True) for n in ("Light", "Medium", "Heavy")]
    types = [E(T, "Bodybuilder", 100), E(T, "Athlete", 100), E(T, "Charmer", 100), E(T, "Bestial", 150)]
    stats = []
    for stat in ("Strength", "Endurance", "Speed", "Dexterity", "Appeal", "Shape", "Sense"):
        for lvl in range(1, 5):
            kw = {"requirements": [f"{stat} {lvl - 1}"]} if lvl > 1 else {}
            stats.append(E(S, f"{stat} {lvl}", 50, sub=stat, **kw))
    perks = [E(P, "Height", 100, max_quantity=2), E(P, "Flexibility", 100, max_quantity=2),
             E(P, "Endowed", 50, cost_note="can be bought many times"), E(P, "Color", 100, max_quantity=2),
             E(P, "Winged", 150, max_quantity=1), E(P, "Metavore", 100, max_quantity=1),
             E(P, "Evercleansed", 100, max_quantity=1), E(P, "Genderswap", 150, max_quantity=1)]
    return [COVER,
            page(build + types, budget={"amount": 600, "currency": "CP"}),
            page(stats + perks, notes=[(S, "Every point in a stat costs 50CP and requires that all previous points are purchased.")])]


GOLDEN = {"pokemon": pokemon_pages, "warehouse": warehouse_pages, "bodymod": bodymod_pages}


class ScriptedVision(BaseLLM):
    """Replays golden pages as a vision model's replies. `behaviours` lets a test make individual calls misbehave."""

    def __init__(self, pages, behaviours=None):
        self.pages = pages
        self.behaviours = list(behaviours or [])
        self.calls: list[dict] = []

    def embed(self, texts):
        raise NotImplementedError

    def chat(self, system_prompt, user_prompt, max_tokens=1024, temperature=0.7):
        raise NotImplementedError

    def supports_vision(self):
        return True

    def chat_with_images(self, system_prompt, user_prompt, images, max_tokens=4096, json_output=False):
        n = int(re.search(r"PAGE (\d+) of", user_prompt).group(1))
        self.calls.append({"page": n, "prompt": user_prompt, "system": system_prompt, "images": images, "json": json_output})
        if self.behaviours:
            b = self.behaviours.pop(0)
            if isinstance(b, Exception):
                raise b
            if b is not None:
                return b
        return json.dumps(self.pages[n - 1])
