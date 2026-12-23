import unittest
from datetime import date

from relevo import Horario
from relevo.festivos import _solsticio_de_junio, chile, es_festivo, es_festivo_en, festivos, mexico, pascua, peru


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


def _mes_dia(fechas):
    return " ".join(d.strftime("%m-%d") for d in fechas)


class OtrosPaises(unittest.TestCase):
    def test_mexico(self):
        self.assertEqual(_mes_dia(mexico(2026)), "01-01 02-02 03-16 05-01 09-16 11-16 12-25")
        self.assertEqual(_mes_dia(mexico(2027)), "01-01 02-01 03-15 05-01 09-16 11-15 12-25")

    def test_mexico_cambia_de_gobierno_cada_seis_anos(self):
        self.assertEqual([a for a in range(2018, 2043) if date(a, 10, 1) in mexico(a)], [2024, 2030, 2036, 2042])

    def test_por_codigo_de_pais(self):
        self.assertTrue(es_festivo_en("mx")(date(2027, 2, 1)))
        self.assertFalse(es_festivo_en("MX")(date(2027, 7, 20)))
        self.assertTrue(es_festivo_en("CO")(date(2027, 7, 20)))

    def test_un_pais_que_no_esta_lo_dice(self):
        with self.assertRaisesRegex(ValueError, "no tengo los festivos de 'XX'.*CO.*MX"):
            es_festivo_en("XX")

    def test_en_una_politica(self):
        from datetime import datetime
        h = Horario("lun-vie 9:00-18:00", zona="America/Mexico_City", festivos=es_festivo_en("MX"))
        viernes = datetime(2027, 1, 29, 19, tzinfo=h._z).timestamp()
        self.assertEqual(datetime.fromtimestamp(h.siguiente(viernes), h._z).strftime("%m-%d %H"), "02-02 09")

    def test_peru(self):
        self.assertEqual(_mes_dia(peru(2026)), "01-01 04-02 04-03 05-01 06-07 06-29 07-23 07-28 07-29 08-06 08-30 10-08 11-01 12-08 12-09 12-25")
        self.assertEqual(_mes_dia(d for d in peru(2027) if d.month in (3, 4)), "03-25 03-26")

    def test_chile(self):  # las dos listas publicadas en feriados.cl
        self.assertEqual(_mes_dia(chile(2026)), "01-01 04-03 04-04 05-01 05-21 06-21 06-29 07-16 08-15 09-18 09-19 10-12 10-31 11-01 12-08 12-25")
        self.assertEqual(_mes_dia(chile(2027)), "01-01 03-26 03-27 05-01 05-21 06-21 06-28 07-16 08-15 09-17 09-18 09-19 10-11 10-31 11-01 12-08 12-25")

    def test_chile_los_que_dependen_del_dia_de_la_semana(self):
        for f in ("2023-01-02", "2018-09-17", "2019-09-20", "2021-09-17", "2023-10-27", "2028-10-27", "2024-06-29", "2028-06-26", "2029-07-02"):
            self.assertIn(date.fromisoformat(f), chile(int(f[:4])), f)
        for f in ("2024-01-02", "2025-09-17", "2023-10-31", "2028-06-29"):
            self.assertNotIn(date.fromisoformat(f), chile(int(f[:4])), f)

    def test_el_solsticio_cambia_de_dia(self):
        self.assertEqual([_solsticio_de_junio(a).day for a in range(2024, 2032)], [20, 20, 21, 21, 20, 20, 21, 21])
