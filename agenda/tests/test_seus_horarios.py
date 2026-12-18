"""Seus horários reorganizada (ADR-169): a semana-tipo em lista, o filtro, o "+ Adicionar" e os compromissos únicos.

- `SemanaEmLista` — cada tipo no dia certo e na ordem do horário; o livre aponta o horário declarado inteiro.
- `CompromissosUnicos` — o que não se repete, pela frente e anterior; nada que existia some da tela.
- `GoogleNaLista` — o que se repete no Google entra na semana-tipo como pessoal, e o resto em únicos, sem repetir.
- `TelaNova` — menu, categoria marcada pela escolha, filtro e visão na URL, editar e apagar o horário livre.
- `MesmasHoras` — a Agenda e Seus horários dizem o mesmo número; o pessoal nunca entra na conta.
Nomes fictícios.
"""

from datetime import datetime, time, timedelta

from django.test import TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from agenda import compromissos, google_leitura, grade
from agenda.google_api import CompromissoLido
from agenda.models import Compromisso, HorarioDisponivel
from agenda.semana_tipo import semana_em_lista
from agenda.tests.test_grade import QUINZENAL, SEGUNDA, SEMANAL, TERCA, BaseGrade, bloco, criar_psicologo, proxima
from atendimentos import servicos
from pacientes.models import Paciente
from pacientes.servicos import cadastrar_paciente
from core import contexto

QUARTA, QUINTA, SABADO = 2, 3, 5


def compromisso(titulo, dia, hora, *, trabalho=True, duracao=60, **outros):
    return Compromisso.objects.create(titulo=titulo, trabalho=trabalho, dia_semana=dia, hora=time(hora),
                                      duracao=duracao, inicio=outros.pop("inicio", timezone.localdate()), **outros)


def lista():
    return semana_em_lista(grade.mapa_da_semana(do_google=[]))


class SemanaEmLista(BaseGrade):
    def test_cada_tipo_no_dia_e_na_ordem_do_horario(self):
        with contexto.como(self.ana.pk):
            bloco(TERCA, 14, 18)
            self.frequencia(self.caso_maria, TERCA, 14)
            self.frequencia(self.caso_joao, TERCA, 15, frequencia=QUINZENAL)
            compromisso("Supervisão fictícia", TERCA, 17)
            compromisso("Pilates fictício", TERCA, 12, trabalho=False)
            terca = lista().dias[TERCA]
        self.assertEqual([(i.tipo, i.inicio, i.titulo) for i in terca.itens], [
            ("pessoal", time(12), "Pilates fictício"),
            ("paciente", time(14), "Maria Grade"),
            ("paciente", time(15), "João Grade"),
            ("livre", time(16), "livre"),
            ("trabalho", time(17), "Supervisão fictícia"),
        ])
        pessoal, _, joao, livre, supervisao = terca.itens
        self.assertEqual(joao.detalhe, "quinzenal")
        self.assertEqual(supervisao.detalhe, "Trabalho fora · toda semana · até 18:00")
        self.assertEqual(pessoal.detalhe, "Pessoal · até 13:00")
        self.assertTrue(joao.link.startswith("/pacientes/"))

    def test_o_livre_aponta_o_horario_declarado_inteiro(self):
        """Pacientes no meio cortam o horário livre em pedaços; cada pedaço edita e apaga o horário inteiro."""
        with contexto.como(self.ana.pk):
            declarado = bloco(SEGUNDA, 8, 12)
            self.frequencia(self.caso_maria, SEGUNDA, 10)
            livres = [i for i in lista().dias[SEGUNDA].itens if i.tipo == "livre"]
        self.assertEqual([(i.inicio, i.fim) for i in livres], [(time(8), time(10)), (time(11), time(12))])
        self.assertEqual({i.bloco.pk for i in livres}, {declarado.pk})
        self.assertEqual(livres[0].link, reverse("agenda:editar", args=[declarado.pk]))
        self.assertEqual([i.pedacos for i in livres], [2, 2])  # o ✕ avisa que os dois saem (2026-12-18)

    def test_segunda_a_sexta_sempre_e_fim_de_semana_so_com_algo(self):
        with contexto.como(self.ana.pk):
            self.assertEqual([d.numero for d in lista().dias], [0, 1, 2, 3, 4])
            compromisso("Plantão fictício", SABADO, 9)
            self.assertEqual([d.numero for d in lista().dias], [0, 1, 2, 3, 4, SABADO])

    def test_contagem_e_filtro(self):
        with contexto.como(self.ana.pk):
            bloco(TERCA, 14, 16)
            self.frequencia(self.caso_maria, TERCA, 14)
            compromisso("Supervisão fictícia", QUARTA, 9)
            compromisso("Médico fictício", QUINTA, 9, trabalho=False)
            semana = lista()
        self.assertEqual(semana.contagem, {"tudo": 4, "clinica": 1, "trabalho": 1, "pessoal": 1, "livres": 1})
        so_pessoal = semana.filtrada("pessoal")
        self.assertEqual([i.titulo for d in so_pessoal.dias for i in d.itens], ["Médico fictício"])
        # Com filtro, só os dias em que ele aparece (2026-12-18); em "Tudo", segunda a sexta continuam.
        self.assertEqual([d.numero for d in so_pessoal.dias], [QUINTA])
        self.assertEqual(len(semana.filtrada("tudo").dias), 5)

    def test_o_que_tem_data_para_acabar_ainda_ocupa_a_semana(self):
        """Conserto de 2026-12-18: a supervisão "até junho" sumia da semana-tipo em dezembro."""
        with contexto.como(self.ana.pk):
            bloco(QUARTA, 8, 12)
            compromisso("Supervisão fictícia", QUARTA, 9, fim=timezone.localdate() + timedelta(days=90))
            self.assertEqual([c.titulo for c in compromissos.que_ocupam_a_grade()], ["Supervisão fictícia"])
            itens = lista().dias[QUARTA].itens
        supervisao = next(i for i in itens if i.tipo == "trabalho")
        self.assertIn("termina em", supervisao.detalhe)
        self.assertEqual([(i.inicio, i.fim) for i in itens if i.tipo == "livre"],
                         [(time(8), time(9)), (time(10), time(12))])


class CompromissosUnicos(BaseGrade):
    def test_pela_frente_anteriores_e_o_que_acabou(self):
        hoje = timezone.localdate()
        with contexto.como(self.ana.pk):
            Compromisso.objects.create(titulo="Reunião fictícia", frequencia="UNICO", hora=time(19), duracao=90,
                                       inicio=hoje + timedelta(days=5))
            Compromisso.objects.create(titulo="Palestra fictícia", frequencia="UNICO", trabalho=False, hora=time(8),
                                       inicio=hoje - timedelta(days=3))
            compromisso("Grupo encerrado", SEGUNDA, 18, inicio=hoje - timedelta(days=60),
                        fim=hoje - timedelta(days=10))
            semana = lista()
        self.assertEqual([(u.titulo, u.tipo) for u in semana.proximos], [("Reunião fictícia", "trabalho")])
        self.assertEqual([(u.titulo, u.encerrado) for u in semana.anteriores],
                         [("Palestra fictícia", False), ("Grupo encerrado", True)])
        # o único conta no filtro; o que já passou, não
        self.assertEqual(semana.contagem["trabalho"], 1)


class GoogleNaLista(BaseGrade):
    def lido(self, titulo, dias, hora, serie=""):
        inicio = timezone.make_aware(datetime.combine(timezone.localdate() + timedelta(days=dias), time(hora)))
        return CompromissoLido(titulo, inicio, inicio + timedelta(hours=1), "agenda-ficticia", serie_id=serie)

    def test_fixo_vai_para_a_semana_e_o_resto_para_unicos_sem_repetir(self):
        semana_que_vem = (7 - timezone.localdate().weekday()) % 7 or 7  # a próxima segunda
        leitura = google_leitura.Leitura(ligado=True, compromissos=[
            google_leitura.CompromissoDoGoogle(c) for c in [
                self.lido("Inglês", semana_que_vem, 7, "serie-1"),
                self.lido("Inglês", semana_que_vem + 7, 7, "serie-1"),
                self.lido("Inglês", semana_que_vem + 14, 7, "serie-1"),
                self.lido("Dentista", 2, 15),
            ]])
        fixos = google_leitura.fixos_de(leitura)
        with contexto.como(self.ana.pk):
            semana = semana_em_lista(grade.mapa_da_semana(do_google=fixos), fixos,
                                     google_leitura.unicos_de(leitura, fixos))
        ingles = [i for i in semana.dias[SEGUNDA].itens if i.titulo == "Inglês"]
        self.assertEqual(len(ingles), 1)
        self.assertEqual((ingles[0].tipo, ingles[0].do_google, ingles[0].link), ("pessoal", True, ""))
        self.assertEqual([(u.titulo, u.do_google, u.link) for u in semana.proximos], [("Dentista", True, "")])


class TelaNova(TransactionTestCase):
    def setUp(self):
        self.ana = criar_psicologo("ana.seushorarios@exemplo.com", "66666666666", "969696")
        with contexto.como(self.ana.pk):
            self.bloco = bloco(SEGUNDA, 8, 12)
        self.assertTrue(self.client.login(username=self.ana.email, password="senha-de-teste-123"))
        self.url = reverse("agenda:horarios")

    def test_um_botao_com_tres_tipos_e_sem_grade_declarada(self):
        html = self.client.get(self.url).content.decode()
        for texto in ("Horário livre", "Trabalho fora da clínica", "Compromisso pessoal", "Sua semana-tipo"):
            self.assertIn(texto, html)
        for antigo in ("Grade declarada", "+ Fora da clínica"):
            self.assertNotIn(antigo, html)
        # a ordem da tela: semana, únicos, números
        self.assertLess(html.index('class="semana-lista'), html.index("Compromissos únicos"))
        self.assertLess(html.index("Compromissos únicos"), html.index("Números"))

    def test_a_escolha_no_menu_ja_marca_a_categoria(self):
        trabalho = self.client.get(self.url, {"abrir": "trabalho"})
        self.assertIs(trabalho.context["compromisso"].initial["trabalho"], True)
        self.assertRegex(trabalho.content.decode(), r'name="trabalho" value="True"[^>]*checked')
        pessoal = self.client.get(self.url, {"abrir": "pessoal"})
        self.assertIs(pessoal.context["compromisso"].initial["trabalho"], False)
        self.assertIsNone(self.client.get(self.url).context["compromisso"].initial["trabalho"])

    def test_categoria_continua_obrigatoria_e_se_troca_depois(self):
        dados = {"titulo": "Médico fictício", "frequencia": "SEMANAL", "dia_semana": TERCA,
                 "inicio": timezone.localdate().isoformat(), "hora": "09:00", "duracao": 60}
        resposta = self.client.post(reverse("agenda:compromisso_novo"), dados)
        self.assertContains(resposta, "Escolha se é trabalho fora ou pessoal.")
        self.client.post(reverse("agenda:compromisso_novo"), {**dados, "trabalho": "False"})
        with contexto.como(self.ana.pk):
            medico = Compromisso.objects.get()
            self.assertFalse(medico.trabalho)
        self.client.post(reverse("agenda:compromisso_editar", args=[medico.pk]), {**dados, "trabalho": "True"})
        with contexto.como(self.ana.pk):
            self.assertTrue(Compromisso.objects.get().trabalho)

    def test_filtro_e_visao_ficam_no_endereco(self):
        resposta = self.client.get(self.url, {"visao": "mapa", "filtro": "livres"})
        self.assertEqual((resposta.context["visao"], resposta.context["filtro"]), ("mapa", "livres"))
        self.assertContains(resposta, '<a href="?visao=mapa&amp;filtro=livres" aria-current="true">')
        estranho = self.client.get(self.url, {"visao": "xis", "filtro": "outro"})
        self.assertEqual((estranho.context["visao"], estranho.context["filtro"]), ("lista", "tudo"))

    def test_editar_o_horario_livre(self):
        url = reverse("agenda:editar", args=[self.bloco.pk])
        self.assertContains(self.client.get(url), "Salvar horário livre")
        self.client.post(url, {"dia_semana": SEGUNDA, "inicio": "08:00", "fim": "13:00"})
        with contexto.como(self.ana.pk):
            self.assertEqual(HorarioDisponivel.objects.get().fim, time(13))

    def test_apagar_o_horario_livre_pede_confirmacao(self):
        html = self.client.get(self.url).content.decode()
        self.assertIn('data-confirmar="Apagar o horário livre de segunda, 08:00–12:00?"', html)
        self.client.post(reverse("agenda:excluir", args=[self.bloco.pk]))
        with contexto.como(self.ana.pk):
            self.assertFalse(HorarioDisponivel.objects.exists())

    def test_no_celular_o_x_avisa_os_pedacos_e_a_faixa_leva_ao_dia(self):
        """Revisão de 2026-12-18 no celular: o ✕ de um pedaço diz que o horário inteiro sai, e a faixa de dias aparece
        quando há três dias ou mais."""
        with contexto.como(self.ana.pk):
            caso = cadastrar_paciente(Paciente(nome="Paciente Fictícia"))
            servicos.definir_frequencia(caso, frequencia=SEMANAL, dia_semana=SEGUNDA, hora=time(10), duracao=60,
                                        a_partir_de=proxima(SEGUNDA), semanas_do_mes="")
        html = self.client.get(self.url).content.decode()
        self.assertIn("Nesta lista ele aparece em 2 pedaços, entre as sessões, e os dois saem.", html)
        self.assertIn('aria-label="Ir para o dia"', html)
        self.assertIn('<a href="#dia-0" title="Segunda">Seg</a>', html)

    def test_filtro_sem_nada_diz_isso_e_esconde_a_faixa(self):
        html = self.client.get(self.url, {"filtro": "pessoal"}).content.decode()
        self.assertIn("Nada com o filtro Pessoal na semana-tipo.", html)
        self.assertNotIn('aria-label="Ir para o dia"', html)
        self.assertNotIn("Nada neste dia.", html)

    def test_o_veu_do_menu_fecha_o_menu(self):
        """O véu do celular é o ::before do <details>: o toque nele chegava como "dentro" e o menu não fechava."""
        self.assertContains(self.client.get(self.url), "e.target === menu")

    def test_horario_livre_de_outra_conta_da_404(self):
        bruno = criar_psicologo("bruno.seushorarios@exemplo.com", "77777777777", "989797")
        with contexto.como(bruno.pk):
            alheio = bloco(TERCA, 8, 12)
        self.assertEqual(self.client.get(reverse("agenda:editar", args=[alheio.pk])).status_code, 404)


class MesmasHoras(TransactionTestCase):
    """O mesmo cálculo nas duas telas (`indicadores.horas`); o pessoal ocupa e não conta (ADR-161)."""

    def setUp(self):
        self.ana = criar_psicologo("ana.mesmashoras@exemplo.com", "88888888888", "959797")
        self.assertTrue(self.client.login(username=self.ana.email, password="senha-de-teste-123"))

    def horas(self, nome):
        url = reverse("agenda:horarios" if nome == "horarios" else "atendimentos:agenda")
        faixa = self.client.get(url).context["horas_agora"].semana
        return faixa.horas.total

    def test_trabalho_unico_soma_nas_duas_telas_e_pessoal_nao(self):
        amanha = timezone.localdate() + timedelta(days=1)
        if amanha.weekday() == 0:  # a semana virou: usa o mesmo dia, mais tarde
            amanha = timezone.localdate()
        antes = (self.horas("horarios"), self.horas("agenda"))
        with contexto.como(self.ana.pk):
            Compromisso.objects.create(titulo="Pessoal fictício", trabalho=False, frequencia="UNICO",
                                       hora=time(23), duracao=30, inicio=amanha)
        self.assertEqual((self.horas("horarios"), self.horas("agenda")), antes)
        with contexto.como(self.ana.pk):
            Compromisso.objects.create(titulo="Trabalho fictício", trabalho=True, frequencia="UNICO",
                                       hora=time(23), duracao=30, inicio=amanha)
        self.assertEqual((self.horas("horarios"), self.horas("agenda")), (antes[0] + 30, antes[1] + 30))
