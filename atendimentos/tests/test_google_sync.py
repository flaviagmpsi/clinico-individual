"""A projeção de consultas no Google Agenda (E8, ADR-020) — com o cliente fake, sem rede.

- `TituloDoEvento` / `DeveEstarNoGoogle` — a lógica pura (LGPD do nome; só futura prevista).
- `Projecao` — criar/atualizar/apagar o evento conforme o estado da consulta, e a trilha consulta→evento.
- `BestEffort` — falha do Google **nunca** derruba o salvar; vira "fora de sincronia" na integração (ADR-012).
"""

from datetime import datetime, time, timedelta
from types import SimpleNamespace

from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from agenda import google_api
from agenda.google_api import ClienteFake, ErroDoGoogle
from agenda.models import IntegracaoGoogle
from atendimentos import google_sync, servicos
from atendimentos.models import Consulta, EventoGoogle
from contas.models import Psicologo
from core import contexto
from pacientes.models import Paciente
from pacientes.servicos import cadastrar_paciente

E = Consulta.Estado


class TituloDoEvento(SimpleTestCase):
    def _integracao(self, privacidade):
        return IntegracaoGoogle(privacidade=privacidade)

    def test_primeiro_nome_e_o_padrao_discreto(self):
        i = self._integracao(IntegracaoGoogle.Privacidade.PRIMEIRO_NOME)
        self.assertEqual(i.titulo_do_evento("Marina Alves Souza"), "Atendimento — Marina")

    def test_completo_mostra_o_nome_inteiro(self):
        i = self._integracao(IntegracaoGoogle.Privacidade.COMPLETO)
        self.assertEqual(i.titulo_do_evento("Marina Alves Souza"), "Atendimento — Marina Alves Souza")

    def test_neutro_nao_mostra_nome(self):
        i = self._integracao(IntegracaoGoogle.Privacidade.NEUTRO)
        self.assertEqual(i.titulo_do_evento("Marina Alves Souza"), "Atendimento")

    def test_sem_nome_cai_no_neutro(self):
        i = self._integracao(IntegracaoGoogle.Privacidade.PRIMEIRO_NOME)
        self.assertEqual(i.titulo_do_evento("  "), "Atendimento")


class DeveEstarNoGoogle(SimpleTestCase):
    def _consulta(self, estado, inicio):
        return SimpleNamespace(estado=estado, inicio=inicio)

    def test_so_a_prevista_futura(self):
        futuro = timezone.now() + timedelta(days=2)
        passado = timezone.now() - timedelta(days=2)
        self.assertTrue(google_sync._deve_estar_no_google(self._consulta(E.AGENDADA, futuro)))
        self.assertFalse(google_sync._deve_estar_no_google(self._consulta(E.AGENDADA, passado)))
        self.assertFalse(google_sync._deve_estar_no_google(self._consulta(E.REALIZADA, futuro)))
        self.assertFalse(google_sync._deve_estar_no_google(self._consulta(E.CANCELADA_CLIENTE, futuro)))


class _Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.psi = Psicologo.objects.create_user(
            email="psi.google@exemplo.com", password="senha-de-teste-123", nome_completo="Psi Teste",
            crp_regiao="04", crp_numero="818283")
        with contexto.como(cls.psi.pk):
            cls.caso = cadastrar_paciente(Paciente(nome="João da Silva"))

    def futuro(self, dias=3, hora=15):
        return timezone.make_aware(datetime.combine(timezone.localdate() + timedelta(days=dias), time(hora)))

    def _integracao(self, **kwargs):
        return IntegracaoGoogle.objects.create(conectado=True, calendario_id="cal-1", **kwargs)


class Projecao(_Base):
    def test_consulta_futura_vira_evento_e_guarda_o_mapa(self):
        fake = ClienteFake()
        with contexto.como(self.psi.pk):
            self._integracao()
            consulta = servicos.cadastrar_avulsa(self.caso, estado=E.AGENDADA, inicio=self.futuro())
            google_sync.projetar(consulta, cliente=fake)
            mapa = EventoGoogle.objects.get(consulta=consulta)
        self.assertEqual(len(fake.eventos), 1)
        self.assertTrue(mapa.evento_id)
        self.assertEqual(next(iter(fake.eventos.values())).titulo, "Atendimento — João")

    def test_reprojetar_atualiza_o_mesmo_evento(self):
        fake = ClienteFake()
        with contexto.como(self.psi.pk):
            self._integracao()
            consulta = servicos.cadastrar_avulsa(self.caso, estado=E.AGENDADA, inicio=self.futuro())
            google_sync.projetar(consulta, cliente=fake)
            google_sync.projetar(consulta, cliente=fake)
        self.assertEqual(len(fake.eventos), 1)  # atualizou, não criou outro

    def test_cancelar_apaga_o_evento(self):
        fake = ClienteFake()
        with contexto.como(self.psi.pk):
            self._integracao()
            consulta = servicos.cadastrar_avulsa(self.caso, estado=E.AGENDADA, inicio=self.futuro())
            google_sync.projetar(consulta, cliente=fake)
            consulta.estado = E.CANCELADA_CLIENTE
            consulta.save()
            google_sync.projetar(consulta, cliente=fake)
            self.assertFalse(EventoGoogle.objects.filter(consulta=consulta).exists())
        self.assertEqual(len(fake.apagados), 1)

    def test_sem_integracao_conectada_nao_faz_nada(self):
        fake = ClienteFake()
        with contexto.como(self.psi.pk):
            consulta = servicos.cadastrar_avulsa(self.caso, estado=E.AGENDADA, inicio=self.futuro())
            google_sync.projetar(consulta, cliente=fake)
        self.assertEqual(len(fake.eventos), 0)


class BestEffort(_Base):
    def test_falha_do_google_nao_propaga_e_marca_fora_de_sincronia(self):
        class ClienteQueFalha:
            def criar_evento(self, *a, **k):
                raise ErroDoGoogle("indisponível")

        with contexto.como(self.psi.pk):
            self._integracao()
            consulta = servicos.cadastrar_avulsa(self.caso, estado=E.AGENDADA, inicio=self.futuro())
            google_sync.projetar(consulta, cliente=ClienteQueFalha())  # não levanta
            integracao = IntegracaoGoogle.objects.get()
        self.assertTrue(integracao.fora_de_sincronia)
        self.assertIn("indisponível", integracao.ultimo_erro)


class Hooks(_Base):
    """O gancho no serviço projeta depois do commit (via `on_commit`), em modo simulado (cliente fake compartilhado)."""

    def test_cadastrar_pelo_servico_projeta_depois_do_commit(self):
        google_api._SIMULADO = ClienteFake()  # zera o fake compartilhado do modo simulado
        with contexto.como(self.psi.pk):
            self._integracao()
            with self.captureOnCommitCallbacks(execute=True):
                servicos.cadastrar_avulsa(self.caso, estado=E.AGENDADA, inicio=self.futuro())
        self.assertEqual(len(google_api._SIMULADO.eventos), 1)

    def test_excluir_pelo_servico_apaga_do_google(self):
        google_api._SIMULADO = ClienteFake()
        with contexto.como(self.psi.pk):
            self._integracao()
            with self.captureOnCommitCallbacks(execute=True):
                consulta = servicos.cadastrar_avulsa(self.caso, estado=E.AGENDADA, inicio=self.futuro())
            with self.captureOnCommitCallbacks(execute=True):
                servicos.excluir_consulta(consulta)
        self.assertEqual(len(google_api._SIMULADO.apagados), 1)
