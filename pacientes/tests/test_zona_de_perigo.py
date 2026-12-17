"""Arquivar e excluir no fim da ficha, numa zona própria (rodada de UX de 2026-12-14).

Saíram dos atalhos do dia a dia (o link da ficha e a lixeira do cartão). O Excluir fica desativado, com o motivo,
quando há registro de guarda obrigatória — a mesma regra que `excluir_paciente` aplica (ADR-048). Nomes fictícios.
"""

from datetime import date, datetime, time
from decimal import Decimal

from django.test import TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from atendimentos import servicos as agenda
from atendimentos.models import Consulta, Desfecho
from contas.models import Psicologo
from core import contexto
from pacientes.models import Paciente
from pacientes.servicos import cadastrar_paciente

SENHA = "senha-de-teste-123"


class ZonaDePerigo(TransactionTestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email="ana.zona@exemplo.com", password=SENHA, nome_completo="Ana Zona",
            cpf="61616161616", telefone="31988887777", crp_regiao="04", crp_numero="767676")
        with contexto.como(self.ana.pk):
            self.novo = Paciente(nome="Cadastro Novo Fictício")
            self.caso_novo = cadastrar_paciente(self.novo)
            self.atendido = Paciente(nome="Atendido Fictício")
            self.caso_atendido = cadastrar_paciente(self.atendido, valor=Decimal("200"),
                                                    vigente_desde=date(2026, 1, 1))
            agenda.cadastrar_avulsa(self.caso_atendido, estado=Consulta.Estado.REALIZADA,
                                    inicio=timezone.make_aware(datetime.combine(date(2026, 9, 1), time(10))))
        self.assertTrue(self.client.login(username=self.ana.email, password=SENHA))

    def ficha(self, paciente):
        return self.client.get(reverse("pacientes:detalhe", args=[paciente.pk]))

    def test_sem_registro_arquivar_e_excluir_com_confirmacao(self):
        resposta = self.ficha(self.novo)
        self.assertContains(resposta, "Encerrar cadastro")
        self.assertContains(resposta, "Arquivar guarda o histórico e tira o cadastro das listas. Excluir apaga de vez.")
        self.assertContains(resposta, reverse("atendimentos:desfecho", args=[self.caso_novo.pk]))
        # Etapa 6: a pergunta vai para a janela de confirmação do Polaris, com a consequência à parte.
        self.assertContains(resposta, 'data-confirmar="Excluir Cadastro Novo Fictício de vez?"')
        self.assertContains(resposta, "Não há como desfazer.")
        self.assertNotContains(resposta, "Não dá para excluir")
        self.assertNotContains(resposta, "Arquivar ou excluir este paciente")

    def test_com_atendimento_o_excluir_fica_desativado_com_o_motivo(self):
        resposta = self.ficha(self.atendido)
        self.assertContains(resposta, 'disabled aria-describedby="motivo-nao-excluir"')
        self.assertContains(resposta, "Não dá para excluir: este cadastro já tem sessão, pagamento ou encerramento registrado")

    def test_arquivado_mostra_quando_e_oferece_retomar(self):
        with contexto.como(self.ana.pk):
            agenda.registrar_desfecho(self.caso_atendido, tipo=Desfecho.Tipo.ALTA,
                                      iniciativa=Desfecho.Iniciativa.PSICOLOGO, data=date(2026, 10, 5))
        resposta = self.ficha(self.atendido)
        self.assertContains(resposta, "em 05/10/2026 · alta")
        self.assertContains(resposta, reverse("atendimentos:retomar", args=[self.caso_atendido.pk]))
        self.assertNotContains(resposta, f'href="{reverse("atendimentos:desfecho", args=[self.caso_atendido.pk])}" class="btn')

    def test_excluir_pela_zona_apaga_e_volta_para_a_lista(self):
        resposta = self.client.post(reverse("pacientes:excluir", args=[self.novo.pk]))
        self.assertRedirects(resposta, reverse("pacientes:lista"))
        with contexto.como(self.ana.pk):
            self.assertFalse(Paciente.objects.filter(pk=self.novo.pk).exists())

    def test_a_lixeira_saiu_do_cartao_da_lista(self):
        resposta = self.client.get(reverse("pacientes:lista"))
        self.assertNotContains(resposta, reverse("pacientes:excluir", args=[self.novo.pk]))
        self.assertContains(resposta, reverse("pacientes:editar", args=[self.novo.pk]))
