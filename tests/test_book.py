"""Енциклопедія з маленької вигаданої гри: файл спавну збирається тут же, байт у байт як у X-Ray 1.0."""
import struct
import unittest

import book
from pda_ui import PdaUi
from texts import plain, unfold

NONE = 0xFFFFFFFF


def chunk(number, data):
    return struct.pack("<II", number, len(data)) + data


def z(text):
    return text.encode("cp1251") + b"\0"


def packet(section, name, graph, story=NONE, position=(1, 2, 3), profile=None, rest=b""):
    """profile задають людям: у них гроші й профіль стоять перед рештою даних."""
    client = b"\1\2\3"
    out = struct.pack("<HH", 1, 0) + z(section) + z(name) + b"\0\xfe" + struct.pack("<3f3f", *position, 0, 0, 0)
    out += struct.pack("<7H", *[0xFFFF] * 3, 0x21, 0x76, 0, 0) + struct.pack("<H", len(client)) + client + struct.pack("<HH", 5, 99)
    if profile:
        out += struct.pack("<I", 100) + z("") + struct.pack("<I", 1) + z(profile) + struct.pack("<3I", NONE, 1, 1) + z("")
    return out + struct.pack("<HfIII", graph, 0, 1, 7, NONE) + z("[logic]") + struct.pack("<II", story, NONE) + rest


def spawn(*packets):
    vertices = b"".join(chunk(i, chunk(0, b"") + chunk(1, chunk(0, p))) for i, p in enumerate(packets))
    return chunk(0, b"") + chunk(1, chunk(0, b"") + chunk(1, vertices))


DOOR = b"\2" + b"\0" + bytes(16) + b"\1" + bytes(48) + b"\0" + struct.pack("<HI3f3f", 1, 0, 4, 5, 6, 0, 0, 0) + z("beta") + z("point")
FILES = {
    "spawns/all.spawn": spawn(
        packet("level_changer", "door", 0, rest=DOOR), packet("human", "boss", 1, 7, (10, 0, 20), "boss_profile"),
        packet("box", "stash", 0, 8), packet("smart", "camp", 0), packet("box", "hidden", 2, 9)),
    "config/game_story_ids.ltx": '[story_ids]\n7 = "Boss"\n8 = "Stash"\n9 = "Cellar"\n',
    "config/misc/treasure_manager.ltx":
        "[list]\nstash_1\n;stash_2\n[stash_1]\ntarget = 8\nname = n_stash\nitems = bread, 2, gun\n[stash_2]\ntarget = 8\nname = n_old\n",
    "config/misc/task_manager.ltx":
        "[list]\ncamp_task\nkill_task\nraw_task\nstory\n[camp_task]\ntype = eliminate_lager\ntarget = camp\nparent = boss\n"
        "text = t_story\nreward_money = 500\nreward_relation = wolves, 15\ntime = 7200\n"
        "[kill_task]\ntype = kill_stalker\ntarget = nobody\n[raw_task]\ntype = find_item\ntarget = gun\n"
        "[off_task]\ntype = find_item\ntarget = gun\n[story]\ntype = storyline\nreward_rank = 3\n",
    "scripts/task_manager.script": 'local story_by_parent = {\n boss = 007, -- так\n}\nlocal r = { eliminate_lager = "return_now" }',
    "scripts/xr_statistic.script": "local killCountProps = {\n wolf_weak = 2, unknown_weak = 3,\n}",
    "config/gameplay/tasks.xml": """<t><game_task id="story"><title>t_story</title>
        <objective><text>t_story</text></objective>
        <objective><text>t_go</text><map_location_type hint="t_go">blue_location</map_location_type><object_story_id>boss</object_story_id></objective>
        <objective><text>t_go</text><map_location_type>green_location</map_location_type><object_story_id>Cellar</object_story_id></objective>
        <objective><text>t_go</text><map_location_type>green_location</map_location_type><object_story_id>Later</object_story_id></objective>
        </game_task><game_task id="test"><title>test_title</title><objective><text>x</text></objective></game_task></t>""",
    "config/gameplay/info.xml": "<i><info_portion id='a'><article>given</article></info_portion></i>",
    "config/gameplay/npc_profile.xml": """<x><character id="boss_profile"><class>boss_class</class></character>
        <character id="crowd"><class>crowd_class</class></character></x>""",
}
TEXTS = {"n_stash": "Схованка", "n_old": "Стара", "n_bread": "Хліб", "n_gun": "Рушниця", "camp_task": "Зачистити табір", "kill_task": "Убити когось",
         "off_task": "Вимкнене", "t_story": "Сюжет", "t_go": "Прийти", "return_now": "Повернутися", "n_boss": "Бос", "n_crowd": "Натовп",
         "wolves": "Вовки", "wolf_weak": "вовк", "folder": "Тека"}


class Files:
    index = FILES

    @staticmethod
    def exists(name):
        return name in FILES

    @staticmethod
    def read(name):
        data = FILES[name]
        return data if isinstance(data, bytes) else data.encode("cp1251")


def person(name, kind, rank):
    return {"name": name, "class": kind, "community": "wolves", "rank": str(rank), "reputation": "0", "icon": None, "bio": ""}


def game():
    ui = PdaUi.__new__(PdaUi)
    ui.files, ui.texts, ui.icons, ui.region = Files, TEXTS, {}, lambda name: None
    ui.classes = {"human": "AI_STL_S"}
    ui.item_names = {"bread": "Хліб", "gun": "Рушниця"}
    ui.maps = {"global_map": {}, "alpha": {"global": [0, 0, 9, 9], "name": "Альфа"}, "beta": {"global": [9, 0, 18, 9], "name": "Бета"},
               "cellar": {"name": "Льох"}}
    ui.graph_levels = ["alpha", "beta", "cellar"]
    ui.characters = {"boss": person("n_boss", "boss_class", 900), "a": person("n_crowd", "crowd_class", 10), "b": person("n_crowd", "crowd_class", 700),
                     "unused": person("n_boss", "nobody", 5), "random": person("GENERATE_NAME", "crowd_class", 5)}
    limits = [("low", 300.0), ("high", float("inf"))]
    ui.relations = {"rank": limits, "reputation": limits, "goodwill": limits, "order": ["actor", "wolves", "secret"],
                    "communities": {"wolves": [-5000, 5000, 0]}}
    ui.article_groups = {"given": "raw", "stub": "folder", "lost": "raw", "good": "folder/x", "note": "folder"}
    ui.article_types = {"given": "journal", "stub": "encyclopedia", "lost": "encyclopedia", "good": "encyclopedia", "note": "info"}
    ui.articles = {n: {"name": n, "group": [], "text": "enc_stub" if n == "stub" else "Текст", "image": None} for n in ui.article_types}
    return ui


class BookTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = unfold(book.Book(game()).data)
        cls.spots = {(s["kind"], s["level"]): s for s in cls.data["locations"]}

    def test_map(self):
        self.assertEqual(self.spots["changer", "alpha"]["hint"], "Перехід: Бета")
        self.assertEqual(self.spots["treasure", "alpha"]["hint"], "Схованка\nХліб ×2, Рушниця")
        boss = self.spots["person", "beta"]
        self.assertEqual((boss["hint"], boss["position"]), ("Бос\nПрийти", [10.0, 20.0]))
        self.assertEqual(len(self.data["locations"]), 4)

    def test_tasks(self):
        tasks = {t["id"]: t for t in self.data["tasks"]}
        self.assertEqual({n: t["group"] for n, t in tasks.items()}, {"story": 0, "camp_task": 1, "kill_task": 1})
        boss, camp = (self.spots[k] for k in (("person", "beta"), ("goal", "alpha")))
        steps = tasks["story"]["steps"]
        self.assertEqual(steps[1]["spot"], ["blue_location", boss["object"]])
        self.assertEqual([s.get("note") for s in steps], [None, None, "Льох: цього рівня немає на карті PDA", plain(book.UNKNOWN_PLACE)])
        self.assertEqual([s["spot"] for s in tasks["camp_task"]["steps"][1:]],
                         [["eliminate_lager_location", camp["object"]], ["blue_location", boss["object"]]])
        self.assertEqual(tasks["kill_task"]["steps"][1]["note"], plain(book.RANDOM_PLACE))
        self.assertEqual(tasks["camp_task"]["articles"][-1]["text"],
                         "Дає: Бос\nГроші: 500\nСтавлення, Вовки: +15\nЧас на виконання: 2 год")
        self.assertEqual(tasks["story"]["articles"][-1]["text"], "Ранг: +3")

    def test_people(self):
        people = {p["name"]: p for p in self.data["contacts"]}
        self.assertEqual(set(people), {"Бос", "Натовп"})
        self.assertEqual((people["Натовп"]["rank_low"], people["Натовп"]["rank_value"], people["Натовп"]["rank"]), (10, 700, "low – high"))
        self.assertEqual(people["Бос"]["spot"], ["blue_location", self.spots["person", "beta"]["object"]])
        self.assertEqual([p["name"] for p in self.data["ranking"]], ["Бос", "Натовп"])

    def test_data_and_articles(self):
        self.assertEqual([(r["name"], r["points"]) for r in self.data["groups"][0]["rows"]], [("До гравця", -5000), ("Вовки", 5000)])
        self.assertEqual(self.data["points"], [{"name": "вовк", "points": 2}])
        self.assertEqual([a["id"] for a in self.data["articles"]], ["given", "good"])

    def test_a_mod_without_files(self):
        saved = dict(FILES)
        try:
            FILES.clear()
            data = book.Book(game()).data
        finally:
            FILES.update(saved)
        self.assertEqual((data["tasks"], data["locations"], data["points"], data["contacts"]), ([], [], [], []))
        self.assertEqual([a["id"] for a in data["articles"]], ["good"])
