import unittest
from datetime import date

from relevo import Horario
from relevo.festivos import es_festivo, festivos, pascua


class Festivos(unittest.TestCase):
    def test_2026_completo(self):
        esperados = ("01-01 01-12 03-23 04-02 04-03 05-01 05-18 06-08 06-15 06-29 07-13 07-20 08-07 08-17 10-12 11-02 11-16 12-08 12-25").split()
        self.assertEqual([d.strftime("%m-%d") for d in festivos(2026)], esperados)

    def test_el_de_chiquinquira_empieza_en_2026(self):
        self.assertEqual([len(festivos(a)) for a in (2024, 2026, 2027)], [18, 19, 19])
        self.assertTrue(es_festivo(date(2027, 7, 12)))  # el 9 cae viernes y corre al lunes
        self.assertFalse(es_festivo(date(2025, 7, 14)))

    def test_pascua_en_anos_conocidos(self):
        for d in (date(2000, 4, 23), date(2008, 3, 23), date(2011, 4, 24), date(2024, 3, 31), date(2025, 4, 20), date(2027, 3, 28), date(2038, 4, 25)):
            self.assertEqual(pascua(d.year), d)

    def test_los_trasladados_siempre_caen_lunes(self):
        for ano in range(1984, 2100):
            for d in festivos(ano):
                if (d.month, d.day) not in ((1, 1), (5, 1), (7, 20), (8, 7), (12, 8), (12, 25)) and d not in (pascua(ano),):
                    self.assertIn(d.weekday(), (0, 3, 4), d)

    def test_en_un_horario(self):
        h = Horario("lun-vie 8:00-18:00", festivos=es_festivo)
        from datetime import datetime
        viernes = datetime(2026, 1, 9, 19, tzinfo=h._z).timestamp()
        self.assertEqual(datetime.fromtimestamp(h.siguiente(viernes), h._z).strftime("%m-%d %H"), "01-13 08")  # el lunes 12 es Reyes
