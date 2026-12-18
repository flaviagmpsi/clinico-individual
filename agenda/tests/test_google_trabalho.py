"""O compromisso do Google que é trabalho (ADR-169): marcado em Seus horários, conta nas horas; guarda só o código.

Com o cliente fake, sem rede. Nomes fictícios.
"""

from datetime import timedelta

from django.db import connection
from django.urls import reverse

from agenda import google_leitura, grade
from agenda.models import TrabalhoNoGoogle
from agenda.semana_tipo import semana_em_lista
from atendimentos.tests.test_google_trazer import SEGREDO, _Base
from indicadores import horas


class TrabalhoNoGoogle_(_Base):
    def minutos_de_hoje(self):
        return horas.horas_entre(self.hoje, self.hoje).em_outros

    def test_marcar_conta_nas_horas_e_desmarcar_tira(self):
        self.no_google(SEGREDO, self.hoje, 22, 23, evento_id="evento-1")
        self.assertEqual(self.minutos_de_hoje(), 0)  # do Google é pessoal até ela dizer o contrário
        self.cliente("force_login", self.psi)
        self.cliente("post", reverse("agenda:categoria_do_google"), {"chave": "evento-1", "trabalho": "True"})
        self.assertEqual(self.minutos_de_hoje(), 60)
        self.cliente("post", reverse("agenda:categoria_do_google"), {"chave": "evento-1", "trabalho": "False"})
        self.assertEqual(self.minutos_de_hoje(), 0)
        self.assertFalse(TrabalhoNoGoogle.objects.exists())

    def test_so_o_codigo_fica_guardado_nunca_o_titulo(self):
        self.no_google(SEGREDO, self.dia, 15, 16, evento_id="evento-2")
        self.cliente("force_login", self.psi)
        self.cliente("post", reverse("agenda:categoria_do_google"), {"chave": "evento-2", "trabalho": "True"})
        self.cliente("get", reverse("agenda:horarios"))
        self.assertEqual(list(TrabalhoNoGoogle.objects.values_list("chave", flat=True)), ["evento-2"])
        with connection.cursor() as cursor:
            cursor.execute("""SELECT table_name, column_name FROM information_schema.columns
                              WHERE table_schema = 'public' AND data_type IN ('text', 'character varying', 'jsonb')""")
            achados = []
            for tabela, coluna in cursor.fetchall():
                cursor.execute(f'SELECT 1 FROM "{tabela}" WHERE "{coluna}"::text LIKE %s LIMIT 1', [f"%{SEGREDO}%"])
                if cursor.fetchone():
                    achados.append(f"{tabela}.{coluna}")
        self.assertEqual(achados, [])

    def test_o_que_se_repete_marcado_vira_trabalho_na_lista_e_no_mapa(self):
        for semana in range(3):
            dia = self.hoje + timedelta(days=1 + 7 * semana)
            self.no_google("Plantão fictício", dia, 7, 8, serie_id="serie-1", evento_id=f"serie-1_{semana}")
        google_leitura.marcar_trabalho("serie-1", True)
        leitura = google_leitura.ler_semanas_da_semana_tipo()
        trabalho = google_leitura.chaves_de_trabalho()
        fixos = google_leitura.fixos_de(leitura, trabalho)
        semana = semana_em_lista(grade.mapa_da_semana(do_google=fixos), fixos,
                                 google_leitura.unicos_de(leitura, fixos), trabalho)
        plantao = next(i for d in semana.dias for i in d.itens if i.titulo == "Plantão fictício")
        self.assertEqual((plantao.tipo, plantao.do_google, plantao.chave_google), ("trabalho", True, "serie-1"))
        self.assertTrue(plantao.detalhe.startswith("Trabalho fora"))
        self.assertEqual(semana.proximos, [])  # a série não aparece de novo em únicos

    def test_a_tela_mostra_a_troca_so_no_que_vem_do_google(self):
        self.no_google("Reunião fictícia", self.dia, 15, 16, evento_id="evento-3")
        self.cliente("force_login", self.psi)
        resposta = self.cliente("get", reverse("agenda:horarios"))
        self.assertContains(resposta, "Contar como trabalho", count=1)
        self.assertContains(resposta, 'name="chave" value="evento-3"')

    def test_sem_marca_as_horas_nem_chamam_o_google(self):
        chamadas = []
        original = self.fake.listar_compromissos
        self.fake.listar_compromissos = lambda *a, **k: chamadas.append(a) or original(*a, **k)
        horas.semana_e_mes()
        self.assertEqual(chamadas, [])

    def test_desligar_trazer_apaga_as_marcas(self):
        google_leitura.marcar_trabalho("evento-4", True)
        google_leitura.desligar_trazer(self.integracao, cliente=self.fake)
        self.assertFalse(TrabalhoNoGoogle.objects.exists())

    def test_codigo_vazio_ou_comprido_demais_nao_grava(self):
        self.cliente("force_login", self.psi)
        self.cliente("post", reverse("agenda:categoria_do_google"), {"chave": "", "trabalho": "True"})
        self.cliente("post", reverse("agenda:categoria_do_google"), {"chave": "x" * 1025, "trabalho": "True"})
        self.assertFalse(TrabalhoNoGoogle.objects.exists())

    def test_a_politica_de_privacidade_diz_o_que_fica(self):
        resposta = self.client.get(reverse("privacidade"))
        self.assertContains(resposta, "o código desse evento")
