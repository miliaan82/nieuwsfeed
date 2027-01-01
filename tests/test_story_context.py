import unittest
from xml.etree import ElementTree

from editorial_decision import editorial_selection
from newsfeed import render_feed
from story_context import source_briefs, topic_groups
from test_newsfeed import NOW, article


class BriefingTests(unittest.TestCase):
    def row(self, key, title, source="NOS", summary=""):
        return article(key, title, "https://example.com/" + key, summary, source)

    def test_van_weel_reaction_once_but_keep_measurements_and_local_incident(self):
        body = "De minister meldt een gemengd beeld na de jaarwisseling met het vuurwerkverbod."
        original = self.row("1", "Van Weel: bocht ingezet naar veiligere manier van Nieuwjaar vieren", summary=body)
        coverage = self.row("2", "Minister Van Weel over eerste jaarwisseling met vuurwerkverbod", "AD", body)
        air = self.row("3", "Fors minder luchtvervuiling bij jaarwisseling, waarschijnlijk dankzij vuurwerkverbod", "Trouw")
        incident = self.row("4", "Aangifte na geweld tegen politie in Zaandam tijdens jaarwisseling")
        visible, links = source_briefs([original, coverage, air, incident])
        self.assertEqual({a.article_id for a in visible}, {"1", "3", "4"})
        self.assertEqual(links["1"], [(coverage, "Ook over dezelfde reactie"), (air, "Luchtkwaliteit en metingen (alleen kop)")])
        self.assertEqual({a.article_id for a in topic_groups([original, coverage, air, incident], [])[0]}, {"1", "2", "3"})

    def test_cuba_keeps_attribution_and_links_without_merging_diplomacy(self):
        bnr = self.row("b", "Rusland en China leveren onderdelen drones aan Cuba", "BNR",
                       "BNR verwijst naar Amerikaanse inlichtingen die Reuters heeft ingezien.")
        cnn = self.row("c", "Volgens CIA konden Cubaanse drones VS niet bereiken, meldt CNN", "de Volkskrant")
        vn = self.row("v", "VN-Veiligheidsraad bespreekt aanval op Cuba", "Trouw", "De raad vergaderde over de aanval.")
        visible, links = source_briefs([bnr, cnn, vn])
        self.assertEqual([a.article_id for a in visible], ["b", "v"])
        self.assertEqual(visible[0].title, "Wat de Amerikaanse inlichtingen melden over Cubaanse drones")
        self.assertIn((cnn, "Inschatting van dreiging (alleen kop)"), links["b"])
        item = ElementTree.fromstring(render_feed(visible, NOW, "https://example.com", related_stories=links)).find("./channel/item")
        desc = item.findtext("description")
        self.assertIn("Reuters heeft ingezien", desc)
        self.assertIn("alleen kop", desc)
        self.assertIn("https://example.com/c", desc)
        self.assertIn("https://example.com/v", desc)

    def test_model_links_related_development_without_removing_it(self):
        a = self.row("a", "Een besluit")
        b = self.row("b", "Later parlementair debat")
        links = {}
        visible, _, _ = editorial_selection(
            [a,b], [[a,b]], {}, {("a","b"):("related", .96)}, model_context=links,
        )
        self.assertEqual({x.article_id for x in visible}, {"a", "b"})
        self.assertEqual(links["a"], [(b, "Verwante ontwikkeling")])
