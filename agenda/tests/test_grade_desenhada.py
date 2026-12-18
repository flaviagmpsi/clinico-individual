"""Meus horários em dias × horas, e os formulários recolhidos (rodada de UX de 2026-12-14).

- `GradeDesenhada` — o mapa posto na grade: tipo e texto de cada bloco, colunas e linhas.
- `TelaDosHorarios` — o clique na grade abre o formulário certo já preenchido; sem clique, os dois ficam fechados.
Nomes fictícios.
"""

import pathlib
from datetime import time

from django.test import TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from agenda import grade
from agenda.models import Compromisso, HorarioDisponivel
from agenda.tests.test_grade import QUINZENAL, SEGUNDA, TERCA, BaseGrade, bloco, criar_psicologo
from core import contexto

SABADO = 5


class GradeDesenhada(BaseGrade):
    def test_paciente_livre_e_fora_da_clinica_com_a_palavra(self):
        with contexto.como(self.ana.pk):
            bloco(TERCA, 14, 18)
            self.frequencia(self.caso_maria, TERCA, 14)
            self.frequencia(self.caso_joao, TERCA, 15, frequencia=QUINZENAL)
            Compromisso.objects.create(titulo="Supervisão fictícia", trabalho=True, dia_semana=TERCA,
                                       hora=time(17), duracao=60, inicio=timezone.localdate())
            desenhada = grade.grade_da_semana(grade.mapa_da_semana())
        blocos = [(b.tipo, b.texto, b.inicio, b.fim) for b in desenhada.blocos]
        self.assertEqual(blocos, [
            ("paciente", "Maria Grade", time(14), time(15)),
            ("paciente", "João Grade · quinzenal", time(15), time(16)),
            ("livre", "livre", time(16), time(17)),
            ("fora", "Supervisão fictícia · trabalho fora", time(17), time(18)),
        ])

    def test_colunas_de_segunda_a_sexta_e_linhas_de_dez_minutos(self):
        with contexto.como(self.ana.pk):
            bloco(TERCA, 14, 16)
            desenhada = grade.grade_da_semana(grade.mapa_da_semana())
        self.assertEqual([numero for numero, _ in desenhada.dias], [0, 1, 2, 3, 4])
        self.assertEqual(desenhada.linhas, 12)             # 14h às 16h, de 10 em 10 minutos
        self.assertEqual(desenhada.horas, [(time(14), 2), (time(15), 8)])
        livre = desenhada.blocos[0]
        self.assertEqual((livre.coluna, livre.linha_inicio, livre.linha_fim, livre.duracao), (3, 2, 14, 120))
        # uma hora vazia por dia e por hora cheia, para declarar com um clique
        self.assertEqual(len(desenhada.vazios), 5 * 2)

    def test_sabado_so_entra_quando_tem_grade(self):
        with contexto.como(self.ana.pk):
            bloco(SABADO, 9, 12)
            desenhada = grade.grade_da_semana(grade.mapa_da_semana())
        self.assertEqual([numero for numero, _ in desenhada.dias], [0, 1, 2, 3, 4, SABADO])

    def test_sem_grade_nao_ha_o_que_desenhar(self):
        with contexto.como(self.ana.pk):
            self.assertIsNone(grade.grade_da_semana(grade.mapa_da_semana()))


class TelaDosHorarios(TransactionTestCase):
    def setUp(self):
        self.ana = criar_psicologo("ana.telagrade@exemplo.com", "33333333333", "939393")
        with contexto.como(self.ana.pk):
            bloco(SEGUNDA, 8, 12)
        self.assertTrue(self.client.login(username=self.ana.email, password="senha-de-teste-123"))
        self.url = reverse("agenda:horarios")

    def test_sem_clique_os_dois_formularios_ficam_recolhidos(self):
        resposta = self.client.get(self.url)
        self.assertContains(resposta, 'class="card mb-3 formulario-horarios" id="horario-livre" hidden>')
        self.assertContains(resposta, 'class="card mb-3 formulario-horarios" id="fora-da-clinica" hidden>')
        # ADR-169: a lista é o padrão; o mapa aparece pedido
        self.assertContains(resposta, 'class="semana-lista')
        self.assertNotContains(resposta, 'class="grade-semana"')
        self.assertContains(self.client.get(self.url, {"visao": "mapa"}), 'class="grade-semana"')

    def test_clicar_no_livre_abre_fora_da_clinica_preenchido(self):
        resposta = self.client.get(self.url, {"visao": "mapa", "abrir": "fora", "dia": SEGUNDA, "hora": "09:00",
                                              "duracao": "60"})
        self.assertContains(resposta, 'id="fora-da-clinica">')
        form = resposta.context["compromisso"]
        self.assertEqual((form.initial["dia_semana"], form.initial["hora"], form.initial["duracao"]),
                         (SEGUNDA, time(9), 60))
        # do mapa, a categoria fica para ela responder (ADR-161)
        self.assertIsNone(form.initial["trabalho"])
        self.assertContains(resposta, "?visao=mapa&amp;abrir=fora&amp;dia=0&amp;hora=08:00&amp;duracao=240#fora-da-clinica")

    def test_clicar_na_hora_vazia_abre_horario_livre_preenchido(self):
        resposta = self.client.get(self.url, {"abrir": "livre", "dia": TERCA, "inicio": "14:00", "fim": "15:00"})
        self.assertContains(resposta, 'id="horario-livre">')
        self.assertEqual({k: resposta.context["form"].initial[k] for k in ("dia_semana", "inicio", "fim")},
                         {"dia_semana": TERCA, "inicio": time(14), "fim": time(15)})

    def test_valor_estranho_no_endereco_e_ignorado(self):
        resposta = self.client.get(self.url, {"abrir": "livre", "dia": "9", "inicio": "xx", "fim": ""})
        self.assertEqual(resposta.status_code, 200)
        self.assertNotIn("dia_semana", resposta.context["form"].initial)

    def test_erro_ao_declarar_volta_com_o_formulario_aberto(self):
        resposta = self.client.post(self.url, {"dia_semana": SEGUNDA, "inicio": "", "fim": ""})
        self.assertContains(resposta, 'id="horario-livre">')
        with contexto.como(self.ana.pk):
            self.assertEqual(HorarioDisponivel.objects.count(), 1)


class LegendaDaAgenda(TransactionTestCase):
    def test_a_legenda_esconde_o_que_nao_esta_no_periodo(self):
        """CSS puro: cada item da legenda some quando nenhum cartão daquela situação está na tela."""
        ana = criar_psicologo("ana.legenda@exemplo.com", "44444444444", "949494")
        self.assertTrue(self.client.login(username=ana.email, password="senha-de-teste-123"))
        resposta = self.client.get(reverse("atendimentos:agenda"))
        # A regra mora no CSS da tela (Etapa 1 da rodada de 2026-12-14), carregado pela página.
        from django.contrib.staticfiles import finders

        self.assertContains(resposta, "/static/css/telas/agenda.")
        regra = ".agenda-tela:not(:has(.agenda-calendario .cartao.faltou)) .agenda-legenda .cartao.faltou"
        self.assertIn(regra, pathlib.Path(finders.find("css/telas/agenda.css")).read_text(encoding="utf-8"))

    def test_as_horas_da_semana_vem_depois_do_calendario(self):
        """Pedido da Flávia (2026-12-14): na Agenda, as sessões primeiro; o quadro de horas desce."""
        ana = criar_psicologo("ana.horasdepois@exemplo.com", "55555555555", "959595")
        self.assertTrue(self.client.login(username=ana.email, password="senha-de-teste-123"))
        html = self.client.get(reverse("atendimentos:agenda")).content.decode()
        self.assertLess(html.index('<div class="agenda-calendario">'), html.index("Nesta semana"))
